"""Le harnais d'outils des modèles directs — tranche H1, lire (2026-11-15).

Un modèle servi par une API compatible OpenAI n'a aucun outil : l'interface
lui en offre, et les exécute elle-même. Ce module tient la boucle d'un tour :
le modèle répond ; s'il appelle un outil, l'appel passe par **la même
décision** qu'une demande d'agent ACP (`demander`, que la session fournit :
classement des chemins, niveau, pupitre), puis s'exécute, et son résultat
revient au modèle, qui reprend — jusqu'à une réponse sans appel.

Ce que ce module garde, et qui est le sujet :

- **un seul jeu de règles** : il ne juge rien lui-même, sauf la garde des
  secrets (`chemin_lisible`), reposée après l'accord — une lecture accordée
  par erreur n'ouvre toujours pas `~/.ssh` ;
- **le niveau ne part jamais au modèle** : il reçoit le contenu, ou
  « Refusé » avec une raison qui ne nomme pas le niveau ;
- **les appels d'un message passent un par un**, dans l'ordre : un appel qui
  attend une décision suspend les suivants ;
- **une lecture est bornée**, et la troncature se dit.

Ce module ne connaît ni HTTP ni la session : un fournisseur, une décision et
la racine du coffre lui suffisent.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import signal
import subprocess
import threading
import time
from dataclasses import dataclass, field
from typing import Callable, Iterator

from . import acces, bornes, client_mcp, commandes_longues, ecritures, ligne_de_tour, masquage, mcp as module_mcp, niveaux, relais as module_relais, ssh_admin as module_ssh_admin
from .permissions import APRES_UN_REFUS_OFFICE, HorsZone, _candidat, _secret, chemin_lisible, zones_autorisees
from .providers.base import Morceau

#: Ce qu'une lecture rend au plus, en caractères.
LIMITE_LECTURE = 64_000
#: Appels d'outils permis par tour (le « continuer » est H5).
PLAFOND_DEFAUT = 25
#: Le même appel (même outil, mêmes arguments) émis ce nombre de fois de suite
#: est une boucle : le tour s'arrête là, sans exécuter l'appel une fois de plus.
REPETITION_BOUCLE = 3

OUTILS = [
    {
        "type": "function",
        "function": {
            "name": "lire",
            "description": "Lit un fichier texte et rend son contenu. "
                           "Chemin absolu, ou relatif à la racine du coffre.",
            "parameters": {
                "type": "object",
                "properties": {"chemin": {"type": "string", "description": "Le fichier à lire."}},
                "required": ["chemin"],
            },
        },
    },
]

#: Ce qu'une écriture porte au plus, en caractères.
LIMITE_ECRITURE = 200_000

OUTILS.append({
    "type": "function",
    "function": {
        "name": "ecrire",
        "description": "Écrit un fichier texte en entier (le crée ou le remplace). "
                       "Chemin absolu, ou relatif à la racine du coffre. Dans le coffre, "
                       "l'interface commite elle-même l'écriture : ne lance pas git add "
                       "ni git commit pour ce fichier.",
        "parameters": {
            "type": "object",
            "properties": {
                "chemin": {"type": "string", "description": "Le fichier à écrire."},
                "contenu": {"type": "string", "description": "Le contenu complet du fichier."},
            },
            "required": ["chemin", "contenu"],
        },
    },
})

#: Ce qu'une commande rend au plus au modèle, en caractères (la fin).
LIMITE_SORTIE = 16_000
#: Une commande se juge à son **silence**, pas à sa durée (décision de
#: l'utilisateur, 2026-11-15) : des suites de tests durent des heures. Muette
#: plus de `SILENCE_COMMANDE` secondes, elle est tuée ; `DELAI_COMMANDE` n'est
#: qu'un garde-fou contre l'oubli. Le bouton « arrêter » et l'arrêt du tour
#: restent le vrai frein. Mesure : la suite d'OBSIA-UI dure ~16 min (969 s).
SILENCE_COMMANDE = 1800.0
DELAI_COMMANDE = 6 * 3600.0
#: Ce que l'écran garde de la sortie pendant qu'elle tourne, en caractères.
LIMITE_SUIVI = 8_000
#: Les seules variables d'environnement qu'une commande reçoit : le service
#: tourne sous `sops exec-env`, ses secrets sont dans son environnement.
# Source unique, partagée avec le client MCP (revue #222).
_ENV_PERMIS = client_mcp.ENV_PERMIS
#: La configuration git qui lance un programme, coupée par l'environnement
#: (GIT_CONFIG_COUNT, git ≥ 2.31) : elle l'emporte sur les fichiers du dépôt.
_GIT_NEUTRE = (("core.hooksPath", "/dev/null"), ("core.fsmonitor", "false"),
               ("core.pager", "cat"), ("diff.external", ""), ("core.editor", "true"),
               ("core.sshCommand", "false"), ("core.gitProxy", ""))
ENV_GIT_SANS_EXECUTION = {"GIT_CONFIG_COUNT": str(len(_GIT_NEUTRE)), "GIT_PAGER": "cat",
                          "GIT_EXTERNAL_DIFF": "", **{
    k: v for i, (cle, valeur) in enumerate(_GIT_NEUTRE)
    for k, v in ((f"GIT_CONFIG_KEY_{i}", cle), (f"GIT_CONFIG_VALUE_{i}", valeur))}}
_SUDO = re.compile(r"(?:^|[\s;&|()`$])sudo(?:\s|$)")

OUTILS.append({
    "type": "function",
    "function": {
        "name": "terminal",
        # Ce qui se demande, dit au modèle : sans cela il tombe sur des
        # cartes qu'il ne peut pas prévoir. Le niveau, lui, ne part pas.
        "description": "Lance une commande shell (une par appel) dans le dossier du projet, "
                       "et rend sa sortie et son code de sortie. Attendent toujours l'accord de la "
                       "personne : supprimer hors du worktree ou sans retour possible (git reset "
                       "--hard, git clean -f…), forcer un push, fusionner ou publier, agir sur une "
                       "autre machine (ssh, scp, rsync) ou un service, écrire hors de ta zone, "
                       "envoyer des données à l'extérieur, lire un fichier de clé ou de mot de "
                       "passe. Range tes essais dans ~/.cache/obsia-essais/ ou /tmp/ : y écrire et y "
                       "supprimer est libre. Les autres commandes peuvent aussi se demander, selon le réglage "
                       "de la personne.",
        "parameters": {
            "type": "object",
            "properties": {
                "commande": {"type": "string", "description": "La commande à lancer."},
                "explication": {"type": "string", "description":
                                "Ce que fait la commande, en une phrase courte et en français courant, pour "
                                "une personne qui ne lit pas le code. Elle s'affiche sur la carte d'accord."},
            },
            "required": ["commande", "explication"],
        },
    },
})


@dataclass
class ContexteTerminal:
    """Ce qu'une commande du harnais reçoit de la session : où tourner, quand
    s'arrêter (bouton ou tour annulé), combien de silence et de temps au plus, et à qui
    montrer sa sortie pendant qu'elle tourne."""
    dossier: str
    arret: threading.Event = field(default_factory=threading.Event)
    delai: float = DELAI_COMMANDE
    silence: float = SILENCE_COMMANDE
    suivi: Callable[[dict], None] = lambda etat: None
    #: N1 : où un chemin absolu d'une lecture sans carte peut tomber (le
    #: coffre, le dossier des worktrees) — et ce que le bac doit rendre
    #: visible en lecture seule.
    zones: tuple = ()
    #: PR n°2 du relais (2026-11-24) : la socket du relais **de cette
    #: instance**. Le bac d'une commande a le réseau coupé ; tout ce qui sort
    #: passe par là, sous le pont `direct`. Vide ou relais mort : aucune
    #: commande ne se lance — fail-closed, comme le bac des sous-agents.
    socket_relais: str = ""
    #: Pont `admin` (2026-11-24) : la version du tour est cochée « accès
    #: distant » — ssh vers les machines de `~/.ssh/config`, par l'agent de
    #: l'interface. Posé par la session depuis la version, jamais par le modèle.
    acces_distant: bool = False
    #: Tranche 2 de la carte réseau : l'identité « session/agent » que le
    #: relais lit à la socket du pont (jamais affirmée depuis le bac) ; vide,
    #: le pont nu d'avant.
    identite_relais: str = ""
    #: Les zones où l'agent du tour **écrit** (`permissions.zones_autorisees` :
    #: coffre et ses propres worktrees) — pas celles où il lit : la garde
    #: d'après l'accord de `ecrire` s'y cale (relecture de la PR #283).
    zones_ecriture: tuple = ()
    #: Les accès par dossier, relus à chaque outil : lire et écrire s'y tiennent aussi.
    murs: "Callable[[], acces.Murs] | None" = None


