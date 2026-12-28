"""Les zones du contrat (VAULT-CONTRACT.md §2, §7.2, §7.3) — appliquées ici côté
serveur. Le modèle fournit les entrées du jugement (chemins, genre) : rien de
ce qu'il annonce n'élargit ce qui est permis, et toute demande recevable est
encore montrée à l'utilisateur avant d'être accordée. Ce n'est pas un bac à
sable : seuls les chemins que l'agent nomme sont jugés.

Point central de cette tranche (1b) : la fuite qu'AIo a connue venait de
droits posés sur l'agent, partagé entre sessions, plutôt que sur la
session elle-même. Ici, les zones se recalculent à partir de
`session.agent` à chaque vérification — rien n'est mis en cache sur un
objet partagé entre sessions.

**Phase 6** : la règle n'a pas bougé, son **entrée** si. Le chemin venait d'un
bloc ```action, relatif à la racine du coffre et vérifié *avant* d'être proposé ;
il vient désormais d'une demande de permission d'agent ACP, **absolue**
(`chemin_autorise`), et il est vérifié *avant* que la question ne soit posée à
l'utilisateur. Ce module reste le seul endroit qui décide ce qu'est une zone —
l'appelant, lui, a changé.
"""

from __future__ import annotations

import os
import re
import shlex
import unicodedata


class HorsZone(Exception):
    """Le chemin demandé sort des zones que le §2 autorise pour cet agent."""


def _norme(chemin: str) -> str:
    # NFC des deux côtés : un nom en NFD (venu d'un poste macOS) ne doit pas
    # rater sa zone.
    return unicodedata.normalize("NFC", os.path.realpath(chemin))


def _nom_valide(nom_agent: str) -> bool:
    return bool(nom_agent) and os.sep not in nom_agent and nom_agent not in (".", "..") \
        and not (os.altsep and os.altsep in nom_agent)


def _depots_du_projet(chemin_coffre: str, projet: str) -> list[str]:
    """Les dossiers `.git` des dépôts d'un projet : `PROJETS/<projet>/code`, et le
    dépôt du produit, `OBSIA/`, pour le projet de ce nom."""
    if not _nom_valide(projet):
        return []
    candidats = [os.path.join(chemin_coffre, "PROJETS", projet, "code", ".git")]
    if projet.casefold() == "obsia":
        candidats.append(os.path.join(chemin_coffre, "OBSIA", ".git"))
    return [c for c in candidats if os.path.isdir(c)]


def a_son_depot(chemin_coffre: str, projet: str) -> bool:
    return bool(_depots_du_projet(chemin_coffre, projet))


def _noms(dossier: str) -> list[str]:
    """Son contenu, trié ; rien s'il ne se liste pas : aucun worktree plutôt qu'un tour qui meurt."""
    try:
        return sorted(os.listdir(dossier))
    except OSError:
        return []


def _worktrees_du_depot(dossier_git: str) -> list[str]:
    """Les worktrees que ce dépôt enregistre et qui le désignent en retour : un dossier
    remis à la place d'un worktree supprimé n'en est plus un, un lien symbolique non plus."""
    registre = os.path.join(dossier_git, "worktrees")
    trouves = []
    for nom in _noms(registre):
        try:
            with open(os.path.join(registre, nom, "gitdir"), encoding="utf-8") as f:
                lien = f.read().strip()
            with open(lien, encoding="utf-8") as f:
                retour = f.read().strip().removeprefix("gitdir: ")
            dossier = os.path.dirname(lien)
            if (os.path.isabs(lien) and os.path.basename(lien) == ".git" and not os.path.islink(dossier)
                    and os.path.realpath(retour) == os.path.realpath(os.path.join(registre, nom))):
                trouves.append(dossier)
        except (OSError, ValueError):
            continue
    return trouves


