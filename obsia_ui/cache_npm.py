"""Le cache npm permanent du pont claude (2026-11-16, décision du jour).

Mesuré pendant la campagne de relevé : un sous-agent claude rapatrie
~127 Mo depuis `registry.npmjs.org` à **chaque** départ — son pont est un
paquet npx pris à la demande, et le cache où il se range vivait dans le
`$HOME` jetable du bac, donc éphémère. Décision de l'utilisateur :
un cache dédié, **hors coffre** (sous le dossier de données de l'interface),
rempli **hors bac** par l'interface — le préchauffage du paquet épinglé —
puis monté en lecture seule dans le bac (`bac.commande`, `cache_npm=`).

Le paquet est épinglé comme le pont lui-même : `VERSION_PONT_CLAUDE` de
`agents_cli`. Un paquet
libre laisserait le préchauffage et le départ diverger ; et une entrée du
cache à une autre version n'est pas chaude (2026-12-23) : monter la version
repréchauffe, le binaire d'avant ne sert plus.

Aucun jeton ne passe : le préchauffage donne à npx `PATH`, un **HOME
jetable** et le cache, rien d'autre — pas de clé d'API, pas de
`OBSIA_UI_*`. Le `~/.npmrc` de l'utilisateur (jeton de registre possible)
n'est donc **pas lu** (le HOME du préchauffage n'est pas le sien, revue
#219), pas copié dans le cache, pas monté dans le bac. Le bac monte ce
cache **en lecture seule**, la maison du pont reste un tmpfs — aucun
ticket de registre n'y entre.

Le pont reçoit aussi `npm_config_prefer_offline=true` (`relais.environnement`)
: la mesure dit si npx s'y tient. Critère de la décision : un sous-agent
claude dans le bac ne rejoint plus `registry.npmjs.org` (le journal du relais
le prouve) et démarre.
"""

from __future__ import annotations

import os
import shutil
import subprocess

from . import agents_cli  # le paquet épinglé du pont, une seule source

MODULE_INCONNU = "npx"

#: Le paquet épinglé : le même que le repli de `agents_cli`, jamais un autre.
VERSION = agents_cli.VERSION_PONT_CLAUDE
PAQUET = f"@agentclientprotocol/claude-agent-acp@{VERSION}"

#: Le préchauffage a le temps de télécharger le paquet une fois (~127 Mo,
#: mesuré 2026-11-15) : c'est un plafond, pas une attente ordinaire.
DELAI_PRECHAUFFAGE = 900.0

#: Le paquet déployé dans le `_npx` de npx — le seul détail du layout que
#: le préchauffage et le départ relisent tous deux.
PAQUET_INSTALLABLE = os.path.join("@agentclientprotocol", "claude-agent-acp")


def chemin(dossier_donnees: str) -> str:
    """Où vit le cache : sous le dossier de données de l'interface, hors
    coffre — le journal du relais y vit déjà, rien de ce qui est servi au bac
    ne se range dans le coffre. Le path est réel : les murs du bac comparent
    des chemins résolus, on ne les piège pas avec un lien."""
    base = os.path.realpath(os.path.abspath(dossier_donnees or "data"))
    return os.path.join(base, "npm-claude")


def _entrees(dossier_donnees: str) -> list[str]:
    """Les `node_modules` du `_npx` qui portent le paquet **à la version
    épinglée**, triés. Le nom seul ne suffit pas (2026-12-23) : monter
    `VERSION_PONT_CLAUDE` laissait le paquet d'avant marquer le cache chaud,
    et son binaire servir les sous-agents. Le layout de npm lui-même est à
    lui — on ne lit que le `package.json` du paquet, à son nom."""
    import json
    from glob import glob
    motif = os.path.join(chemin(dossier_donnees), "_npx", "*", "node_modules")
    retenues = []
    for racine in sorted(glob(motif)):
        try:
            with open(os.path.join(racine, PAQUET_INSTALLABLE, "package.json"),
                      encoding="utf-8") as f:
                if json.load(f).get("version") == VERSION:
                    retenues.append(racine)
        except (OSError, ValueError, AttributeError):
            continue
    return retenues