#: Ce que le modèle lit après un refus : sans la cause dite, un petit modèle
#: croit à un chemin faux et retente (essai réel lfm2.5, 2026-11-15). Et
#: sans l'auteur dit, il prend un refus d'office pour un « non » de la
#: personne (séance du 2026-11-25) : la session pose `refus_office` sur la
#: demande quand c'est elle qui refuse.
_PAS_UN_CHEMIN = "ce n'est pas une erreur de chemin."


def _refus(demande: dict, verdict, quoi: str) -> str:
    raison = demande.get("refus_office")
    if raison:
        # Pas d'« autre chemin » suggéré : un secret refusé à la lecture se
        # relirait par une commande (relecture adverse de la PR #282).
        return (f"Refusé d'office par OBSIA-UI, pas par la personne : {quoi} — {raison} "
                f"{_PAS_UN_CHEMIN} {APRES_UN_REFUS_OFFICE}")
    if verdict is False:
        return f"Refusé : {quoi} est refusée par la personne — {_PAS_UN_CHEMIN} Ne la retente pas : dis-le, ou demande."
    return f"Refusé : {quoi} n'a pas été accordée (personne n'a répondu) — {_PAS_UN_CHEMIN} Dis-le, ou redemande."

#: Les options d'une demande : un accord valable une fois, ou un refus.
_OPTIONS = [
    {"optionId": "allow_once", "name": "Autoriser une fois", "kind": "allow_once"},
    {"optionId": "reject_once", "name": "Refuser", "kind": "reject_once"},
]


def _ferme(murs, chemin: str, ecriture: bool = False) -> str:
    """Pourquoi les accès par dossier ferment ce chemin, ou vide."""
    if murs is None:
        return ""
    try:
        return murs().refus(chemin, ecriture)
    except acces.AccesIllisibles as exc:
        return str(exc)


def _refus_du_mur(raison: str, quoi: str) -> str:
    return _refus({"refus_office": raison}, False, quoi)


def _absolu(chemin_coffre: str, chemin: str) -> str:
    chemin = os.path.expanduser(chemin)
    return os.path.normpath(chemin if os.path.isabs(chemin) else os.path.join(chemin_coffre, chemin))


def lire(arguments: str, demander: Callable[[dict], bool | None], chemin_coffre: str, murs=None) -> str:
    """Le résultat d'un appel `lire`, tel qu'il part au modèle."""
    try:
        valeurs = json.loads(arguments or "{}")
    except ValueError:
        return "Erreur : les arguments ne sont pas du JSON valide."
    chemin = valeurs.get("chemin") if isinstance(valeurs, dict) else None
    if not isinstance(chemin, str) or not chemin.strip():
        return "Erreur : l'argument « chemin » manque."
    cible = _absolu(chemin_coffre, chemin.strip())
    if raison := _ferme(murs, cible):
        return _refus_du_mur(raison, f"la lecture de « {cible} »")
    demande = {
        "toolCall": {
            "kind": "read",
            "title": f"Lire {cible}",
            "rawInput": {"path": cible},
            "locations": [{"path": cible}],
        },
        "options": _OPTIONS,
    }
    verdict = demander(demande)
    if verdict is not True:
        return _refus(demande, verdict, f"la lecture de « {cible} »")
    try:
        cible = chemin_lisible(chemin_coffre, cible)
    except HorsZone as exc:
        return f"Refusé : {exc}"
    if raison := _ferme(murs, cible):  # une règle a pu être posée pendant la question
        return _refus_du_mur(raison, f"la lecture de « {cible} »")
    if os.path.isdir(cible):
        return f"Erreur : « {cible} » est un dossier."
    try:
        with open(cible, encoding="utf-8", errors="replace") as fichier:
            contenu = fichier.read(LIMITE_LECTURE + 1)
    except FileNotFoundError:
        return f"Erreur : « {cible} » n'existe pas." + _voisins(chemin_coffre, cible, murs)
    except OSError as exc:
        return f"Erreur : « {cible} » ne se lit pas ({exc.strerror or exc})."
    if len(contenu) > LIMITE_LECTURE:
        contenu = contenu[:LIMITE_LECTURE] + f"\n[… tronqué : au-delà de {LIMITE_LECTURE} caractères]"
    return contenu