def worktrees_de(chemin_coffre: str, nom_agent: str, dossier_worktrees: str, noms_agents,
                 projet: str = "") -> list[str]:
    """Les worktrees `<nom_agent>-*` — sauf ceux d'un agent dont le nom
    prolonge celui-ci (`assistant-veille-*` n'est pas à `assistant`). Un projet qui a
    son dépôt n'ouvre que les siens, où qu'ils soient ; sinon, ceux du dossier réglé."""
    # Sans la liste des agents, le garde du nom plus long ne peut pas jouer :
    # aucun worktree plutôt qu'un worktree d'autrui.
    if noms_agents is None or not _nom_valide(nom_agent):
        return []
    depots = _depots_du_projet(chemin_coffre, projet)
    if depots:
        candidats = [w for d in depots for w in _worktrees_du_depot(d)]
    else:
        candidats = [os.path.join(dossier_worktrees, n) for n in _noms(dossier_worktrees)] if dossier_worktrees else []
    plus_longs = tuple(n + "-" for n in noms_agents if n != nom_agent and n.startswith(nom_agent + "-"))
    return [_norme(c) for c in candidats if os.path.basename(c).startswith(nom_agent + "-")
            and not os.path.basename(c).startswith(plus_longs)]


def zones_autorisees(
    chemin_coffre: str, nom_agent: str, dossier_worktrees: str = "", noms_agents=None, projet: str = ""
) -> list[str]:
    """Chemins absolus et résolus des zones où l'agent **écrit** (§7.3) :

    - `EN-VRAC/`, `SAVOIRS/`, `_MAINTENANCE/`, `PROJETS/` (en entier,
      décision de l'utilisateur : chaque écriture lui est de toute façon
      demandée) ;
    - `MEMOIRES/préférences/`, `MEMOIRES/<nom_agent>/expériences/` (jamais
      celles d'un autre agent), `MEMOIRES/courrier/` (la boîte commune du
      courrier inter-agents, annexe `contrat-courrier.md` : elle n'appartient à
      aucun agent, donc elle ne suit pas la règle des expériences),
      `PERSONNELS/profil-utilisateur.md` ;
    - `OBSIA/brouillon/`, et l'ancien `OBSIA/mémoire/<nom_agent>/` tant que la
      clause de transition du contrat court ;
    - les worktrees de l'agent, `<nom_agent>-*`, dans le projet de la conversation
      (`worktrees_de`).

    `nom_agent` est celui du **tour** (`tour.agent`), jamais celui de la
    session : un délégataire n'écrit que chez lui (phase 4, US-10).
    """
    if not _nom_valide(nom_agent):
        return []

    def r(*morceaux: str) -> str:
        return _norme(os.path.join(chemin_coffre, *morceaux))

    return [
        r("EN-VRAC"), r("SAVOIRS"), r("_MAINTENANCE"), r("PROJETS"),
        r("MEMOIRES", "préférences"), r("MEMOIRES", nom_agent, "expériences"),
        r("MEMOIRES", "courrier"),
        r("PERSONNELS", "profil-utilisateur.md"),
        r("OBSIA", "brouillon"), r("OBSIA", "mémoire", nom_agent),
    ] + worktrees_de(chemin_coffre, nom_agent, dossier_worktrees, noms_agents, projet)


def _dans(candidat: str, zone: str) -> bool:
    # Préfixe de **dossier**, pas de chaîne : `mémoire/assistant-2` ne passe
    # pas pour `mémoire/assistant`.
    return candidat == zone or candidat.startswith(zone + os.sep)


def _candidat(chemin: str) -> str:
    """Le chemin résolu, ou HorsZone s'il n'est pas jugeable : relatif (il se
    résoudrait contre le dossier du serveur, pas celui que l'écran montre) ou
    porteur d'un octet nul."""
    if "\x00" in chemin or not os.path.isabs(chemin):
        raise HorsZone(f"« {chemin} » n'est pas un chemin absolu : il ne se juge pas.")
    return _norme(chemin)


def chemin_autorise(
    chemin_coffre: str, nom_agent: str, chemin: str, dossier_worktrees: str = "", noms_agents=None,
    projet: str = "",
) -> str:
    """Vérifie un chemin à écrire et le rend résolu, ou lève HorsZone.
    `realpath()` résout `../` et les liens avant la comparaison."""
    candidat = _candidat(chemin)
    for zone in zones_autorisees(chemin_coffre, nom_agent, dossier_worktrees, noms_agents, projet):
        if _dans(candidat, zone):
            return candidat
    raise HorsZone(f"« {chemin} » sort des zones où l'agent « {nom_agent} » écrit.")


#: Ce que le modèle lit après un refus d'office, côté harnais comme dans la
#: note d'un agent ACP : une seule formulation (relecture de la PR #283).
APRES_UN_REFUS_OFFICE = "Ne la retente pas, ni par un autre outil : dis-le, ou demande à la personne."


