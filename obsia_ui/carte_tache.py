"""La carte d'une tâche planifiée proposée par un agent (2026-12-29).

Le registre privé (`PROJETS/tâches-planifiées/`) est fermé en écriture aux agents isolés :
une commande écrite là serait lancée plus tard sous le compte de la personne. L'agent la
propose dans un bloc de sa réponse ; la personne lit le texte entier et tranche.

    ````tache
    nom: menage-du-soir
    ---
    (le fichier entier, frontmatter compris)
    ````

`geste: suspendre`, sans texte, passe `actif` à faux. Deux accords, jamais un seul :
`ecrire` met la tâche au registre, `activer` lance l'installateur d'OBSIA pour elle seule.
Le bloc est relu et rejugé à l'accord ; un fichier changé entre-temps arrête tout.
"""
from __future__ import annotations

import difflib
import os
import re
import subprocess
import sys
import tempfile
import unicodedata

from . import acces, courrier, ecritures, garde_des_secrets, isolation, ligne_de_tour, vault

REGISTRE = ("PROJETS", "tâches-planifiées")
PUBLIQUES = ("OBSIA", "IA", "tâches")
INSTALLATEUR = ("OBSIA", "IA", "skills", "cron", "scripts", "appliquer_taches.py")
#: Le contradicteur et le dépanneur n'en proposent pas ; un agent à venir non plus.
AGENTS = frozenset({"assistant", "administrateur", "batisseur"})
MOTIF = re.compile(r"^(`{3,})tache[ \t]*$")
NOM = re.compile(r"[a-z0-9][a-z0-9-]{0,60}")
CLES = {"schema": "1", "kind": "tâche", "name": "", "description": "", "module": "", "mode": "agent|commande",
        "quand": "", "fuseau": "", "exécutant": "local|harness", "actif": "true|false", "agent": ""}
LONGUEUR = 40_000
DELAI = 60
#: Ce que l'installateur reçoit : de quoi joindre systemd, aucun secret de l'interface.
TRANSMISES = ("PATH", "HOME", "LANG", "USER", "XDG_RUNTIME_DIR", "DBUS_SESSION_BUS_ADDRESS")

REFUS = {
    "second_bloc": "deux tâches dans une même réponse : une seule à la fois.",
    "cloture_ambigue": "le bloc `tache` se referme avant la fin : il s'ouvre de quatre accents graves, pas de trois.",
    "agent_refuse": "cet agent ne propose pas de tâche planifiée.",
    "geste_inconnu": "ce geste n'existe pas : écrire, ou suspendre.",
    "nom_invalide": "le nom de la tâche est absent ou mal formé (minuscules, chiffres et tirets).",
    "nom_public": "une tâche de ce nom existe déjà dans le dépôt d'OBSIA : elle s'y modifie par une PR.",
    "nom_different": "le nom annoncé n'est pas celui du texte.",
    "sans_texte": "le bloc `tache` ne porte pas le texte de la tâche.",
    "trop_long": f"le texte dépasse {LONGUEUR} signes.",
    "invisible": "le texte porte un caractère invisible : ce qui s'affiche ne serait pas ce qui s'exécute.",
    "secret": "le texte porte ce qui ressemble à un secret : rien n'est écrit.",
    "entete_invalide": "l'en-tête de la tâche n'est pas conforme.",
    "sans_commande": "la tâche ne dit pas quoi lancer (section « Commande » ou « Instruction »).",
    "acces_illisibles": "les accès aux dossiers ne se lisent pas : rien ne peut être proposé.",
    "reservee": "cette tâche est réservée à un autre agent.",
    "lien": "un lien occupe la place de cette tâche, ou du registre.",
    "inconnue": "aucune tâche de ce nom au registre.",
    "identique": "la tâche est déjà ainsi : rien à écrire.",
    "a_change": "la tâche a changé depuis cette carte : demande à l'agent de la proposer à nouveau.",
    "echec": "l'écriture a échoué : la tâche n'a pas changé.",
}


class Refus(Exception):
    def __init__(self, code: str, detail: str = "") -> None:
        super().__init__(code)
        self.dit = {"code": code, "motif": REFUS[code] + (f" ({detail})" if detail else "")}