#: Noms rendus au plus quand une lecture échoue.
LIMITE_VOISINS = 50


def _voisins(chemin_coffre: str, cible: str, murs=None) -> str:
    """Les fichiers du dossier parent, pour qu'un petit modèle corrige un nom
    mal recopié (tiret long, accents) sans quatrième outil. Le dossier passe la
    garde des secrets et reste dans le coffre ; les éléments cachés ne sont
    jamais nommés."""
    parent = os.path.dirname(cible)
    try:
        parent = chemin_lisible(chemin_coffre, parent)
        racine = os.path.realpath(chemin_coffre)
        # Hors du coffre, aucun nom ne part : lire un fichier accordé
        # n'accorde pas l'inventaire de son dossier (revue #206).
        if os.path.commonpath([racine, os.path.realpath(parent)]) != racine:
            return ""
        regles = murs() if murs is not None else None
        noms = sorted(n for n in os.listdir(parent) if not n.startswith(".")
                      and not (regles and regles.refus(os.path.join(parent, n))))
    except (HorsZone, OSError, acces.AccesIllisibles):
        return ""
    if not noms:
        return ""
    reste = f" (et {len(noms) - LIMITE_VOISINS} autres)" if len(noms) > LIMITE_VOISINS else ""
    return "\nFichiers de ce dossier : " + ", ".join(noms[:LIMITE_VOISINS]) + reste


def _depot_de(chemin: str) -> str:
    """La racine du dépôt git qui contient ce chemin, ou `""`."""
    dossier = os.path.dirname(chemin)
    while True:
        if os.path.exists(os.path.join(dossier, ".git")):
            return dossier
        parent = os.path.dirname(dossier)
        if parent == dossier:
            return ""
        dossier = parent


def ecrire(arguments: str, demander: Callable[[dict], bool | None], chemin_coffre: str,
           agent: str = "", zones: tuple | None = None, murs=None) -> str:
    """Le résultat d'un appel `ecrire`. Dans le coffre — son dépôt de données —
    une écriture accordée laisse ses témoins (§7.4) : copie datée ou note de
    création, preview, journal, puis l'effet constaté. Dans un dépôt de code
    (`code/`, son propre git) ou hors du coffre, git sert de retour arrière :
    pas de copie (décision de l'utilisateur, 2026-11-15)."""
    try:
        valeurs = json.loads(arguments or "{}")
    except ValueError:
        return "Erreur : les arguments ne sont pas du JSON valide."
    valeurs = valeurs if isinstance(valeurs, dict) else {}
    chemin, contenu = valeurs.get("chemin"), valeurs.get("contenu")
    if not isinstance(chemin, str) or not chemin.strip():
        return "Erreur : l'argument « chemin » manque."
    if not isinstance(contenu, str):
        return "Erreur : l'argument « contenu » manque (le texte complet du fichier)."
    if len(contenu) > LIMITE_ECRITURE:
        return f"Erreur : le contenu dépasse {LIMITE_ECRITURE} caractères."
    # Le chemin **résolu** est celui qu'on montre et qu'on juge ; après
    # l'accord, il doit être le même — un lien posé entre-temps ne détourne
    # pas l'écriture (revue #209).
    cible = _candidat(_absolu(chemin_coffre, chemin.strip()))
    if raison := _ferme(murs, cible, ecriture=True):
        return _refus_du_mur(raison, f"l'écriture de « {cible} »")
    if os.path.isdir(cible):
        return f"Erreur : « {cible} » est un dossier."
    racine = os.path.realpath(chemin_coffre)
    dans_coffre = os.path.commonpath([racine, cible]) == racine
    if dans_coffre and cible != racine:
        premier = os.path.relpath(cible, racine).split(os.sep)[0]
        if os.path.dirname(os.path.relpath(cible, racine)) and not os.path.isdir(os.path.join(racine, premier)):
            return f"Erreur : « {premier} » n'existe pas — seule la personne crée un dossier de premier niveau du coffre."
    diff = ecritures.diff_de(cible, contenu)
    demande = {
        "toolCall": {
            "kind": "edit",
            "title": f"Écrire {cible}",
            "rawInput": {"path": cible, "content": contenu},
            "locations": [{"path": cible}],
            "content": [{"type": "content", "text": diff}],
        },
        "options": _OPTIONS,
    }
    verdict = demander(demande)
    if verdict is not True:
        return _refus(demande, verdict, f"l'écriture de « {cible} »")
    reel = _candidat(cible)
    if reel != cible or os.path.islink(cible):
        return f"Refusé : « {cible} » a changé de cible depuis l'accord (lien) : rien n'est écrit."
    try:  # relues : une règle a pu être posée pendant la question
        regles = murs() if murs is not None else None
    except acces.AccesIllisibles as exc:
        return _refus_du_mur(str(exc), f"l'écriture de « {cible} »")
    if regles is not None and (raison := regles.refus(reel, ecriture=True)):
        return _refus_du_mur(raison, f"l'écriture de « {cible} »")
    # Hors des zones de la session (coffre, worktrees), tout élément caché
    # est un secret, même accordé : un `sitecustomize.py` accordé de bonne foi s'exécuterait plus tard
    # (contre-relecture de la PR #282). Dans une zone, seuls `.git`, `.ssh`…
    # Sans zones données : celles du coffre pour cet agent, sans worktree.
    if zones is None:
        zones = tuple(zones_autorisees(chemin_coffre, agent))
    zones = [os.path.realpath(z) for z in zones if z]
    en_zone = any(os.path.commonpath([z, reel]) == z for z in zones)
    raison = _secret(reel, zones + [racine], ecriture_en_zone=en_zone)
    if raison:
        return f"Refusé : « {cible} » : {raison}."
    temoins = dans_coffre and _depot_de(reel) in ("", racine)
    # La copie datée et le preview d'une note réservée la rendraient lisible hors de son
    # mur : son historique Git en tient lieu, à condition de porter la version remplacée.
    reservee = temoins and regles is not None and regles.reserve(reel)
    if reservee and os.path.exists(reel) and not ligne_de_tour.est_commite(racine, reel):
        return (f"Refusé : « {cible} » est une note réservée et sa version actuelle n'est pas dans le dernier "
                "commit du coffre : l'écraser pourrait la perdre. Dis-le à la personne.")
    avant = ecritures.empreinte(reel)
    traces = []
    try:
        os.makedirs(os.path.dirname(reel), exist_ok=True)
        if temoins and not reservee:
            if os.path.exists(reel):
                traces.append(os.path.join(racine, "_MAINTENANCE", "copies", ecritures.copie_datee(racine, reel)))
            else:
                traces.append(os.path.join(racine, "_MAINTENANCE", "copies", ecritures.note_de_creation(racine, reel)))
            traces.append(os.path.join(racine, "_MAINTENANCE", "previews",
                                       ecritures.ecrire_preview(racine, reel, agent or "modèle direct", diff)))
        temporaire = f"{reel}.harnais-tmp"
        try:
            with open(temporaire, "w", encoding="utf-8") as fichier:
                fichier.write(contenu)
            os.replace(temporaire, reel)
        finally:
            if os.path.exists(temporaire):
                os.unlink(temporaire)
    except OSError as exc:
        return f"Erreur : « {cible} » ne s'écrit pas ({exc.strerror or exc})."
    if temoins:
        relatif = os.path.relpath(reel, racine)
        # Le journal se lit par tous : il ne nomme pas une note réservée.
        ecritures.journaliser(racine, f"harnais d'outils : {agent or 'modèle direct'} a écrit "
                                      f"{'une note réservée' if reservee else relatif}")
    if not ecritures.constate(reel, avant, ecritures.empreinte_texte(contenu)):
        return f"Erreur : l'écriture de « {cible} » n'a pas été constatée sur le disque."
    ecrit = f"Écrit : « {cible} » ({len(contenu)} caractères)"
    if not temoins:
        return ecrit + "."
    # Le serveur commite ce qu'il a écrit dans le dépôt de données (2026-12-11) :
    # le bac du terminal n'y a pas accès en écriture. Le journal reste hors du
    # commit — il porte aussi les lignes des autres écrivains.
    relatif = os.path.relpath(reel, racine)
    try:
        sha = ligne_de_tour.commiter_ecriture(
            racine, [reel] + [t for t in traces if not t.endswith(os.sep)],
            f"obsia-ui : ecrire ({agent or 'modèle direct'}) — {relatif}", cible=reel, attendu=contenu)
    except ligne_de_tour.LigneRefusee as exc:
        return f"{ecrit}, non commité : {exc}. Dis-le ; ne présente pas l'écriture comme commitée."
    return f"{ecrit}, commité ({sha[:12]})." if sha else ecrit + "."