#: Ce qu'aucune lecture n'obtient, ni dans le coffre ni hors : les secrets
#: (§4). Liste raisonnable, pas exhaustive — et une **commande** (`cat …`) n'a
#: pas de chemin : elle n'est que montrée, jamais filtrée (limite écrite dans
#: server.py). Pas de sous-chaînes (`secret`, `token`) : elles refuseraient des
#: notes.
_RACINES_SECRETES = (
    "/proc", "/sys", "/dev", "/root", "/etc/ssh", "/etc/ssl/private", "/etc/kubernetes",
    "/etc/wireguard", "/etc/openvpn", "/etc/sudoers.d", "/run/secrets", "/run/user",
    "/var/run", "/var/lib/docker", "/var/lib/containers",
)
_NOMS_SECRETS = ("sudoers", "environment", "auth.conf", "auth.json", "htpasswd", ".htpasswd")
_PREFIXES_SECRETS = (
    "shadow", "gshadow", "credentials", "credstore", "secrets.",
    "id_rsa", "id_dsa", "id_ecdsa", "id_ed25519",
)
_SUFFIXES_SECRETS = (
    ".key", ".pem", ".p12", ".pfx", ".pkcs12", ".p8", ".kdbx", ".kdb", ".gpg", ".pgp",
    ".asc", ".jks", ".keystore", ".ovpn", ".tfstate", ".env", ".priv",
    "_key", "_rsa", "_dsa", "_ecdsa", "_ed25519",
)


#: Les éléments cachés qui restent des secrets même dans une zone d'écriture :
#: un `.gitignore` ou un `.github/` se créent, un `.git/` (crochets exécutés)
#: ou un `.ssh/` non.
_CACHES_SECRETS = (".git", ".ssh", ".gnupg", ".aws", ".kube", ".docker", ".password-store")

#: Les dossiers cachés **anodins**, lisibles — en **lecture seulement** :
#: environnements et caches d'outils de développement. Liste blanche, donc
#: fermée : un élément caché inconnu (`.netrc`, `.npmrc`, `.config`…) reste un
#: secret. `~/.cache` n'en fait pas partie (jetons Hugging Face, journaux de
#: runs gh) : seuls ses dossiers `obsia-*`, ceux de l'interface, s'y lisent
#: (séance du 2026-11-25, relecture adverse de la PR #282).
_CACHES_ANODINS = (
    ".venv", ".pytest_cache", ".mypy_cache", ".ruff_cache", ".tox", ".nox", ".github",
)


def _caches_suspects(morceaux: list[str]) -> list[str]:
    """Les éléments cachés d'un chemin lu qui restent des secrets."""
    suspects = []
    for i, m in enumerate(morceaux):
        if not m.startswith(".") or m in (".", ".."):
            continue
        if m in _CACHES_ANODINS:
            continue
        if m == ".cache" and i + 1 < len(morceaux) and morceaux[i + 1].startswith("obsia-"):
            continue
        suspects.append(m)
    return suspects


def _secret(candidat: str, racines=(), ecriture_en_zone: bool = False, lecture: bool = False) -> str:
    """La raison pour laquelle ce chemin est un secret, ou `""`. Les éléments
    cachés se cherchent **sous** le coffre ou un worktree quand le chemin y
    est : un coffre rangé dans un dossier à point reste lisible."""
    partie = candidat
    for racine in racines:
        if racine and _dans(candidat, racine):
            partie = os.path.relpath(candidat, racine)
            break
    caches = [m for m in partie.split(os.sep) if m.startswith(".") and m not in (".", "..")]
    if ecriture_en_zone:
        caches = [m for m in caches if m in _CACHES_SECRETS]
    elif lecture:
        caches = _caches_suspects(partie.split(os.sep))
    if caches:
        return "un élément caché (.ssh, .git, .env, .config…) peut porter un secret"
    if any(_dans(candidat, r) for r in _RACINES_SECRETES):
        return "ce chemin système porte des secrets (processus, clés, mots de passe)"
    nom = os.path.basename(candidat).lower()
    if nom in _NOMS_SECRETS or nom.startswith(_PREFIXES_SECRETS) or nom.endswith(_SUFFIXES_SECRETS):
        return "ce fichier porte une clé, un jeton ou un mot de passe"
    return ""