def extraire(texte: str) -> tuple[str, list[dict]]:
    """Retire les blocs `tache` de la réponse, et les rend."""
    return courrier.extraire(texte, MOTIF)


def fuseau_local() -> str:
    """Le fuseau de cette machine, seul que l'installateur applique ; vide s'il ne se lit pas."""
    if not os.path.lexists("/etc/localtime"):
        return "UTC"
    return os.path.realpath("/etc/localtime").partition("/zoneinfo/")[2]


def _entete(texte: str) -> dict[str, str]:
    """L'en-tête, une clé par ligne. Strict : une valeur sur plusieurs lignes irait telle
    quelle dans l'unité systemd, une clé en double se lirait autrement ailleurs."""
    lignes = texte.split("\n")
    if lignes[0] != "---" or "---" not in lignes[1:]:
        raise Refus("entete_invalide", "il manque")
    champs: dict[str, str] = {}
    for ligne in lignes[1:lignes.index("---", 1)]:
        cle, deux_points, valeur = ligne.partition(": ")
        valeur = valeur.strip()
        if not deux_points or cle not in CLES or cle in champs or not valeur or valeur[0] in "|>&*!{[#":
            raise Refus("entete_invalide", f"ligne « {ligne[:60]} »")
        # Jugée brute : pour l'installateur, `"false"` entre guillemets est vrai.
        if CLES[cle] and valeur not in CLES[cle].split("|"):
            raise Refus("entete_invalide", f"`{cle}` attend {CLES[cle].replace('|', ' ou ')}, sans guillemets")
        # Un texte qu'il lirait comme un nombre ou un vrai/faux l'arrêterait, pour toutes les tâches.
        if not CLES[cle] and (valeur.isdigit() or valeur.lower() in ("true", "false")):
            raise Refus("entete_invalide", f"`{cle}` attend un texte")
        if len(valeur) > 1 and valeur[0] == valeur[-1] and valeur[0] in "\"'":
            valeur = valeur[1:-1]
        champs[cle] = valeur
    if manquantes := [c for c in CLES if c not in champs and (c != "agent" or champs.get("mode") == "agent")]:
        raise Refus("entete_invalide", f"il manque `{manquantes[0]}`")
    if len(champs["quand"].split()) != 5:
        raise Refus("entete_invalide", "`quand` attend cinq champs")
    return champs


def _section(texte: str, titre: str) -> str:
    """La section que l'installateur lira, jusqu'au titre suivant : la même coupe que lui."""
    debut = re.search(rf"^## +{titre} *$", texte, re.M)
    if not debut:
        return ""
    reste = texte[debut.end():]
    suite = re.search(r"^## ", reste, re.M)
    return (reste[:suite.start()] if suite else reste).strip()


def _reservee(donnees: str, agent: str, relatif: str) -> bool:
    """Cachée à quelqu'un ; lève si elle l'est à cet agent."""
    try:
        regles = acces.lire(donnees)
        proches = [c for c in regles if relatif == c or relatif.startswith(c + "/")]
        regle = regles[max(proches, key=len)] if proches else {}
        niveau = regle.get(isolation.UTILISATEURS.get(agent, ""), regle["defaut"]) if regle else "lit"
    except (acces.AccesIllisibles, KeyError, AttributeError) as exc:
        raise Refus("acces_illisibles") from exc
    if niveau == "cache":
        raise Refus("reservee")
    return "cache" in regle.values()


