"""Les versions nommées d'un agent du coffre (phase 18, tranche E, US-43).

Une version **ne crée pas de rôle** : elle reprend un agent que le coffre
déclare — son rôle, son prompt, ses zones d'écriture — et lui donne **un outil**
et **un modèle**. « assistant (claude) » et « assistant (local) » font le même
travail avec deux outils différents ; c'est tout le retour n°6.

Ce que ce module tient :

- le réglage vit dans `versions.json`, au **dossier de données** de
  l'interface — jamais dans le coffre, jamais dans le dépôt ;
- le nom d'une version est **unique** : c'est lui qu'on voit au choix de la
  conversation, deux versions du même nom ne se distingueraient plus ;
- ce module ne lit pas le coffre. Que l'agent de base existe, que l'outil soit
  connu : c'est le serveur qui le vérifie, avec ce qu'il sait du coffre et de la
  machine. Supprimer une version ne touche donc **rien** d'autre que ce fichier.

Un outil s'écrit `acp:<agent en ligne de commande>` pour un pont ACP, ou par le
nom d'un fournisseur direct (`openai_compat`, `enregistre:<id>`).

Phase 21 (US-56, US-59) : une version porte aussi **ses MCP** — `mcp`, la liste
cochée, vide au départ, et `mcp_disparus`, ce qui en est tombé et pourquoi —, et
le fichier retient la **version par défaut** d'un fil neuf (`defaut`). Que ces
MCP soient déclarés par l'agent et configurés, c'est encore le serveur qui le
vérifie : ce module range, il ne juge pas.

2026-12-10 : il retient aussi la **version de départ propre à chaque agent**
(`defauts_agents`, agent → version), qui passe devant la version par défaut
commune ; une paire dont la version a disparu, changé d'agent ou passé
sous-agent s'efface d'elle-même.
"""

from __future__ import annotations

import json
import os
import tempfile
import threading
import uuid

from .niveaux import CONFIRMATION_DANGEREUX

FICHIER = "versions.json"
#: Préfixe d'un outil qui est un pont ACP : `acp:opencode`.
PREFIXE_ACP = "acp:"

# MCP réservés à une session **sans shell** (2026-11-18) : la fiche `gmail` le
# dit — un shell lirait le jeton OAuth ou réécrirait la configuration des MCP.
# Une version a un shell dès qu'elle passe par un pont ACP (son harnais porte
# son propre terminal) ou qu'elle coche « outils du harnais ». **Liste unique**
# du dépôt : le refus à la coche, le refus d'enregistrer, les cases grisées et
# le lancement la lisent tous ici.
RESERVES_SANS_SHELL = ("gmail",)


def a_un_shell(version: dict) -> bool:
    """Vrai si une session ouverte sur `version` dispose d'un terminal."""
    return str(version.get("outil", "")).startswith(PREFIXE_ACP) or version.get("outils_harnais") is True


def raison_reserve_sans_shell(mcp: object, acp: bool = False) -> str:
    """Pourquoi ce MCP ne se coche pas sur une version qui a un shell."""
    pourquoi = "un pont ACP porte le terminal de son harnais" if acp else "« outils du harnais » donne un terminal"
    return (f"« {mcp} » est réservé à une session sans shell (fiche du MCP) : {pourquoi}. "
            "Créez une version directe sans « outils du harnais » pour lui.")


def reserves_coches(version: dict) -> list[str]:
    """Les MCP réservés sans shell cochés sur une version qui a un shell."""
    if not a_un_shell(version):
        return []
    return [m for m in version.get("mcp", []) or [] if m in RESERVES_SANS_SHELL]
NOM_MAX = 60


#: Les niveaux qu'une version peut porter par défaut (décision 2026-11-14 :
#: pour un sous-agent, le niveau est le seul réglage de permission). Dangereux
#: ne se pose qu'en écrivant son mot (niveaux.CONFIRMATION_DANGEREUX) : un
#: formulaire ou un clic ne doit pas pouvoir l'armé par accident.
NIVEAUX_DE_VERSION = ("prudent", "confiance", "autonome", "dangereux")