def chemin_lisible(chemin_coffre: str, chemin: str, dossier_worktrees: str = "") -> str:
    """Un chemin à **lire** : partout, la question est posée — l'Administrateur
    lit le système, un agent lit la racine du coffre ou un journal (décision
    de l'utilisateur, 2026-10-31). Seuls les secrets sont refusés d'office,
    après résolution des liens."""
    candidat = _candidat(chemin)
    racines = [_norme(chemin_coffre)] + ([_norme(dossier_worktrees)] if dossier_worktrees else [])
    raison = _secret(candidat, racines, lecture=True)
    if raison:
        raise HorsZone(f"« {chemin} » n'est pas lisible : {raison}.")
    return candidat


#: Les genres ACP qui ne font que lire — à condition que la demande ne porte
#: rien à écrire (`porte_une_ecriture`) : le genre est une prétention du modèle.
GENRES_QUI_LISENT = ("read", "search", "fetch")
#: Les genres qui écrivent forcément un fichier : sans chemin, refus.
GENRES_QUI_ECRIVENT = ("edit", "write")
#: Les seules clés qu'une **lecture** porte dans `rawInput`. Une liste blanche
#: se ferme, une liste d'écriture jamais : toute autre clé vaut écriture.
_CLES_DE_LECTURE = frozenset(
    (
        "file_path", "filePath", "path", "paths", "offset", "limit", "line", "lines",
        "pattern", "glob", "query", "regex", "include", "exclude", "recursive",
        "case_sensitive", "caseSensitive", "max_results", "maxResults", "type",
        "output_mode", "head_limit", "url", "prompt", "description",
        "method", "headers", "timeout", "start_line", "end_line", "startLine", "endLine",
        "max_bytes", "max_length", "maxLength", "format", "encoding", "follow_redirects",
    )
)


def porte_une_ecriture(demande: dict) -> bool:
    """La demande transporte-t-elle autre chose qu'une lecture, quel que soit
    son genre ? Une clé hors `_CLES_DE_LECTURE`, ou un contenu joint, suffit."""
    outil = (demande or {}).get("toolCall") or {}
    if not isinstance(outil, dict):
        return False
    entree = outil.get("rawInput")
    if isinstance(entree, dict) and any(cle not in _CLES_DE_LECTURE for cle in entree):
        return True
    if entree is not None and not isinstance(entree, dict):
        return True
    return bool(outil.get("content"))


def commande_entiere(demande: dict) -> str:
    """La commande qu'une demande veut lancer, telle quelle : pour la juger."""
    outil = (demande or {}).get("toolCall") or {}
    entree = outil.get("rawInput") if isinstance(outil, dict) else None
    commande = entree.get("command") if isinstance(entree, dict) else None
    if isinstance(commande, list):
        commande = shlex.join(str(m) for m in commande)
    return commande if isinstance(commande, str) else ""


#: Ce qu'une carte montre au plus d'une commande à accorder, en caractères. Au-delà,
#: la carte dit qu'elle est coupée.
COMMANDE_MONTREE = 20_000
#: L'explication de l'agent, sur une ligne.
EXPLICATION_MAX = 300
#: Invisibles, ou capables de retourner l'ordre du texte affiché.
_INVISIBLES = re.compile("[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f\u200b-\u200f\u202a-\u202e\u2060-\u2069\ufeff]")


def commande_de(demande: dict, limite: int = 2000) -> str:
    """La même, bornée pour que l'écran la montre."""
    return commande_entiere(demande)[:limite]


def explication_de(demande: dict) -> str:
    """Ce que l'agent dit que sa commande fait, sur une ligne, ou `""`.

    C'est sa parole, pas un constat : elle s'affiche comme telle et ne sert
    jamais à juger la demande."""
    outil = (demande or {}).get("toolCall")
    entree = outil.get("rawInput") if isinstance(outil, dict) else None
    texte = entree.get("description") if isinstance(entree, dict) else None
    if not isinstance(texte, str):
        return ""
    texte = " ".join(_INVISIBLES.sub("", texte[:EXPLICATION_MAX * 10]).split())
    return texte if len(texte) <= EXPLICATION_MAX else texte[:EXPLICATION_MAX].rstrip() + "…"