def _tuer(processus: subprocess.Popen) -> None:
    """Le groupe entier : la commande et ses enfants."""
    for sig, attente in ((signal.SIGTERM, 2.0), (signal.SIGKILL, 2.0)):
        try:
            os.killpg(processus.pid, sig)
        except ProcessLookupError:
            return
        try:
            processus.wait(timeout=attente)
            return
        except subprocess.TimeoutExpired:
            continue


def argv_du_bac(bwrap: str, dossier: str, maison: str, lectures=(),
                socket_relais: str = "", murs: "acces.Murs | None" = None, durable: bool = False) -> list[str]:
    """Le bac d'une commande du harnais (revue #212, contrat §4) :

    - `/proc` isolé (`--unshare-pid`) : le service, son environnement — et
      ses secrets, injectés par `sops exec-env` — sont invisibles ;
    - tout en lecture seule, sauf le dossier de travail et un `/tmp` jetable ;
      `$HOME` et tout `/run` (bus, tailscaled, resolved, relais) masqués ;
    - `no_new_privs` (posé par bwrap) : `sudo`, même déguisé, ne s'élève pas ;
    - le bac est l'init de son espace de processus : le tuer tue tout ce qu'il
      contient, même un petit-fils détaché par `setsid` (`--die-with-parent`
      couvre la mort du service) ;
    - `--new-session` : pas d'injection dans un terminal ;
    - les journaux des commandes longues masqués : ils sont à d'autres conversations ;
    - le dossier des sockets du relais masqué, la socket du pont seule remontée
      (`relais.masque_des_sockets`) : où que vive `XDG_RUNTIME_DIR`.

    Réseau coupé (`--unshare-net`, PR n°2 du relais, 2026-11-24 — la
    décision d'avant, « le réseau reste ouvert : des tests en ont besoin »,
    est renversée par l'utilisateur) : il ne reste que `lo`, la socket du
    relais est remontée, et un transféreur écoute `127.0.0.1:3128` dans le
    bac. Les besoins des tests passent par la liste du pont `direct`
    (GitHub, npm, PyPI) ; le reste est refusé et consigné.

    `lectures` (N1) : des dossiers rendus visibles en lecture seule **après**
    le masquage de la maison — le dossier des worktrees y vit souvent, et une
    zone de lecture promise doit se voir dans le bac.

    `murs` : les accès par dossier, posés en dernier, par-dessus tout ce qui ouvre le coffre."""
    argv = [bwrap, "--die-with-parent", "--unshare-pid", "--new-session",
            "--ro-bind", "/", "/", "--dev", "/dev", "--proc", "/proc",
            "--tmpfs", "/tmp",
            # Tout /run, pas seulement /run/user (relecture de #276, mesuré) :
            # le reste porte des sockets joignables qui contournent la
            # coupure du réseau — tailscaled (le tailnet), systemd-resolved
            # (le DNS), le D-Bus système. Seule la socket du relais revient.
            "--tmpfs", "/run", *commandes_longues.masque()]
    if maison and os.path.isdir(maison):
        argv += ["--tmpfs", maison]
    # Le dossier de session (bus, trousseau, gpg) avant les lectures : une
    # lecture promise dessous reste visible (relecture de la PR #287).
    session = module_relais.masque_de_session(socket_relais) if socket_relais else ""
    if session:
        argv += ["--tmpfs", session]
    for chemin in lectures:
        if chemin and os.path.isdir(chemin):
            argv += ["--ro-bind", chemin, chemin]
    if socket_relais:
        # Après le tmpfs de /run : la socket y vit, le masque la cacherait.
        # Le dossier des sockets masqué d'abord : hors de /run (XDG ailleurs),
        # la principale et les autres ponts seraient visibles (PR #284, C3).
        # `durable` : le dossier de la prise (`relais.poser_prise`), pas la socket.
        monte = os.path.dirname(socket_relais) if durable else socket_relais
        masque = module_relais.masque_des_sockets(monte)
        argv += ["--unshare-net"] + (["--tmpfs", masque] if masque else []) + [
            "--ro-bind", monte, monte]
    argv += ["--bind", dossier, dossier]
    if murs is not None:
        argv += murs.resserrer([dossier]) + murs.cacher([murs.coffre])
    return argv + ["--chdir", dossier]