def _juger(coffre: str, donnees: str, bloc: dict, agent: str, carte: dict) -> None:
    """Remplit la carte depuis le bloc, ou lève `Refus`."""
    if bloc.get("ambigu"):
        raise Refus("cloture_ambigue")
    try:
        permis = agent in AGENTS and not vault.lire_agent(coffre, agent).read_only
    except (vault.AgentIntrouvable, vault.CoffreIntrouvable, vault.FicheIllisible):
        permis = False
    if not permis:
        raise Refus("agent_refuse")
    tete, separateur, texte = f"{bloc.get('corps') or ''}\n".partition("\n---\n")
    champs = {c.strip(): v.strip() for c, _, v in (ligne.partition(":") for ligne in tete.splitlines())}
    geste, nom = champs.get("geste") or "ecrire", champs.get("nom", "")
    if geste not in ("ecrire", "suspendre"):
        raise Refus("geste_inconnu")
    if not NOM.fullmatch(nom) or nom == "sommaire":
        raise Refus("nom_invalide")
    chemin = os.path.join(*REGISTRE, f"{nom}.md")
    absolu = os.path.join(coffre, chemin)
    if os.path.lexists(os.path.join(coffre, *PUBLIQUES, f"{nom}.md")):
        raise Refus("nom_public")
    if os.path.islink(absolu) or os.path.realpath(os.path.dirname(absolu)) != os.path.join(
            os.path.realpath(coffre), *REGISTRE):
        raise Refus("lien")
    reservee = _reservee(donnees, agent, "/".join((*REGISTRE, f"{nom}.md")))
    empreinte = ecritures.empreinte(absolu)
    avant = ecritures.lire(absolu) if empreinte else ""
    if geste == "suspendre":
        if not empreinte:
            raise Refus("inconnue")
        texte = re.sub(r"""^actif: *["']?true["']? *$""", "actif: false", avant, count=1, flags=re.M | re.I)
    elif not separateur or not texte.strip():
        raise Refus("sans_texte")
    else:
        texte = texte.strip("\n") + "\n"
    if len(texte) > LONGUEUR:
        raise Refus("trop_long")
    if any(unicodedata.category(c) in ("Cc", "Cf", "Cs", "Zl", "Zp") and c not in "\n\t" for c in texte):
        raise Refus("invisible")
    if forme := garde_des_secrets.forme_reconnue(texte):
        raise Refus("secret", forme)
    entete = _entete(texte)
    if entete["name"] != nom:
        raise Refus("nom_different")
    local, actif = entete["exécutant"] == "local", entete["actif"] == "true"
    if local and actif and entete["fuseau"] != fuseau_local():
        raise Refus("entete_invalide", f"`fuseau` attend celui de cette machine : {fuseau_local() or 'illisible'}")
    if "agent" in entete:
        try:
            vault.lire_agent(coffre, entete["agent"])
        except (vault.AgentIntrouvable, vault.CoffreIntrouvable, vault.FicheIllisible) as exc:
            raise Refus("entete_invalide", "`agent` ne nomme aucun agent du coffre") from exc
    lance = _section(texte, "Instruction" if entete["mode"] == "agent" else "Commande")
    if not lance:
        raise Refus("sans_commande")
    if texte == avant:
        raise Refus("identique")
    difference = "".join(difflib.unified_diff(avant.splitlines(keepends=True), texte.splitlines(keepends=True),
                                              "au registre", "proposé", n=3))
    carte.update(geste=geste, nom=nom, chemin=chemin, nouvelle=not empreinte, empreinte=empreinte, texte=texte,
                 apercu=difference if empreinte else texte, lance=lance, reservee=reservee,
                 **{c: entete[c] for c in ("description", "mode", "quand", "fuseau")},
                 execute=entete.get("agent", ""), local=local, actif=actif)


def analyser(coffre: str, donnees: str, blocs: list[dict], agent: str) -> dict:
    """La carte que la personne lira. N'écrit rien."""
    carte = {"statut": "refuse", "refus": None, "de": agent, "instance": "", "sortie": "", "commit": "",
             "bloc": blocs[0]}
    try:
        if len(blocs) > 1:
            raise Refus("second_bloc")
        _juger(coffre, donnees, blocs[0], agent, carte)
        carte["statut"] = "en_attente"
    except Refus as exc:
        carte["refus"] = exc.dit
    return carte


def _poser(absolu: str, texte: str, empreinte: str) -> None:
    """Écrit à côté puis met en place, si le registre est encore celui de la carte."""
    descripteur, provisoire = tempfile.mkstemp(dir=os.path.dirname(absolu), prefix=".tache-", suffix=".tmp")
    try:
        with os.fdopen(descripteur, "w", encoding="utf-8") as f:
            f.write(texte)
        os.chmod(provisoire, 0o644)
        if empreinte:
            if ecritures.empreinte(absolu) != empreinte:
                raise Refus("a_change")
            os.replace(provisoire, absolu)
        else:
            try:
                os.link(provisoire, absolu)  # refuse d'écraser, contrairement au renommage
            except FileExistsError as exc:
                raise Refus("a_change") from exc
    finally:
        if os.path.lexists(provisoire):
            os.unlink(provisoire)


