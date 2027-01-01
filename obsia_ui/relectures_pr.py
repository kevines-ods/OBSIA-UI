"""P5 (US-129) — la relecture d'une PR par le contradicteur part sans carte.

L'agent **demande** (`relecture_pr` de l'outil `proposer_sous_agent`), l'interface
**vérifie** : la PR est sur un dépôt du coffre, ouverte, et sa version — le commit
de tête, lu chez GitHub — n'a pas encore été relue ; deux départs au plus par PR.
Elle ne part seule qu'avec la version réglée pour le contradicteur dans le menu du
projet (décision du 2026-12-28) : rien de réglé, une carte.
Une conversation en Prudent garde toujours sa carte.
Tout le reste, et tout doute, pose la carte ordinaire, qui dit pourquoi.

Le compte vit dans `relectures-pr.json`, au dossier de données : `{PR: [versions]}`.
Il compte les **départs**, pas les relectures réussies : une relecture en échec ou
arrêtée ne repart pas seule, elle demande un clic. Un départ validé à la main
compte aussi.
"""

from __future__ import annotations

import glob
import http.client
import json
import os
import re
import subprocess
import tempfile
import threading
import urllib.request
from dataclasses import asdict, dataclass

from . import niveaux, ntfy, vault
from .chantiers import DOSSIER_PROJETS

FICHIER = "relectures-pr.json"
AGENT = "contradicteur"
MAXIMUM = 2
#: L'agent attend la réponse de l'outil : GitHub répond en moins d'une seconde.
DELAI_GITHUB = 15.0
API_GITHUB = "https://api.github.com"
REPONSE_MAX = 2_000_000

_NOM = r"[A-Za-z0-9_][A-Za-z0-9_.-]*"
_REFERENCE = re.compile(rf"(?:https://github\.com/)?({_NOM}/{_NOM})(?:#|/pull/)([1-9][0-9]{{0,8}})")
_DEPOT_DISTANT = re.compile(rf"(?:https://(?:[^/@]*@)?|ssh://git@|git@)github\.com[/:]({_NOM}/{_NOM}?)(?:\.git)?/?")
_VERSION = re.compile(r"[0-9a-f]{40,64}")

_VERROU = threading.Lock()


class Doute(Exception):
    """Ce qui empêche de partir sans carte, dit à la personne."""


@dataclass(frozen=True)
class Jugement:
    """Ce que la carte publie. `pr` vide : aucune PR reconnue, rien à compter."""
    sans_carte: bool
    raison: str
    pr: str = ""
    version: str = ""

    def publique(self) -> dict:
        return asdict(self)


def lire_reference(reference: object) -> tuple[str, int]:
    """(dépôt en minuscules, numéro) : GitHub ne distingue pas la casse, le compte non plus."""
    trouve = _REFERENCE.fullmatch(reference.strip()) if isinstance(reference, str) else None
    if trouve is None:
        raise Doute("la PR annoncée ne se lit pas (attendu : « propriétaire/dépôt#numéro »)")
    return trouve.group(1).lower(), int(trouve.group(2))


def depots_du_coffre(coffre: str) -> set[str]:
    """Les dépôts GitHub clonés dans le coffre : `OBSIA/` et le `code/` des projets."""
    depots = set()
    for dossier in [os.path.join(coffre, "OBSIA"),
                    *glob.glob(os.path.join(glob.escape(os.path.join(coffre, DOSSIER_PROJETS)), "*", "code"))]:
        # Le fichier, jamais le dépôt : git refuse d'entrer dans celui d'un autre compte.
        # Un tube ferait attendre.
        reglages = os.path.join(dossier, ".git", "config")
        if not os.path.isfile(reglages):
            continue
        lu = subprocess.run(["git", "-C", "/", "config", "--file", reglages, "--get", "remote.origin.url"],
                            capture_output=True, text=True, timeout=5)
        if trouve := _DEPOT_DISTANT.fullmatch(lu.stdout.strip()):
            depots.add(trouve.group(1).lower())
    return depots


def etat_de_la_pr(depot: str, numero: int, jeton: str = "") -> tuple[bool, str]:
    """(ouverte, commit de tête), lus chez GitHub.

    Jamais par la session `gh` de la machine, dont le jeton peut écrire (cadrage,
    « GitHub se lit par un jeton en lecture seule ») : `jeton` est celui de
    l'environnement, et sans lui seul un dépôt public se lit."""
    entetes = {"Accept": "application/vnd.github+json", "User-Agent": "obsia-ui"}
    if jeton:
        entetes["Authorization"] = f"Bearer {jeton}"
    requete = urllib.request.Request(f"{API_GITHUB}/repos/{depot}/pulls/{numero}", headers=entetes)
    try:
        # Sans redirection : `urllib` y recopierait `Authorization`.
        with ntfy._ouvreur().open(requete, timeout=DELAI_GITHUB) as reponse:
            etat = json.loads(reponse.read(REPONSE_MAX))
        version = etat["head"]["sha"]
        if _VERSION.fullmatch(version):
            return etat["state"] == "open", version
    except (OSError, http.client.HTTPException, ValueError, KeyError, TypeError):
        pass
    raise Doute("l'état de la PR n'a pas pu se lire chez GitHub")