#: Le pont que le relais lit pour une commande du harnais : sa liste blanche.
PONT_RELAIS = "direct"
#: Le port du transféreur, dans le netns du bac seulement (invisible ailleurs).
PORT_TRANSFEREUR = 3128
#: Ce que les outils lisent pour joindre le relais — git, npm, pip, curl.
ENV_PROXY = {cle: f"http://127.0.0.1:{PORT_TRANSFEREUR}"
             for cle in ("HTTP_PROXY", "HTTPS_PROXY", "http_proxy", "https_proxy")}
ENV_PROXY.update({"NO_PROXY": "localhost,127.0.0.1", "no_proxy": "localhost,127.0.0.1"})
#: Le transféreur part avant la commande (fork) : sans attente, un `curl`
#: immédiat pourrait trouver le port encore fermé. Une connexion sans tête
#: est la sonde de vie du relais — elle n'est pas consignée.
_ATTENDRE_TRANSFEREUR = (f"for _i in $(seq 100); do (exec 3<>/dev/tcp/127.0.0.1/{PORT_TRANSFEREUR})"
                         " 2>/dev/null && break; sleep 0.02; done; ")


def argv_du_transfereur(socket_relais: str, etiquette: str) -> list[str]:
    """Le transféreur TCP→unix du relais, passé par `-c` : rien ne s'écrit
    dans le dossier de travail (un worktree n'a pas à porter un fichier de
    l'interface). Il écoute, puis se remplace par la commande qui suit."""
    python = "/usr/bin/python3" if os.path.exists("/usr/bin/python3") else "python3"
    return [python, "-c", module_relais.SOURCE_TRANSFEREUR.format(python=python),
            socket_relais, etiquette, PONT_RELAIS, str(PORT_TRANSFEREUR)]


def demande_de_commande(commande: str, explication, dossier: str) -> dict:
    """La demande d'accord d'une commande, telle que la session la juge."""
    return {
        "toolCall": {
            "kind": "execute",
            "title": f"Lancer dans {dossier}",
            "rawInput": {"command": commande, **({"description": explication} if explication else {})},
        },
        "options": _OPTIONS,
    }


@dataclass
class CommandePreparee:
    """Une commande derrière ses murs, prête à partir. `liberer` rend sa place au
    relais : à appeler une fois la commande finie, quoi qu'il arrive."""
    murs: list
    env: dict
    commande: str
    liberer: Callable[[], None]
    #: Le pont de son bac, à rouvrir si l'interface redémarre pendant qu'elle tourne.
    pont: str = ""


def rouvrir_la_prise(socket_principale: str, pont: str, identite: str, identifiant: str) -> Callable[[], None]:
    """Après un redémarrage : rend son réseau à une commande restée dans son bac, sur le même
    pont et la même identité. Rend de quoi libérer, comme `preparer`."""
    if pont == module_ssh_admin.PONT:
        module_ssh_admin.agent()  # c'est lui qui déclare la liste de ce pont
    socket_pont = module_relais.socket_du_pont(socket_principale, pont, identite=identite)
    if socket_pont:
        module_relais.poser_prise(socket_pont, identifiant)

    def liberer() -> None:
        module_relais.retirer_prise(module_relais.chemin_du_pont(socket_principale, pont, identite), identifiant)
        if socket_pont:
            module_relais.liberer_pont(socket_principale, pont, identite)
    return liberer


def preparer(contexte: ContexteTerminal, commande: str, durable: str = "") -> "CommandePreparee | str":
    """Les murs, l'environnement et le texte d'une commande accordée ; ou ce qu'on dit
    au modèle quand elle ne peut pas partir. Fail-closed partout. `durable` : l'identifiant
    d'une commande longue, dont le bac doit retrouver le réseau après un redémarrage."""
    try:  # relus après la question
        murs = contexte.murs() if contexte.murs else None
    except acces.AccesIllisibles as exc:
        return _refus_du_mur(str(exc), "la commande")
    if murs is not None and (raison := murs.refus(contexte.dossier)):
        return _refus_du_mur(raison, "la commande")
    env = {k: v for k, v in os.environ.items() if k in _ENV_PERMIS}
    env["TERM"] = "dumb"
    # Relecture de #256 : une commande git de la liste blanche passe sans
    # carte — la configuration de git qui **exécute** (hooks, diff ou pager
    # externes, fsmonitor) est donc neutralisée pour toute commande du
    # harnais, quoi qu'un fichier du dépôt en dise.
    env.update(ENV_GIT_SANS_EXECUTION)
    bwrap = shutil.which("bwrap")
    if not bwrap:
        # Fail-closed : sans bac, pas de commande (contrat §4).
        return "Erreur : le bac à sable (bubblewrap) manque sur cette machine : aucune commande ne se lance."
    # Fail-closed : sans relais vivant, le réseau du bac ne mène nulle part —
    # et sans bac réseau, la commande sortirait sans liste ni journal.
    if not (contexte.socket_relais and module_relais.vivant(contexte.socket_relais)):
        return ("Erreur : le relais réseau de l'interface est absent : le bac des commandes "
                "ferme le réseau, et sans relais aucune commande ne se lance.")
    # Pont authentifié (2026-11-24) : seule la socket du pont `direct` entre
    # dans le bac — la principale n'y est jamais.
    admin = module_ssh_admin.agent() if contexte.acces_distant else None
    pont_tenu = module_ssh_admin.PONT if admin else PONT_RELAIS
    socket_pont = module_relais.socket_du_pont(
        contexte.socket_relais, pont_tenu, identite=contexte.identite_relais)
    if not socket_pont:
        return ("Erreur : le relais n'a pas ouvert la socket du pont des commandes "
                "(plafond des sockets du relais atteint, ou identité refusée) : "
                "aucune commande ne se lance.")

    def liberer() -> None:
        if durable:
            module_relais.retirer_prise(socket_pont, durable)
        module_relais.liberer_pont(contexte.socket_relais, pont_tenu, contexte.identite_relais)

    try:  # un accès distant qui casse rend sa place aussi (relecture de #292)
        prise = module_relais.poser_prise(socket_pont, durable) if durable else socket_pont
        env.update(ENV_PROXY)
        murs_admin = admin.montages(env.get("HOME", "")) if admin else []
        if admin:
            admin.recharger_si_vide()
            env["SSH_AUTH_SOCK"] = admin.socket
        return CommandePreparee(
            argv_du_bac(bwrap, contexte.dossier, env.get("HOME", ""), contexte.zones,
                        socket_relais=prise, murs=murs, durable=bool(durable)) + murs_admin
            + argv_du_transfereur(prise, "harnais"),
            env,
            # Un `grep -r` de la liste blanche saute cachés et clés (2026-11-20).
            _ATTENDRE_TRANSFEREUR + niveaux.exclusions_du_grep(commande, contexte.zones),
            liberer, pont_tenu)
    except BaseException:
        liberer()
        raise