def ecrire(coffre: str, donnees: str, carte: dict, agent: str) -> dict:
    """Le premier accord : la tâche entre au registre, telle que la carte l'a montrée."""
    neuve = analyser(coffre, donnees, [carte["bloc"]], agent)
    try:
        if neuve["refus"]:
            raise Refus("a_change") if neuve["refus"]["code"] in ("identique", "inconnue") else _Rejuge(neuve["refus"])
        if neuve["empreinte"] != carte["empreinte"]:
            raise Refus("a_change")
        absolu = os.path.join(coffre, neuve["chemin"])
        temoins = []
        # Une tâche cachée à un agent ne se recopie pas là où il lit.
        if not neuve["reservee"]:
            jour = ecritures.maintenant()
            temoins = [os.path.join(coffre, "_MAINTENANCE", "previews", ecritures.ecrire_preview(
                coffre, absolu, agent, neuve["apercu"], jour,
                provenance=f"proposée par l'agent {agent} et accordée par la personne le {jour}",
                applique_par="l'interface, sur cet accord"))]
        _poser(absolu, neuve["texte"], neuve["empreinte"])
    except Refus as exc:
        return dict(carte, statut="refuse", refus=exc.dit)
    except OSError as exc:
        return dict(carte, statut="refuse", refus=Refus("echec", type(exc).__name__).dit)
    neuve.update(statut="ecrite", ecrit=ecritures.empreinte_texte(neuve["texte"]),
                 instance="en_attente" if neuve["local"] else "")
    try:
        ecritures.journaliser(coffre, f"tâche planifiée `{neuve['nom']}` {'créée' if neuve['nouvelle'] else 'modifiée'} "
                                      f"au registre, proposée par `{agent}`, sur l'accord de la personne")
        neuve["commit"] = ligne_de_tour.commiter_ecriture(
            coffre, [absolu, *temoins], f"Tâche planifiée {neuve['nom']} : proposée par {agent}, accordée",
            cible=absolu, attendu=neuve["texte"])
    except (ligne_de_tour.LigneRefusee, OSError, subprocess.SubprocessError) as exc:
        neuve["sortie"] = f"Écrite, mais pas enregistrée dans l'historique du coffre ({type(exc).__name__})."
    return neuve


class _Rejuge(Refus):
    """Un refus déjà mis en mots par `analyser`."""

    def __init__(self, dit: dict) -> None:
        Exception.__init__(self, dit["code"])
        self.dit = dit


def activer(coffre: str, carte: dict) -> dict:
    """Le second accord : l'installateur d'OBSIA pose, corrige ou retire le déclencheur de
    cette tâche. Son code de retour ne dit pas tout : le déclencheur est relu après lui."""
    nom = carte["nom"]
    if ecritures.empreinte(os.path.join(coffre, carte["chemin"])) != carte["ecrit"]:
        return dict(carte, instance="echec", sortie=REFUS["a_change"])
    env = {c: os.environ[c] for c in TRANSMISES if c in os.environ}
    try:
        r = subprocess.run([sys.executable, os.path.join(coffre, *INSTALLATEUR), "--tache", nom, "--appliquer"],
                           capture_output=True, text=True, errors="replace", timeout=DELAI, env=env, cwd=coffre,
                           stdin=subprocess.DEVNULL)
        arme = subprocess.run(["systemctl", "--user", "is-enabled", f"obsia-{nom}.timer"], capture_output=True,
                              timeout=DELAI, env=env, stdin=subprocess.DEVNULL).returncode == 0
    except (OSError, subprocess.SubprocessError) as exc:
        return dict(carte, instance="echec", sortie=f"L'installateur n'a pas abouti ({type(exc).__name__}).")
    faite = r.returncode == 0 and arme == carte["actif"]
    ecritures.journaliser(coffre, f"déclencheur de la tâche `{nom}` {'posé' if carte['actif'] else 'retiré'} "
                                  f"sur l'accord de la personne : {'fait' if faite else 'ÉCHEC'}")
    return dict(carte, instance="faite" if faite else "echec", sortie=(r.stdout + r.stderr).strip()[-4000:])