#: Ce qui marque le cache « chaud » : le paquet du pont, à la version
#: épinglée, vit **déjà** dans le `_npx` de npx — détail que n'importe quel
#: départ relira tel quel.
def chaud(dossier_donnees: str) -> bool:
    return bool(_entrees(dossier_donnees))


def prechauffer(dossier_donnees: str, delai: float = DELAI_PRECHAUFFAGE) -> tuple[bool, str]:
    """Remplit le cache hors bac, une fois — en lançant **exactement l'argv
    du départ** : `npx -y <paquet>`, sans autre argument. Mesuré (2026-11-16) :
    l'entrée `_npx` de npx est indexée par l'argv ; préchauffer avec `--
    version` peuplait une autre clé, et le départ cherchait le paquet au
    registre. Le pont lancé l'entrée standard fermée rend la main sitôt le
    dialogue épuisé — c'est un démarrage, pas une conversation. Le `--offline`
    du bac n'a alors plus rien à chercher.

    Aucun jeton : l'environnement donné à npx se réduit à `PATH`, `HOME` et
    le cache — ni clé d'API, ni `OBSIA_UI_*`, pas de `~/.npmrc` copié ou
    monté. Le cache n'est donc, par construction, qu'un paquet.
    """
    if chaud(dossier_donnees):
        return True, ""
    if shutil.which("npx") is None:
        return False, ("npx est absent : le pont claude ne peut pas être "
                       "préchargé, et un sous-agent claude dans le bac le "
                       "rapatrierait à chaque départ. Installez npx (Node).")
    base = chemin(dossier_donnees)
    os.makedirs(base, exist_ok=True)
    # HOME jetable (revue #219) : le préchauffage ne lit pas le ~ de
    # l'utilisateur — un `~/.npmrc` y serait lu par npx (jeton de registre
    # possible). Le paquet est public : il se télécharge sans lui.
    import tempfile
    try:
        home_jetable = tempfile.mkdtemp(prefix="obsia-prechauffage-npm-")
    except OSError:
        home_jetable = base  # repli de dernier rang : le cache lui-même
    env = {"PATH": os.environ.get("PATH") or "/usr/bin:/bin",
           "HOME": home_jetable,
           "npm_config_cache": base}
    try:
        subprocess.run(["npx", "-y", PAQUET], env=env, stdin=subprocess.DEVNULL,
                       capture_output=True, timeout=delai)
    except subprocess.TimeoutExpired:
        pass  # le silence du pont n'est pas un échec du préchauffage : dessous
    finally:
        if home_jetable != base and os.path.isdir(home_jetable):
            shutil.rmtree(home_jetable, ignore_errors=True)
    if not chaud(dossier_donnees):
        return False, (f"le préchauffage du pont claude ({PAQUET}) a échoué : "
                       "le paquet n'est pas dans le cache — retentez, le "
                       "téléchargement peut avoir été coupé.")
    return True, ""


def binaire(dossier_donnees: str) -> str:
    """Le binaire du pont, extrait du cache par le préchauffage — le départ
    l'exécute **directement** (mésuré 2026-11-16 : npx revalide toujours son
    packument au registre, et `--offline` ne tient que sur un cache frais ;
    lancer le binaire extrait ne joint plus le registre du tout). Vide si
    le cache ne l'a pas : l'appelant refuse le départ, il ne devine pas."""
    # le binaire du pont, à son nom (le « bin » du paquet) — pas les binaires
    # des dépendances, que npm pose dans le même .bin (mesuré : la première
    # entrée alphabétique y est un SDK, pas le pont) ; et seulement dans une
    # entrée à la version épinglée (2026-12-23)
    for racine in _entrees(dossier_donnees):
        candidat = os.path.join(racine, ".bin", "claude-agent-acp")
        if os.access(candidat, os.X_OK):
            return candidat
    return ""