def lancer(arguments: str, demander: Callable[[dict], bool | None],
           contexte: "ContexteTerminal | None") -> str:
    """Le résultat d'un appel `terminal`."""
    try:
        valeurs = json.loads(arguments or "{}")
    except ValueError:
        return "Erreur : les arguments ne sont pas du JSON valide."
    commande = valeurs.get("commande") if isinstance(valeurs, dict) else None
    if not isinstance(commande, str) or not commande.strip():
        return "Erreur : l'argument « commande » manque."
    if contexte is None:
        return "Erreur : le terminal n'est pas disponible dans cette conversation."
    if _SUDO.search(commande):
        return "Refusé : jamais de sudo — une commande qui demande des droits se donne à la personne."
    if raison := _ferme(contexte.murs, contexte.dossier):
        return _refus_du_mur(raison, "la commande")
    # Marque du harnais : la commande part du dossier du projet, et le pont
    # `admin` peut s'y appliquer (`_demander_permission`).
    demande = {**demande_de_commande(commande, valeurs.get("explication"), contexte.dossier), "harnais": True}
    verdict = demander(demande)
    if verdict is not True:
        return _refus(demande, verdict, "la commande")
    prepare = preparer(contexte, commande)
    if isinstance(prepare, str):
        return prepare
    # La place de détenteur se rend sur **tous** les chemins, exceptions
    # comprises (suivi qui lève) — relecture de #292.
    try:
        try:
            processus = subprocess.Popen(
                [*prepare.murs, "/bin/bash", "-c", prepare.commande],
                cwd=contexte.dossier, env=prepare.env,
                stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                start_new_session=True)
        except OSError as exc:
            return f"Erreur : la commande ne se lance pas ({exc.strerror or exc})."
        morceaux: list[str] = []
        taille = [0]
        verrou = threading.Lock()

        def pomper():
            for octets in iter(lambda: processus.stdout.read1(4096), b""):
                with verrou:
                    morceaux.append(octets.decode("utf-8", errors="replace"))
                    taille[0] += len(morceaux[-1])
                    # Le tampon reste borné : seule la fin compte.
                    while sum(len(m) for m in morceaux) > 4 * LIMITE_SORTIE and len(morceaux) > 1:
                        morceaux.pop(0)

        lecteur = threading.Thread(target=pomper, daemon=True)
        lecteur.start()

        def sortie() -> str:
            with verrou:
                return "".join(morceaux)

        debut = derniere_sortie = time.monotonic()
        cause = ""
        dernier = ""
        vu = 0
        while processus.poll() is None:
            with verrou:
                if taille[0] != vu:
                    vu, derniere_sortie = taille[0], time.monotonic()
            if contexte.arret.is_set():
                cause = "arrêtée par la personne"
            elif time.monotonic() - derniere_sortie > contexte.silence:
                cause = f"arrêtée : aucune sortie depuis {int(contexte.silence)} s (silence)"
            elif time.monotonic() - debut > contexte.delai:
                cause = f"arrêtée : garde-fou de {int(contexte.delai)} s dépassé"
            if cause:
                _tuer(processus)
                break
            actuelle = sortie()[-LIMITE_SUIVI:]
            if actuelle != dernier:
                dernier = actuelle
                contexte.suivi({"commande": commande, "sortie": actuelle, "en_cours": True})
            time.sleep(0.2)
        lecteur.join(timeout=2)
        code = processus.wait()
        # La pompe peut rester accrochée si un descendant garde la sortie ouverte :
        # le descripteur se ferme ici, pas au ramasse-miettes (revue #212).
        try:
            processus.stdout.close()
        except OSError:
            pass
        texte = sortie()
        complet = taille[0]
        contexte.suivi({"commande": commande, "sortie": texte[-LIMITE_SUIVI:], "en_cours": False,
                        "code": code, "cause": cause})
        entete = f"Commande {cause}." if cause else f"Code de sortie {code}."
        if complet > LIMITE_SORTIE:
            texte = f"[… tronqué : seuls les {LIMITE_SORTIE} derniers caractères sur {complet}]\n" + texte[-LIMITE_SORTIE:]
        return f"{entete}\n{texte}"
    finally:
        prepare.liberer()


NOMS_NATIFS = frozenset(o["function"]["name"] for o in OUTILS)