def toujours_seul(options) -> bool:
    """L'agent n'offre d'accord que « toujours » ? (sans aucun accord offert,
    rien ne peut s'étendre au reste de la session)"""
    accords = [
        str(o.get("kind", "")).replace("-", "_")
        for o in (options if isinstance(options, list) else [])
        if isinstance(o, dict) and str(o.get("kind", "")).startswith("allow")
    ]
    return bool(accords) and "allow_once" not in accords


def une_fois_offerte(options) -> bool:
    """L'agent offre-t-il un accord valable une seule fois ? Limite : on croit
    le `kind` que l'agent déclare — c'est une garde, pas un verrou."""
    return isinstance(options, list) and any(
        isinstance(o, dict) and str(o.get("kind", "")).replace("-", "_") == "allow_once"
        for o in options
    )


#: Les catégories d'une demande, de la plus bénigne à la plus grave : une
#: demande à plusieurs chemins prend la plus grave des leurs.
CATEGORIES = (
    "autre", "lecture_coffre", "commande", "lecture_hors_coffre",
    "ecriture_zone", "ecriture_hors_zone", "secret",
)


def classer(
    chemin_coffre: str,
    nom_agent: str,
    lecture_seule: bool,
    dossier_worktrees: str,
    chemins: list[str],
    genre: str,
    *,
    ecrit: bool = False,
    noms_agents=None,
    interdits=(),
    projet: str = "",
) -> tuple[str, str]:
    """La catégorie d'une demande et sa raison, ou `("refus", raison)` pour ce
    qu'aucun niveau n'accorde. Le niveau (`niveaux.decider`) tranche ensuite.

    Lecture seulement si le genre est de lecture **et** que la demande ne
    porte rien à écrire (`ecrit`). Un agent `read_only: true` ne fait que lire
    et demander des commandes (§2). Une écriture qui ne nomme aucun fichier est
    refusée. Limite : seuls les chemins nommés sont jugés — un déplacement dont
    la destination n'est pas nommée n'en montre que la source.
    """
    lit = genre in GENRES_QUI_LISENT and not ecrit
    # Une commande sans fichier nommé : le serveur ne lit pas ce qu'elle fait
    # (limite écrite dans server.py), l'écran la montre.
    commande_nue = genre == "execute" and not chemins
    if lecture_seule and not lit and not commande_nue:
        return "refus", f"l'agent « {nom_agent} » est en lecture seule : il ne fait que lire."
    if not chemins:
        # `ecrit` ne compte que pour un genre de lecture : une commande porte
        # toujours un `command`, ce n'est pas un fichier à écrire.
        if genre in GENRES_QUI_ECRIVENT or (ecrit and genre in GENRES_QUI_LISENT):
            return "refus", (
                "la demande annonce une écriture sans nommer de fichier, "
                "et rien d'invérifiable ne s'accorde."
            )
        return ("commande" if commande_nue else "autre"), ""
    chez_soi = [_norme(chemin_coffre)] + worktrees_de(
        chemin_coffre, nom_agent, dossier_worktrees, noms_agents, projet)
    racines = chez_soi + ([_norme(dossier_worktrees)] if dossier_worktrees else [])
    pire, raison = "autre", ""
    for chemin in chemins:
        try:
            candidat = _candidat(chemin)
        except HorsZone as exc:
            return "refus", str(exc)
        # Les dossiers de l'interface elle-même (ses données : versions,
        # sessions, niveaux) : ni lus ni écrits par un agent, à aucun niveau —
        # sinon un agent réécrirait le niveau de sa propre version.
        if any(_dans(candidat, _norme(i)) for i in interdits if i):
            return "refus", f"« {chemin} » appartient à l'interface elle-même : un agent n'y touche pas."
        en_zone = False
        if not lit:
            try:
                chemin_autorise(chemin_coffre, nom_agent, chemin, dossier_worktrees, noms_agents, projet)
                en_zone = True
            except HorsZone:
                pass
        secret = _secret(candidat, racines, ecriture_en_zone=en_zone, lecture=lit)
        if secret:
            categorie, motif = "secret", f"« {chemin} » est un secret : {secret}."
        elif lit:
            dedans = any(_dans(candidat, r) for r in chez_soi)
            categorie, motif = ("lecture_coffre" if dedans else "lecture_hors_coffre"), ""
        else:
            try:
                chemin_autorise(chemin_coffre, nom_agent, chemin, dossier_worktrees, noms_agents, projet)
                categorie, motif = "ecriture_zone", ""
            except HorsZone as exc:
                categorie, motif = "ecriture_hors_zone", str(exc)
        if CATEGORIES.index(categorie) > CATEGORIES.index(pire):
            pire, raison = categorie, motif
    return pire, raison