def _lire(chemin: str) -> dict[str, list[str]]:
    try:
        with open(chemin, encoding="utf-8") as f:
            relectures = json.load(f)["relectures"]
        if all(isinstance(v, list) for v in relectures.values()):
            return relectures
    except FileNotFoundError:
        return {}
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        pass
    raise Doute(f"le compte des relectures ({FICHIER}) ne se lit pas")


def _ecrire(chemin: str, relectures: dict[str, list[str]]) -> None:
    dossier = os.path.dirname(chemin)
    os.makedirs(dossier, exist_ok=True)
    fd, temporaire = tempfile.mkstemp(dir=dossier, prefix=".relectures-pr-")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump({"relectures": relectures}, f, ensure_ascii=False, indent=2)
            f.flush()
            os.fsync(f.fileno())
        os.replace(temporaire, chemin)
    except BaseException:
        if os.path.exists(temporaire):
            os.unlink(temporaire)
        raise


def _reserver(chemin: str, pr: str, version: str) -> int:
    """Compte le départ, ou dit pourquoi il lui faut une carte. Lire et écrire sont
    un seul geste : deux demandes simultanées ne partent pas toutes les deux (une
    seule interface par dossier de données)."""
    with _VERROU:
        relectures = _lire(chemin)
        faites = relectures.get(pr, [])
        if version in faites:
            raise Doute("cette version de la PR est déjà partie en relecture")
        if len(faites) >= MAXIMUM:
            raise Doute("deux relectures de cette PR sont déjà parties")
        relectures[pr] = [*faites, version]
        _ecrire(chemin, relectures)
        return len(relectures[pr])


def juger(config, niveau: object, version_agent: dict | None, reference: object,
           reglee: bool) -> Jugement:
    """Le départ peut-il se passer de carte ? S'il le peut, il est déjà compté.
    `reglee` : `version_agent` est celle que la personne a réglée dans ce projet."""
    pr = version = ""
    try:
        depot, numero = lire_reference(reference)
        if depot not in depots_du_coffre(config.chemin_coffre):
            raise Doute("la PR n'est pas sur un dépôt du coffre")
        pr = f"{depot}#{numero}"
        if niveaux.normaliser(niveau) == "prudent":
            raise Doute("la conversation est en Prudent, où tout se demande")
        if (version_agent or {}).get("agent") != AGENT:
            raise Doute(f"seul le {AGENT} relit une PR sans carte")
        if not reglee:
            raise Doute(f"aucune version utilisable n'est réglée pour le {AGENT} dans le menu du projet")
        if not vault.lire_agent(config.chemin_coffre, AGENT).read_only:
            raise Doute(f"la fiche du {AGENT} n'est pas en lecture seule")
        ouverte, version = etat_de_la_pr(depot, numero, config.github_jeton)
        if not ouverte:
            raise Doute("la PR n'est pas ouverte")
        rang = _reserver(os.path.join(config.dossier_donnees, FICHIER), pr, version)
    except Doute as doute:
        return Jugement(False, f"Relecture d'une PR, avec votre accord : {doute}.", pr, version)
    except Exception as exc:  # noqa: BLE001 — une vérification en panne ne vaut jamais un accord
        return Jugement(False, "Relecture d'une PR, avec votre accord : la vérification a échoué "
                               f"({type(exc).__name__}).", pr, version)
    return Jugement(True, f"Partie sans carte : relecture de la PR {pr}, version {version[:7]} "
                          f"({rang} sur {MAXIMUM}).", pr, version)


def noter_depart_valide(config, jugement: Jugement) -> None:
    """Un départ validé à la main compte aussi. Un compte illisible reste tel quel :
    il interdit déjà tout départ sans carte, et la personne a donné son accord."""
    if jugement.sans_carte or not jugement.pr:
        return
    chemin = os.path.join(config.dossier_donnees, FICHIER)
    try:
        with _VERROU:
            relectures = _lire(chemin)
            relectures.setdefault(jugement.pr, []).append(jugement.version)
            _ecrire(chemin, relectures)
    except (Doute, OSError):
        return