@dataclass
class OutilsMcp:
    """Les serveurs MCP d'un tour (chantier « MCP pour modèles directs », T4).

    `decider(demande, categorie)` est le **seul** point de décision : la
    session le fournit, et la catégorie vient de la fiche (`mcp.classe_outil`),
    jamais du modèle ni d'un agent. `carte` est ce que le modèle reçoit — et ce
    que l'écran dit avoir envoyé."""

    serveurs: dict
    clients: dict
    decider: Callable[[dict, str], bool | None]
    carte: list = field(default_factory=list)

    echecs: list = field(default_factory=list)
    #: Pourquoi les murs des serveurs, posés à leur ouverture, ne valent plus ; vide sinon.
    perime: Callable[[], str] = lambda: ""

    @classmethod
    def ouvrir_avec(cls, ouverts: dict, decider, perime: Callable[[], str] = lambda: "") -> "OutilsMcp":
        """`ouverts` : nom → (ServeurMcp, client ouvert). Un serveur qui ne
        liste pas ses outils est fermé, écarté, et sa raison va dans `echecs`."""
        boite = cls({}, {}, decider, perime=perime)
        publies = {}
        for nom, (serveur, client) in ouverts.items():
            try:
                publies[nom] = client.outils()
            except client_mcp.McpInjoignable as exc:
                client.fermer()
                boite.echecs.append(str(exc))
                continue
            boite.serveurs[nom], boite.clients[nom] = serveur, client
        boite.carte = client_mcp.carte(publies)
        return boite

    def fermer(self) -> None:
        for client in self.clients.values():
            client.fermer()

    def executer(self, nom: str, arguments: str) -> str:
        cible = client_mcp.dechiffrer(nom)
        noms = {o["function"]["name"] for o in self.carte}
        if cible is None or nom not in noms:
            return f"Erreur : outil inconnu « {nom} »."
        serveur, outil = cible
        try:
            valeurs = json.loads(arguments or "{}")
        except ValueError:
            return "Erreur : les arguments ne sont pas du JSON valide."
        if not isinstance(valeurs, dict):
            return "Erreur : les arguments doivent être un objet JSON."
        categorie = module_mcp.classe_outil(self.serveurs[serveur], outil)
        demande = {
            "toolCall": {"kind": "other", "title": f"MCP {serveur} · {outil}",
                         "rawInput": valeurs},
            "options": _OPTIONS,
            "harnais": True,
            "mcp": {"serveur": serveur, "outil": outil},
        }
        verdict = self.decider(demande, categorie)
        if verdict is not True:
            return _refus(demande, verdict, f"l'outil « {serveur} · {outil} »")
        if raison := self.perime():  # relus après la question
            return _refus_du_mur(raison, f"l'outil « {serveur} · {outil} »")
        try:
            resultat = self.clients[serveur].appeler(outil, valeurs)
        except client_mcp.McpInjoignable as exc:
            # La demande était partie : un mail sans réponse a pu être envoyé.
            incertain = "" if categorie == "mcp_lecture" else (
                " L'action a peut-être été faite : ne la refais pas, dis-le à la personne.")
            return f"Erreur : {exc}{incertain}"
        # Le résultat est le texte que le modèle intègre à son contexte : au-delà
        # de la borne, il dévore la fenêtre de la conversation. Coupe au point
        # unique qui l'alimente (l'écran ne fait qu'afficher la trace, pas le
        # corps) — sous la borne, inchangé.
        return bornes.tronquer(
            resultat, bornes.limite_mcp(),
            "relancer l'outil avec un filtre ou relire la source")


def executer(appel: dict, demander, chemin_coffre: str, agent: str = "",
             terminal: "ContexteTerminal | None" = None,
             mcp: "OutilsMcp | None" = None) -> str:
    if appel.get("nom") == "terminal":
        return lancer(appel.get("arguments", ""), demander, terminal)
    if appel.get("nom") == "lire":
        return lire(appel.get("arguments", ""), demander, chemin_coffre,
                    murs=terminal.murs if terminal is not None else None)
    if appel.get("nom") == "ecrire":
        return ecrire(appel.get("arguments", ""), demander, chemin_coffre, agent,
                      zones=terminal.zones_ecriture if terminal is not None else None,
                      murs=terminal.murs if terminal is not None else None)
    if mcp is not None:
        return mcp.executer(appel.get("nom", ""), appel.get("arguments", ""))
    return f"Erreur : outil inconnu « {appel.get('nom')} »."


def _cible(appel: dict) -> str:
    """Ce sur quoi porte un appel, pour sa trace : le chemin ou la commande."""
    try:
        valeurs = json.loads(appel.get("arguments") or "{}")
    except ValueError:
        return "(arguments illisibles)"
    if not isinstance(valeurs, dict):
        return ""
    cible = valeurs.get("chemin") or valeurs.get("commande") or ""
    return str(cible)[:200]


def _issue(resultat: str) -> str:
    if resultat.startswith("Refusé"):
        return "refusé"
    if resultat.startswith("Erreur"):
        return "erreur"
    return "fait"


def boucle(fournisseur, prompt_systeme: str, instruction: str, historique: list[dict],
           demander: Callable[[dict], bool | None], chemin_coffre: str,
           plafond: int = PLAFOND_DEFAUT, masquer: bool = True, agent: str = "",
           terminal: "ContexteTerminal | None" = None,
           mcp: "OutilsMcp | None" = None, natifs: bool = True) -> Iterator[Morceau]:
    """Les morceaux d'un tour avec outils : le texte du modèle sort, ses appels
    s'exécutent ici et ne sortent pas tels quels. `masquer` (H2) : pour un
    modèle distant, ce qu'un outil rend part masqué, et l'écran dit combien —
    dans le doute, on masque."""
    suite: list[dict] = []
    # `natifs` (retour du 2026-11-17) : une version qui ne coche que des MCP
    # ne reçoit ni lire, ni écrire, ni le terminal.
    outils = (OUTILS if natifs else []) + (mcp.carte if mcp is not None else [])
    faits = 0
    traces: list[dict] = []
    derniere_signature = ""
    repetitions = 0
    while True:
        appels: list[dict] = []
        texte = []
        for morceau in fournisseur.repondre(prompt_systeme, instruction, historique,
                                            outils=outils, suite=suite):
            if morceau.type == "appel":
                appels = (morceau.donnees or {}).get("appels") or []
                continue
            if morceau.type == "reponse":
                texte.append(morceau.texte)
            yield morceau
        if not appels:
            return
        suite.append({
            "role": "assistant",
            "content": "".join(texte),
            "tool_calls": [
                {"id": a.get("id", ""), "type": "function",
                 "function": {"name": a.get("nom", ""), "arguments": a.get("arguments", "")}}
                for a in appels
            ],
        })
        for appel in appels:
            faits += 1
            if faits > plafond:
                yield Morceau(type="avis", texte=(
                    f"Plafond de {plafond} appels d'outils atteint : tour arrêté. "
                    "« Continuer » en relance un nouveau."))
                yield Morceau(type="outil", texte="", donnees={"harnais": True, "plafond": True})
                # La liste reste dans la réponse : c'est le contexte que le tour
                # suivant (« continuer ») retrouve dans l'historique.
                liste = "; ".join(f"{t['nom']} {t['cible']} ({t['issue']})" for t in traces)
                if masquer:
                    # Ce texte entre dans l'historique du tour suivant : il part
                    # vers le modèle comme un résultat d'outil (revue H5).
                    liste, _ = masquage.masquer(liste)
                yield Morceau(type="reponse", texte=(
                    f"\n\n[Plafond de {plafond} appels atteint. Appels faits ({len(traces)}) : {liste}]"))
                return
            signature = f"{appel.get('nom') or ''}\0{appel.get('arguments') or ''}"
            if signature == derniere_signature:
                repetitions += 1
            else:
                derniere_signature = signature
                repetitions = 1
            if repetitions >= REPETITION_BOUCLE:
                yield Morceau(type="avis", texte=(
                    f"Boucle détectée : « {appel.get('nom', '')} » répété {repetitions} fois de suite "
                    "— tour arrêté. « Continuer » en relance un nouveau."))
                yield Morceau(type="outil", texte="", donnees={"harnais": True, "boucle": True})
                liste = "; ".join(f"{t['nom']} {t['cible']} ({t['issue']})" for t in traces)
                if masquer:
                    liste, _ = masquage.masquer(liste)
                yield Morceau(type="reponse", texte=(
                    f"\n\n[Boucle détectée : « {appel.get('nom', '')} » répété {repetitions} fois de suite. "
                    f"Appels faits ({len(traces)}) : {liste}]"))
                return
            if not natifs and appel.get("nom") in NOMS_NATIFS:
                resultat = f"Erreur : outil inconnu « {appel.get('nom')} »."
            else:
                resultat = executer(appel, demander, chemin_coffre, agent, terminal, mcp)
            trace = {"harnais": True, "nom": appel.get("nom", ""), "cible": _cible(appel),
                     "issue": _issue(resultat)}
            traces.append(trace)
            yield Morceau(type="outil", texte="", donnees=dict(trace))
            if masquer:
                resultat, compte = masquage.masquer(resultat)
                if compte:
                    yield Morceau(type="avis", texte=(
                        f"{compte} valeur{'s' if compte > 1 else ''} à forme de secret "
                        f"masquée{'s' if compte > 1 else ''} avant l'envoi au modèle distant."))
            suite.append({"role": "tool", "tool_call_id": appel.get("id", ""), "content": resultat})