#: Les deux catalogues d'une version (cadrage 2026-11-06) : « agent » ouvre
#: une conversation, « sous-agent » n'est proposée que par `proposer_sous_agent`.
CATALOGUES = ("agent", "sous-agent")


def _catalogue(catalogue: object, actuel: str = "agent") -> str:
    if catalogue is None or catalogue == "":
        return actuel if actuel in CATALOGUES else "agent"
    if catalogue not in CATALOGUES:
        raise VersionInvalide(
            f"Catalogue inconnu : choisissez parmi {', '.join(CATALOGUES)}.")
    return catalogue


def _niveau(niveau: object, actuel: str = "prudent") -> str:
    """Le niveau demandé, celui de la version s'il n'est pas donné, ou une
    VersionInvalide qui dit quoi choisir."""
    if niveau is None:
        return actuel
    if niveau not in NIVEAUX_DE_VERSION:
        raise VersionInvalide(
            f"Niveau d'autorisation inconnu ou pas encore disponible : choisissez parmi {', '.join(NIVEAUX_DE_VERSION)}.")
    return niveau


class VersionInvalide(ValueError):
    """Une version mal formée — la raison dit quoi corriger."""


class VersionsIllisibles(Exception):
    """Le fichier existe mais ne se lit pas. Jamais lu comme vide : la
    prochaine écriture effacerait toutes les versions sans un mot (même règle
    que les fournisseurs, relecture de la PR #60)."""


def _outils_harnais(valeur: object, outil: str, ancien: bool = False) -> bool:
    """La case « outils du harnais » (H1, 2026-11-15) : seule une version
    **directe** la prend — un pont ACP a les outils de son harnais. Absente
    (`None`), elle garde l'ancienne valeur ; seul un vrai booléen coche."""
    if outil.startswith(PREFIXE_ACP):
        return False
    return ancien if valeur is None else valeur is True


def _acces_distant(valeur: object, outil: str, ancien: bool = False) -> bool:
    """La case « accès distant » (pont `admin`, 2026-11-24, décision de
    l'utilisateur) : seule une version **directe** la prend — ses commandes
    joignent les machines du homelab par ssh, sans carte, par le relais.
    Absente (`None`), elle garde l'ancienne valeur ; seul un vrai booléen
    coche. Posée par le formulaire, jamais par une demande d'agent."""
    if outil.startswith(PREFIXE_ACP):
        return False
    return ancien if valeur is None else valeur is True


def vers_session(version: dict) -> tuple[str, str, str]:
    """`(fournisseur, modele, modele_outil)` d'une session ouverte sur la
    version. Pour un pont ACP, le « modèle » d'une session est le nom de
    l'agent en ligne de commande (docs/ACP.md) : le modèle choisi part donc dans
    `modele_outil`, que le pont reçoit par le protocole."""
    outil = version["outil"]
    if outil.startswith(PREFIXE_ACP):
        return "acp", outil[len(PREFIXE_ACP):], version.get("modele", "")
    return outil, version.get("modele", ""), ""


def moteur_libre(fournisseur: str, modele: str, modele_outil: str, version: dict | None) -> bool:
    """Vrai si le moteur d'une session diffère de celui de sa version, telle
    qu'elle est **maintenant** (cadrage des versions d'agent, 2026-12-09) :
    calculé à la lecture, jamais rangé — une version éditée après coup ne
    laisse pas un drapeau périmé (relecture M1, n° 3). Pour l'écran seulement :
    aucune garde n'en dépend. Un modèle vide sur la version veut dire « le
    défaut de l'outil » : celui que la session a retenu au premier tour ne
    compte pas comme un changement."""
    if version is None:
        return False
    v_fournisseur, v_modele, v_modele_outil = vers_session(version)
    if fournisseur != v_fournisseur:
        return True
    if fournisseur == "acp":
        return modele != v_modele or (bool(v_modele_outil) and modele_outil != v_modele_outil)
    return bool(v_modele) and modele != v_modele