def juger(
    chemin_coffre: str,
    nom_agent: str,
    lecture_seule: bool,
    dossier_worktrees: str,
    chemins: list[str],
    genre: str,
    *,
    ecrit: bool = False,
    noms_agents=None,
) -> str:
    """La raison d'un refus d'office au niveau Prudent, ou `""` si la question
    peut être posée."""
    from . import niveaux

    categorie, raison = classer(
        chemin_coffre, nom_agent, lecture_seule, dossier_worktrees, chemins, genre,
        ecrit=ecrit, noms_agents=noms_agents,
    )
    if niveaux.decider("prudent", categorie, lecture_seule=lecture_seule, modele_local=False) == "refuser":
        return raison or "la demande est refusée d'office."
    return ""

#: Les clés sous lesquelles un agent ACP a été vu nommer le fichier qu'il
#: s'apprête à écrire dans `rawInput`. `file_path` est celle qu'un vrai agent a
#: produite (docs/ACP.md, relevé du 2026-10-15) ; les deux autres sont les
#: écritures voisines du même mot, gardées parce qu'un autre agent les
#: emploiera sans que rien ne l'en empêche. En ajouter une n'affaiblit rien :
#: tout chemin trouvé est **vérifié**, et c'est `locations[].path` qui fait foi
#: quand il est là.
_CLES_DE_CHEMIN = (
    "file_path", "filePath", "path", "source", "destination", "new_path", "newPath", "target",
    "movePath", "move_path",
)


def chemins_demandes(demande: dict) -> list[str]:
    """Les chemins qu'une demande de permission veut toucher, sans doublon.

    Lit `toolCall.locations[].path` (le protocole y met les fichiers concernés)
    **et** les clés de `toolCall.rawInput` : la première forme est la bonne, la
    seconde existe parce qu'un agent qui oublie `locations` ne doit pas se
    retrouver, pour autant, au-dessus de la règle des zones. Un patch à
    plusieurs fichiers peut les détailler dans `rawInput.files`, destination
    d'un déplacement comprise (`movePath`) : lus aussi. Une demande qui
    ne nomme **aucun** chemin ne touche aucun fichier connu : c'est à
    l'appelant de dire ce qu'il en fait (cf. server.py) — cette fonction ne
    juge pas.
    """
    outil = (demande or {}).get("toolCall") or {}
    if not isinstance(outil, dict):
        return []
    trouves: list[str] = []
    lieux = outil.get("locations")
    if isinstance(lieux, list):
        for lieu in lieux:
            chemin = lieu.get("path") if isinstance(lieu, dict) else None
            if isinstance(chemin, str) and chemin and chemin not in trouves:
                trouves.append(chemin)
    entree = outil.get("rawInput")
    if isinstance(entree, dict):
        fichiers = entree.get("files")
        for porteur in [entree] + (fichiers if isinstance(fichiers, list) else []):
            for cle in _CLES_DE_CHEMIN if isinstance(porteur, dict) else ():
                chemin = porteur.get(cle)
                if isinstance(chemin, str) and chemin and chemin not in trouves:
                    trouves.append(chemin)
    return trouves


def apercu_de_la_demande(demande: dict) -> str:
    """Le texte que l'agent a mis dans sa demande, borné.

    Sert à montrer **ce qui sera écrit** avant l'accord : un agent qui écrit
    un fichier joint un diff (`content` de type `diff`) ou le contenu brut.
    On ne compose rien, on ne juge rien — on borne, parce que ce texte vient
    de l'agent et part dans un écran.
    """
    outil = (demande or {}).get("toolCall") or {}
    if not isinstance(outil, dict):
        return ""
    morceaux = outil.get("content")
    if isinstance(morceaux, dict):
        morceaux = [morceaux]
    if not isinstance(morceaux, list):
        return ""
    for morceau in morceaux:
        if not isinstance(morceau, dict):
            continue
        for cle in ("newText", "text"):
            texte = morceau.get(cle)
            if isinstance(texte, str) and texte:
                return texte[:1000]
    return ""