class ArretMultiple:
    """Plusieurs arrêts vus comme un seul (H4) : le bouton de la commande, ou
    l'arrêt du tour."""

    def __init__(self, *evenements):
        self.evenements = evenements

    def is_set(self) -> bool:
        return any(e.is_set() for e in self.evenements)


#: L'issue d'un appel, dans le vocabulaire du suivi d'un sous-agent ACP.
_STATUT_DU_SUIVI = {"fait": "completed", "erreur": "failed", "refusé": "completed"}


class SousAgentDirect:
    """Un modèle direct lancé en sous-agent (2026-11-25) : la forme qu'attend
    `Pupitre._executer` — `repondre(prompt, instruction)` et `fermer()` —
    autour de `boucle`.

    Rien ne s'exécute sans le juge de la voie sous-agent : chaque lecture,
    écriture ou commande demandée par le modèle passe par `juge`, qui porte le
    niveau de la version et les cartes du pupitre. Les
    commandes tournent dans le bac du harnais (réseau coupé, pont `direct`),
    le dossier de travail pour seul dossier inscriptible. Aucun MCP.

    Lire et écrire, eux, s'exécutent dans le serveur, **hors bac** : le juge
    est leur seule borne (relecture #286). Il les tient où les murs du bac
    les tiendraient — aucune écriture de fichier, lecture au coffre et aux
    worktrees, quel que soit le niveau.
    """

    def __init__(self, fournisseur, juge: Callable[[dict], bool], chemin_coffre: str,
                 terminal: ContexteTerminal, agent: str = "", masquer: bool = True,
                 plafond: int = PLAFOND_DEFAUT):
        self.fournisseur = fournisseur
        self.juge = juge
        self.chemin_coffre = chemin_coffre
        self.arret = threading.Event()
        # L'arrêt du sous-agent coupe aussi la commande en cours.
        terminal.arret = ArretMultiple(self.arret, terminal.arret)
        self.terminal = terminal
        self.agent = agent
        self.masquer = masquer
        self.plafond = plafond

    def _demander(self, demande: dict) -> bool:
        if self.arret.is_set():
            return False
        return self.juge(demande) is True

    def repondre(self, prompt_systeme: str, instruction: str, *_, **__) -> Iterator[Morceau]:
        nouveau_tour = getattr(self.fournisseur, "nouveau_tour", None)
        if callable(nouveau_tour):
            nouveau_tour()
        for morceau in boucle(self.fournisseur, prompt_systeme, instruction, [],
                              self._demander, self.chemin_coffre, plafond=self.plafond,
                              masquer=self.masquer, agent=self.agent, terminal=self.terminal):
            if self.arret.is_set():
                return
            donnees = morceau.donnees or {}
            if morceau.type == "outil" and donnees.get("harnais"):
                # La trace du harnais, dite comme un appel d'outil ACP : la
                # carte la suit sans rien savoir du harnais.
                if donnees.get("plafond"):
                    suivi = {"title": f"plafond de {self.plafond} appels atteint", "status": "failed"}
                elif donnees.get("boucle"):
                    suivi = {"title": "boucle détectée (même appel répété)", "status": "failed"}
                else:
                    issue = donnees.get("issue", "")
                    suivi = {"title": donnees.get("nom", "") + (" (refusé)" if issue == "refusé" else ""),
                             "chemin": donnees.get("cible", ""),
                             "status": _STATUT_DU_SUIVI.get(issue, "completed")}
                morceau = Morceau(type="outil", texte="", donnees=suivi)
            yield morceau

    def fermer(self) -> None:
        self.arret.set()
        annuler = getattr(self.fournisseur, "annuler", None)
        if callable(annuler):
            annuler()


def dossier_de_travail(chemin_coffre: str, chantier: str) -> str:
    """Où tourne une commande du harnais (H4) : le `code/` du projet du
    chantier s'il existe, sinon le dossier du projet, sinon la racine du
    coffre. Le carnet est rangé sous `<projet>/carnets/` ou à la racine du
    projet."""
    racine = os.path.realpath(chemin_coffre)
    if chantier:
        projet = os.path.dirname(os.path.join(racine, chantier))
        if os.path.basename(projet) == "carnets":
            projet = os.path.dirname(projet)
        projet = os.path.realpath(projet)
        if os.path.commonpath([racine, projet]) == racine and os.path.isdir(projet):
            code = os.path.join(projet, "code")
            return code if os.path.isdir(code) else projet
    return racine
