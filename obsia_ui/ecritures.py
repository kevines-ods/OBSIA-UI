"""T3b — le témoin d'une écriture accordée par la personne (§7.4).

Un sous-agent en « écriture validée » ne voit plus ses écritures appliquées par
la seule décision d'une machine : sa demande est montrée, la personne tranche,
et quand elle accorde, l'interface laisse **avant** l'écriture :

- une **copie datée** de la cible (`_MAINTENANCE/copies/`) — l'ancien contenu
  reste lisible et sert de retour arrière ;
- une **copie datée du preview** (`_MAINTENANCE/previews/`) — ce que la personne
  a eu sous les yeux au moment du clic ;
- une **ligne de journal** (`_MAINTENANCE/journal.md`) — l'action consignée.

Puis, la tâche finie, elle **constate** que le fichier a bien changé : une
écriture annoncée mais absente se dit, elle ne se suppose pas.

Ce module ne connaît ni le pupitre ni le gestionnaire : il reçoit des chemins et
des textes, il écrit des fichiers. C'est ce qui le rend mesurable seul.
"""

import datetime
import difflib
import hashlib
import os
import re
import sys

#: Extension gardée pour une copie ; au-delà, le nom est tronqué pour rester
#: lisible dans un listing.
LONGUEUR_SLUG = 80

#: Longueur maximale de l'aperçu montré sur la carte : au-delà, un diff ne se
#: lit plus, et la personne croit avoir tout vu.
LIGNES_DIFF = 60


def maintenant():
    return datetime.date.today().isoformat()


def empreinte(chemin):
    """Empreinte du fichier — `""` s'il n'existe pas (une création aussi)."""
    try:
        with open(chemin, "rb") as f:
            return hashlib.sha256(f.read()).hexdigest()
    except (FileNotFoundError, IsADirectoryError, PermissionError):
        return ""


def lire(chemin):
    try:
        with open(chemin, encoding="utf-8", errors="replace") as f:
            return f.read()
    except (FileNotFoundError, IsADirectoryError, PermissionError):
        return None


def chemin_lisible(racine, chemin):
    """(chemin relatif à la racine ou absolu, zone) — ce que la carte affiche."""
    if not chemin:
        return "", "inconnue"
    racine = os.path.realpath(racine)
    # Un chemin relatif se lit **contre le coffre**, jamais contre le dossier
    # courant du processus : c'est le coffre qu'on juge, et le constat relit
    # ensuite le même fichier.
    if not os.path.isabs(chemin):
        chemin = os.path.join(racine, chemin)
    absolu = os.path.realpath(chemin)
    rel = os.path.relpath(absolu, racine)
    if rel.startswith(".." + os.sep) or rel == "..":
        return absolu, "hors coffre"
    morceaux = rel.split(os.sep)
    return rel, (morceaux[0] if morceaux else "coffre")


def extraire(demande):
    """Ce que la demande d'opencode propose : (chemin, contenu, extrait, motif).

    `contenu` est le texte complet quand l'outil le fournit (`write`) ; un
    `edit` ne donne que le morceau remplacé — on le rend alors en `extrait`
    et le preview dit qu'il est partiel. Ni l'un ni l'autre : on ne peut rien
    montrer, et une écriture qu'on ne peut pas montrer ne s'accorde pas.
    """
    outil = demande.get("toolCall") or demande.get("tool_call") or {}
    brut = outil.get("rawInput") or outil.get("raw_input") or {}
    chemin = brut.get("file_path") or brut.get("path") or brut.get("filePath")
    if not chemin:
        for emplacement in outil.get("locations") or []:
            chemin = (emplacement or {}).get("path")
            if chemin:
                break
    contenu = brut.get("content")
    if contenu is None:
        contenu = brut.get("contenu")
    extrait = None
    if contenu is None and (brut.get("oldString") is not None or brut.get("newString") is not None):
        extrait = (brut.get("oldString") or "", brut.get("newString") or "")
    return chemin, contenu, extrait, None


def diff_de(chemin, contenu, extrait=None):
    """Le diff que la personne lit : proposé contre ce qui est sur le disque."""
    if contenu is None and extrait is not None:
        avant, apres = extrait
        morceaux = difflib.unified_diff(
            avant.splitlines(keepends=True), apres.splitlines(keepends=True),
            fromfile=f"{chemin} (extrait actuel)", tofile=f"{chemin} (extrait proposé)", n=2)
        texte = "".join(morceaux)
        return "… (le morceau remplacé seulement)\n" + texte if texte else "… (aucun changement visible)"
    avant = lire(chemin) or ""
    apres = contenu if contenu is not None else ""
    morceaux = difflib.unified_diff(
        avant.splitlines(keepends=True), apres.splitlines(keepends=True),
        fromfile=f"{chemin} (sur le disque)", tofile=f"{chemin} (proposé)", n=2)
    texte = "".join(morceaux)
    if not texte:
        return "… (identique : l'écriture ne change rien)"
    lignes = texte.splitlines()
    gardees = lignes[:LIGNES_DIFF]
    if len(lignes) > LIGNES_DIFF:
        # Ce qui n'est pas montré doit s'annoncer : une coupe muette ferait
        # croire que la personne a tout lu.
        gardees.append(f"… {len(lignes) - LIGNES_DIFF} lignes de plus")
    return "\n".join(gardees)


def _slug(relatif):
    texte = str(relatif).replace("\\", "/").replace(os.sep, "-")
    texte = re.sub(r"[^0-9A-Za-zÀ-ÿ._-]+", "-", texte).strip("-")
    if len(texte) > LONGUEUR_SLUG:
        tete, ext = os.path.splitext(texte)
        texte = tete[: LONGUEUR_SLUG - len(ext)] + ext
    return texte or "cible"