def _defauts_valides(defauts: dict, versions: list[dict]) -> dict:
    """Le défaut de chaque agent (2026-12-10) : ne garde que les paires dont
    la version existe, est de cet agent et ouvre des conversations."""
    par_id = {v["id"]: v for v in versions}
    return {
        agent: ident for agent, ident in sorted(defauts.items())
        if isinstance(agent, str) and isinstance(ident, str) and ident in par_id
        and par_id[ident]["agent"] == agent and par_id[ident].get("catalogue") != "sous-agent"
    }


class Registre:
    def __init__(self, dossier_donnees: str):
        self.chemin = os.path.join(dossier_donnees, FICHIER)
        self._verrou = threading.Lock()

    def _lire(self) -> list[dict]:
        return self._lire_tout()["versions"]

    def _lire_tout(self) -> dict:
        try:
            with open(self.chemin, encoding="utf-8") as f:
                donnees = json.load(f)
        except FileNotFoundError:
            return {"versions": [], "defaut": "", "defauts_agents": {}}
        except (OSError, ValueError) as exc:
            raise VersionsIllisibles(
                f"Le fichier des versions d'agents {self.chemin} ne se lit pas ({type(exc).__name__}). "
                "Rien n'y sera écrit tant qu'il n'est pas réparé ou retiré."
            ) from exc
        if not isinstance(donnees, dict) or not isinstance(donnees.get("versions", []), list):
            raise VersionsIllisibles(
                f"Le fichier des versions d'agents {self.chemin} n'a pas la forme attendue. "
                "Rien n'y sera écrit tant qu'il n'est pas réparé ou retiré."
            )
        # Une entrée incomplète — écrite à la main, ou venue d'une fusion — est
        # ignorée plutôt que de faire tomber chaque geste (relecture de la PR #67).
        versions = [
            v for v in donnees.get("versions", [])
            if isinstance(v, dict) and all(isinstance(v.get(c), str) and v.get(c) for c in ("id", "nom", "agent", "outil"))
        ]
        # Une version d'avant la phase 21 n'a pas ces champs : elle n'a aucun MCP.
        # Une version d'avant la phase 22 (tranche B2) n'a pas `ecrire` : elle
        # est en lecture seule, comme avant.
        for v in versions:
            if not isinstance(v.get("mcp"), list):
                v["mcp"] = []
            if not isinstance(v.get("mcp_disparus"), list):
                v["mcp_disparus"] = []
            if v.get("effort") not in ("aucun", "faible", "normal", "eleve"):
                v["effort"] = "normal"
            # Une version d'avant les niveaux d'autorisation est prudente.
            # Dangereux, lui, ne se relit que **confirmé** (tranche D) : un
            # fichier écrit à la main en « dangereux » retombe prudent — la
            # confirmation est un geste d'API, pas une ligne qu'on édite.
            if v.get("niveau") not in NIVEAUX_DE_VERSION or (
                    v.get("niveau") == "dangereux"
                    and v.get("confirmation") != CONFIRMATION_DANGEREUX):
                v["niveau"] = "prudent"
            v.pop("confirmation", None)
            # Une version de sous-agent d'avant le 2026-11-14 portait la case
            # « peut écrire » : la migration se fait **à la lecture** (le fichier
            # du même nom garde ses données, il ne se réécrit pas pour ça) —
            # lecture seule → prudent ; `ecrire: true` au niveau prudent →
            # confiance (le comportement mesuré des tranches T3) ; les autres
            # niveaux seuls : ils sont déjà plus larges que la case.
            if v.get("catalogue") == "sous-agent" and v.get("ecrire") is True \
                    and v["niveau"] == "prudent":
                v["niveau"] = "confiance"
            # La case disparaît : le niveau est le seul réglage de permission
            # d'un sous-agent (décision 2026-11-14).
            v.pop("ecrire", None)
            # Une version d'avant la séparation des catalogues est un version
            # d'agent : la migration ne fait perdre aucune entrée.
            if v.get("catalogue") not in CATALOGUES:
                v["catalogue"] = "agent"
        defaut = donnees.get("defaut") if isinstance(donnees.get("defaut"), str) else ""
        if not any(v["id"] == defaut for v in versions):
            defaut = ""
        brut = donnees.get("defauts_agents")
        return {"versions": versions, "defaut": defaut,
                "defauts_agents": _defauts_valides(brut if isinstance(brut, dict) else {}, versions)}

    def _ecrire(self, versions: list[dict], defaut: str | None = None,
                defauts_agents: dict | None = None) -> None:
        if defaut is None or defauts_agents is None:
            actuel = self._lire_tout()
            defaut = actuel["defaut"] if defaut is None else defaut
            defauts_agents = actuel["defauts_agents"] if defauts_agents is None else defauts_agents
        if not any(v["id"] == defaut for v in versions):
            defaut = ""
        # Une version supprimée, passée sous-agent ou changée d'agent quitte le
        # défaut de son agent : l'agent repart sur la règle commune.
        defauts_agents = _defauts_valides(defauts_agents, versions)
        dossier = os.path.dirname(self.chemin)
        os.makedirs(dossier, exist_ok=True)
        descripteur, temporaire = tempfile.mkstemp(dir=dossier, prefix=".versions.", suffix=".tmp")
        try:
            # La marque de confirmation se repose **ici, la seule voie d'écriture**
            # (relecture de la PR #203) : la lecture la retire, `creer`/`editer`
            # la posaient, et chaque autre geste — renommer, MCP, effort, défaut
            # — l'effaçait, faisant retomber un Dangereux confirmé en prudent.
            # Elle n'est jamais exposée : la lecture la retire, et c'est elle
            # que `lister` sert ; ici, seule la copie qui part au fichier la porte.
            versions_ecrites = [
                dict(v, confirmation=CONFIRMATION_DANGEREUX)
                if v.get("niveau") == "dangereux" else v
                for v in versions
            ]
            with os.fdopen(descripteur, "w", encoding="utf-8") as f:
                json.dump({"versions": versions_ecrites, "defaut": defaut,
                           "defauts_agents": defauts_agents}, f, ensure_ascii=False, indent=2)
            os.replace(temporaire, self.chemin)
        except BaseException:
            try:
                os.unlink(temporaire)
            except OSError:
                pass
            raise

    def lister(self) -> list[dict]:
        with self._verrou:
            return self._lire()

    def obtenir(self, identifiant: str) -> dict | None:
        return next((v for v in self.lister() if v["id"] == identifiant), None)

    @staticmethod
    def _nom(nom: object) -> str:
        if not isinstance(nom, str) or not nom.strip():
            raise VersionInvalide("Une version porte un nom : c'est lui qu'on choisit à l'ouverture d'une conversation.")
        nom = " ".join(nom.split())
        if len(nom) > NOM_MAX:
            raise VersionInvalide(f"Le nom d'une version tient en {NOM_MAX} caractères.")
        return nom

    @staticmethod
    def _deja_pris(versions: list[dict], nom: str, sauf: str = "") -> bool:
        return any(v["nom"].casefold() == nom.casefold() and v["id"] != sauf for v in versions)

    def creer(self, nom: object, agent: str, outil: str, modele: object,
              niveau: object = None, catalogue: object = None,
              confirmation: object = None, outils_harnais: object = None,
              acces_distant: object = None) -> dict:
        """`agent` et `outil` arrivent **déjà vérifiés** par le serveur. Le
        niveau d'autorisation (décision 2026-11-14) est le seul réglage de
        permission ; Dangereux exige son mot écrit — le même que pour une
        session (niveaux.CONFIRMATION_DANGEREUX) : l'écriture et le terminal y
        passent sans validation, un accident ne doit pas pouvoir l'armer."""
        nom = self._nom(nom)
        modele = modele.strip() if isinstance(modele, str) else ""
        niveau = _niveau(niveau)
        self._confirmer_dangereux(niveau, confirmation)
        with self._verrou:
            versions = self._lire()
            if self._deja_pris(versions, nom):
                raise VersionInvalide(f"Une version s'appelle déjà « {nom} » : choisissez un autre nom.")
            version = {"id": uuid.uuid4().hex[:12], "nom": nom, "agent": agent, "outil": outil, "modele": modele,
                       "mcp": [], "mcp_disparus": [], "effort": "normal",
                       "niveau": niveau, "catalogue": _catalogue(catalogue),
                       "outils_harnais": _outils_harnais(outils_harnais, outil),
                       "acces_distant": _acces_distant(acces_distant, outil)}
            if niveau == "dangereux":
                # La marque de confirmation : c'est elle qui, à la relecture,
                # distingue un Dangereux **posé par l'API** d'un « dangereux »
                # écrit à la main (qui retombe prudent).
                version["confirmation"] = CONFIRMATION_DANGEREUX
            versions.append(version)
            self._ecrire(versions)
        return version

    @staticmethod
    def _confirmer_dangereux(niveau: str, confirmation: object) -> None:
        """Dangereux ne se pose qu'en écrivant « dangereux » (aligné sur les
        sessions, `gestionnaire._regler_niveau`) : pas d'accident de select."""
        if niveau == "dangereux" and confirmation != CONFIRMATION_DANGEREUX:
            raise VersionInvalide(
                "Le niveau Dangereux se confirme en écrivant « dangereux » : "
                "l'écriture et le terminal y passent sans validation.")

    def renommer(self, identifiant: str, nom: object) -> dict | None:
        nom = self._nom(nom)
        with self._verrou:
            versions = self._lire()
            version = next((v for v in versions if v["id"] == identifiant), None)
            if version is None:
                return None
            if self._deja_pris(versions, nom, sauf=identifiant):
                raise VersionInvalide(f"Une version s'appelle déjà « {nom} » : choisissez un autre nom.")
            version["nom"] = nom
            self._ecrire(versions)
        return version

    def editer(self, identifiant: str, nom: object, agent: str, outil: str,
               modele: object, niveau: object = None,
               catalogue: object = None, confirmation: object = None,
               outils_harnais: object = None, acces_distant: object = None) -> dict | None:
        """Mise à jour complète d'une version (phase 24, tranche E2, US-66) :
        le formulaire d'édition envoie les champs en une écriture. `agent` et
        `outil` arrivent **déjà vérifiés** par le serveur, comme à la création.
        Ce que l'édition ne reçoit pas — `effort`, `mcp`, `mcp_disparus` — est
        conservé tel quel. Le niveau absent garde celui de la version ; un
        passage **vers** Dangereux exige son mot écrit (le garder ne le
        redemande pas : une relecture d'un fichier déjà dangereux ne doit pas
        se réécouter à chaque geste)."""
        nom = self._nom(nom)
        modele = modele.strip() if isinstance(modele, str) else ""
        with self._verrou:
            versions = self._lire()
            version = next((v for v in versions if v["id"] == identifiant), None)
            if version is None:
                return None
            if self._deja_pris(versions, nom, sauf=identifiant):
                raise VersionInvalide(f"Une version s'appelle déjà « {nom} » : choisissez un autre nom.")
            version["nom"] = nom
            version["agent"] = agent
            version["outil"] = outil
            version["modele"] = modele
            version["outils_harnais"] = _outils_harnais(
                outils_harnais, outil, version.get("outils_harnais") is True)
            version["acces_distant"] = _acces_distant(
                acces_distant, outil, version.get("acces_distant") is True)
            # 2026-11-18 : un MCP réservé sans shell déjà coché interdit de
            # donner un shell à la version — le dire, ne rien écrire.
            reserves = reserves_coches(version)
            if reserves:
                raise VersionInvalide(
                    raison_reserve_sans_shell(reserves[0], outil.startswith(PREFIXE_ACP))
                    + " Décochez-le d'abord.")
            ancien = version.get("niveau", "prudent")
            version["niveau"] = _niveau(niveau, ancien)
            self._confirmer_dangereux(
                version["niveau"] if version["niveau"] != ancien else "", confirmation)
            version.pop("ecrire", None)
            version.pop("confirmation", None)
            if version["niveau"] == "dangereux":
                version["confirmation"] = CONFIRMATION_DANGEREUX
            nouveau_catalogue = _catalogue(catalogue, version.get("catalogue", "agent"))
            # Cadrage 2026-11-06 : la version par défaut ouvre des conversations ;
            # la basculer en sous-agent la rendrait inutilisable partout.
            if nouveau_catalogue == "sous-agent" and version["id"] == self._lire_tout()["defaut"]:
                raise VersionInvalide(
                    "Cette version est la version par défaut : elle ne peut pas devenir "
                    "une version de sous-agent. Retirez-la du défaut d'abord.")
            version["catalogue"] = nouveau_catalogue
            self._ecrire(versions)
        return version

    def supprimer(self, identifiant: str) -> bool:
        with self._verrou:
            versions = self._lire()
            restantes = [v for v in versions if v["id"] != identifiant]
            if len(restantes) == len(versions):
                return False
            self._ecrire(restantes)
        return True

    def regler_mcp(self, identifiant: str, noms: list[str]) -> dict | None:
        """Les MCP cochés, **déjà vérifiés** par le serveur. Recocher efface
        l'avis de disparition : l'utilisateur a repris la main."""
        with self._verrou:
            versions = self._lire()
            version = next((v for v in versions if v["id"] == identifiant), None)
            if version is None:
                return None
            version["mcp"] = sorted(set(noms))
            version["mcp_disparus"] = []
            self._ecrire(versions)
        return version

    def noter_disparus(self, identifiant: str, disparus: dict[str, str]) -> None:
        """Retire de la version les MCP qui ne valent plus, en gardant pourquoi.
        Leur coche est **effacée** : redéclarés un jour, ils ne reviennent pas
        seuls (critère 17)."""
        if not disparus:
            return
        with self._verrou:
            versions = self._lire()
            version = next((v for v in versions if v["id"] == identifiant), None)
            if version is None:
                return
            version["mcp"] = [m for m in version["mcp"] if m not in disparus]
            deja = {d.get("nom") for d in version["mcp_disparus"] if isinstance(d, dict)}
            version["mcp_disparus"] += [{"nom": n, "raison": r} for n, r in sorted(disparus.items()) if n not in deja]
            self._ecrire(versions)

    def regler_effort(self, identifiant: str, effort: str) -> dict | None:
        """Le niveau, **déjà vérifié** possible par le serveur (tranche B)."""
        with self._verrou:
            versions = self._lire()
            version = next((v for v in versions if v["id"] == identifiant), None)
            if version is None:
                return None
            version["effort"] = effort
            self._ecrire(versions)
        return version

    def defaut(self) -> str:
        with self._verrou:
            return self._lire_tout()["defaut"]

    def fixer_defaut(self, identifiant: str) -> bool:
        """`""` retire le défaut ; une version inconnue est refusée (`False`)."""
        with self._verrou:
            versions = self._lire()
            if identifiant and not any(v["id"] == identifiant for v in versions):
                return False
            self._ecrire(versions, defaut=identifiant)
        return True

    def defauts_agents(self) -> dict:
        with self._verrou:
            return self._lire_tout()["defauts_agents"]

    def fixer_defaut_agent(self, agent: str, identifiant: str) -> dict:
        """La version de départ propre à `agent` ; `""` la retire (l'agent
        repart sur la règle commune). Refuse une version inconnue, d'un autre
        agent ou de sous-agent (`VersionInvalide`)."""
        with self._verrou:
            tout = self._lire_tout()
            defauts = dict(tout["defauts_agents"])
            if identifiant:
                v = next((v for v in tout["versions"] if v["id"] == identifiant), None)
                if v is None:
                    raise VersionInvalide("Version inconnue : elle a peut-être été supprimée.")
                if v["agent"] != agent:
                    raise VersionInvalide(f"« {v['nom']} » n'est pas une version de l'agent « {agent} ».")
                if v.get("catalogue") == "sous-agent":
                    raise VersionInvalide(
                        f"« {v['nom']} » est une version de sous-agent : elle n'ouvre pas de conversation.")
                defauts[agent] = identifiant
            else:
                defauts.pop(agent, None)
            self._ecrire(tout["versions"], defaut=tout["defaut"], defauts_agents=defauts)
            return self._lire_tout()["defauts_agents"]