def _sans_ecraser(dossier, base, suffixe=""):
    """Un nom libre dans `dossier` : jamais de copie qui écrase la précédente."""
    nom = base + suffixe
    n = 2
    while os.path.exists(os.path.join(dossier, nom)):
        nom = f"{base}-{n}{suffixe}"
        n += 1
    return nom


def copie_datee(racine, chemin, quand=None):
    """Garde l'ancien contenu dans `_MAINTENANCE/copies/`. Rend le nom, ou `""`."""
    if not chemin or not os.path.exists(chemin):
        return ""
    quand = quand or maintenant()
    dossier = os.path.join(racine, "_MAINTENANCE", "copies")
    os.makedirs(dossier, exist_ok=True)
    relatif, _ = chemin_lisible(racine, chemin)
    nom = _sans_ecraser(dossier, f"{quand}-copie-{_slug(relatif)}")
    with open(os.path.join(dossier, nom), "wb") as sortie, open(chemin, "rb") as entree:
        sortie.write(entree.read())
    return nom


def note_de_creation(racine, chemin, quand=None):
    """Trace la création d'un fichier qui n'existait pas (rien à copier)."""
    quand = quand or maintenant()
    dossier = os.path.join(racine, "_MAINTENANCE", "copies")
    os.makedirs(dossier, exist_ok=True)
    relatif, zone = chemin_lisible(racine, chemin)
    nom = _sans_ecraser(dossier, f"{quand}-creation-{_slug(relatif)}", ".md")
    with open(os.path.join(dossier, nom), "w", encoding="utf-8") as f:
        f.write(
            "---\n"
            "schema: 1\n"
            "type: maintenance\n"
            f"description: \"Création — {relatif} n'existait pas avant l'écriture accordée ({quand}).\"\n"
            "---\n\n"
            f"# Création — {relatif}\n\n"
            f"Le fichier n'existait pas avant l'écriture accordée le {quand} ; "
            f"rien n'était donc à copier. Zone : `{zone}`. Le contenu proposé est "
            "conservé dans le preview du même jour (`_MAINTENANCE/previews/`).\n")
    return nom


def ecrire_preview(racine, chemin, agent, diff, quand=None, provenance=None, applique_par=None):
    """Garde ce que la personne a lu : l'aperçu accordé, daté.

    `provenance` et `applique_par` disent qui a proposé l'écriture, qui l'a
    accordée, et qui l'applique. L'aperçu d'une permission (le défaut : un
    sous-agent écrit) et celui d'un envoi du courrier (l'interface écrit, sur
    décision de la personne, annexe `contrat-courrier.md`) ne racontent pas la
    même chose : la trace ne doit pas prêter l'un à l'autre.
    """
    quand = quand or maintenant()
    provenance = provenance or (f"proposée par le sous-agent {agent} "
                                f"et accordée par la personne le {quand}")
    applique_par = applique_par or "le sous-agent"
    dossier = os.path.join(racine, "_MAINTENANCE", "previews")
    os.makedirs(dossier, exist_ok=True)
    relatif, zone = chemin_lisible(racine, chemin)
    # La preview est elle-même un `.md` : garder l'extension de la cible
    # donnerait `…-existant.md.md`, un nom qui ne dit rien de plus.
    tete = os.path.splitext(_slug(relatif))[0] or _slug(relatif)
    nom = _sans_ecraser(dossier, f"{quand}-preview-ecriture-{tete}", ".md")
    with open(os.path.join(dossier, nom), "w", encoding="utf-8") as f:
        f.write(
            "---\n"
            "schema: 1\n"
            "type: maintenance\n"
            f"description: \"Preview — écriture de {relatif} {provenance}.\"\n"
            "---\n\n"
            f"# Preview — {quand} — écriture de {relatif}\n\n"
            f"- agent : `{agent}`\n"
            f"- zone : `{zone}`\n"
            f"- {provenance} ; l'écriture est appliquée par {applique_par}.\n\n"
            "```diff\n"
            f"{diff}\n"
            "```\n")
    return nom


def journaliser(racine, ligne, quand=None):
    """Consigne l'action dans `_MAINTENANCE/journal.md` — une ligne, datée."""
    quand = quand or maintenant()
    dossier = os.path.join(racine, "_MAINTENANCE")
    os.makedirs(dossier, exist_ok=True)
    chemin = os.path.join(dossier, "journal.md")
    if not os.path.exists(chemin):
        with open(chemin, "w", encoding="utf-8") as f:
            f.write("---\nschema: 1\ntype: maintenance\ndescription: \"Journal des actions "
                    "consignées dans _MAINTENANCE/ — une ligne par action, datée.\"\n---\n\n"
                    "## Journal\n\n")
    with open(chemin, "a", encoding="utf-8") as f:
        f.write(f"- {quand} — {ligne}\n")
    return chemin


def empreinte_texte(texte):
    """Empreinte d'un texte proposé, comparable à celle d'un fichier écrit."""
    return hashlib.sha256(texte.encode("utf-8")).hexdigest()


def constate(chemin, avant, attendu=None):
    """L'écriture a-t-elle eu lieu **telle qu'elle a été montrée** ?

    `attendu` est l'empreinte du contenu proposé : on l'exige quand la demande
    portait le texte complet (un fichier qui a bougé d'une autre façon n'est pas
    l'écriture qu'on a accordée). Pour un `edit`, le résultat complet n'est pas
    connu d'avance : on retombe sur « la cible a changé ».
    """
    actuel = empreinte(chemin)
    if attendu is not None:
        return actuel == attendu
    return actuel != avant


def avertir(message):
    print(message, file=sys.stderr)
