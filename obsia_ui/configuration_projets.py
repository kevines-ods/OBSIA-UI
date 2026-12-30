"""La configuration de chaque projet (O1 ; US-111, US-112).

Un objet par projet, clé = nom du dossier du projet sous `PROJETS/`. Deux
champs, tous deux agent → identifiant de version : `equipe` (les conversations)
et `versions_sous_agents` (O3 : la version proposée quand un agent délègue sans
en nommer une). Et `seuil_reinitialisation` (O3b) : une part de la fenêtre du
modèle, de 1 à 100, ou absent. Et ceux de l'orchestrateur (O4a ; US-117) :
`niveau`, `priorite`, `carnets_actifs_max`. Les champs des tranches suivantes
s'y ajouteront, et ceux qu'on ne connaît pas se gardent.
Rangé dans `configuration-projets.json`, au dossier de données de l'interface —
jamais dans le coffre.

Ce module range et relit. Si une version réglée est encore utilisable, c'est le
gestionnaire qui le juge à chaque usage : une version supprimée ne vide pas
l'équipe en silence.
"""

from __future__ import annotations

import json
import os
import tempfile
import threading

FICHIER = "configuration-projets.json"
#: Le champ qui range les versions de chaque catalogue (cf. `versions.CATALOGUES`).
CHAMPS = {"agent": "equipe", "sous-agent": "versions_sous_agents"}
CHAMP_SEUIL = "seuil_reinitialisation"

#: Les niveaux qu'un projet peut prendre aujourd'hui, et celui que la tranche O9
#: livrera : le régler avant promettrait ce qui n'existe pas.
NIVEAUX = ("non_suivi", "observateur", "prudent")
NIVEAUX_A_VENIR = ("autonome",)

_VERROU = threading.Lock()


def _entier(mini: int, maxi: int):
    return lambda valeur: isinstance(valeur, int) and not isinstance(valeur, bool) and mini <= valeur <= maxi


#: Les réglages simples d'un projet : champ → (valeur valable, défaut, refus).
#: Une valeur fausse écrite à la main vaut le défaut ; `None` la retire.
REGLAGES = {
    CHAMP_SEUIL: (_entier(1, 100), None, "Le seuil est un nombre entier de 1 à 100, en pour cent, ou vide pour aucun."),
    "niveau": (lambda v: isinstance(v, str) and v in NIVEAUX, "non_suivi", "Niveau inconnu : « non suivi », « observateur » ou « prudent »."),
    "priorite": (_entier(0, 9), 0, "La priorité est un nombre entier de 0 à 9, le plus grand d'abord."),
    "carnets_actifs_max": (_entier(1, 99), None, "Le nombre de carnets actifs est un entier de 1 à 99, ou vide pour aucune limite."),
}


def refus(champ: str, valeur: object) -> str:
    """Pourquoi `valeur` ne se règle pas dans `champ`, ou ""."""
    if champ == "niveau" and isinstance(valeur, str) and valeur in NIVEAUX_A_VENIR:
        return f"Le niveau « {valeur} » n'est pas encore disponible."
    valable, _, raison = REGLAGES[champ]
    return "" if valeur is None or valable(valeur) else raison


class ConfigurationIllisible(Exception):
    """Le fichier existe mais ne se lit pas : rien ne s'écrit par-dessus."""


class Registre:
    def __init__(self, dossier_donnees: str):
        self.chemin = os.path.join(dossier_donnees, FICHIER)

    def _lire(self) -> dict:
        try:
            with open(self.chemin, encoding="utf-8") as f:
                donnees = json.load(f)
        except FileNotFoundError:
            return {}
        except (OSError, ValueError) as exc:
            raise ConfigurationIllisible(
                f"La configuration des projets est illisible : {FICHIER} ne se lit pas "
                f"({type(exc).__name__}). Rien n'y sera écrit tant qu'il n'est pas réparé ou retiré.") from exc
        projets = donnees.get("projets") if isinstance(donnees, dict) else None
        if not isinstance(projets, dict):
            raise ConfigurationIllisible(
                f"La configuration des projets est illisible : {FICHIER} n'a pas la forme attendue. "
                "Rien n'y sera écrit tant qu'il n'est pas réparé ou retiré.")
        return projets

    def _ecrire(self, projets: dict) -> None:
        dossier = os.path.dirname(self.chemin)
        os.makedirs(dossier, exist_ok=True)
        descripteur, temporaire = tempfile.mkstemp(dir=dossier, prefix=".configuration-projets-")
        try:
            with os.fdopen(descripteur, "w", encoding="utf-8") as f:
                json.dump({"projets": projets}, f, ensure_ascii=False, indent=2)
                # Sur le disque avant le remplacement : une coupure ne laisse
                # pas un fichier vide.
                f.flush()
                os.fsync(f.fileno())
            os.replace(temporaire, self.chemin)
        except BaseException:
            if os.path.exists(temporaire):
                os.unlink(temporaire)
            raise

    @staticmethod
    def _versions(projets: dict, projet: str, champ: str) -> dict[str, str]:
        objet = projets.get(projet)
        reglees = objet.get(champ) if isinstance(objet, dict) else None
        if not isinstance(reglees, dict):
            return {}
        return {a: v for a, v in reglees.items() if a and isinstance(v, str) and v}

    def equipe(self, projet: str) -> dict[str, str]:
        """L'équipe du projet, agent → version ; une entrée incohérente écrite
        à la main est ignorée."""
        return self.versions(projet, "agent")

    def versions(self, projet: str, catalogue: str) -> dict[str, str]:
        """Les versions réglées pour ce catalogue, agent → version."""
        with _VERROU:
            return self._versions(self._lire(), projet, CHAMPS[catalogue])

    def regler(self, projet: str, agent: str, version: str, catalogue: str = "agent") -> None:
        """Règle la version d'**un** agent (vide : le retire). Un agent à la
        fois, relu sous verrou : deux appareils qui règlent deux agents ne
        s'effacent pas."""
        champ = CHAMPS[catalogue]
        with _VERROU:
            projets = self._lire()
            reglees = self._versions(projets, projet, champ)
            if version:
                reglees[agent] = version
            else:
                reglees.pop(agent, None)
            objet = projets.get(projet)
            projets[projet] = {**(objet if isinstance(objet, dict) else {}), champ: reglees}
            self._ecrire(projets)

    def reglages(self, projet: str) -> dict:
        """Chaque champ de `REGLAGES`, à sa valeur ou à son défaut."""
        with _VERROU:
            return self._reglages(self._lire().get(projet))

    def suivis(self) -> dict[str, dict]:
        """Les réglages des projets que l'orchestrateur suit, par projet."""
        with _VERROU:
            tous = {projet: self._reglages(objet) for projet, objet in self._lire().items()}
        return {projet: r for projet, r in tous.items() if r["niveau"] != "non_suivi"}

    @staticmethod
    def _reglages(objet: object) -> dict:
        objet = objet if isinstance(objet, dict) else {}
        return {champ: objet[champ] if champ in objet and valable(objet[champ]) else defaut
                for champ, (valable, defaut, _) in REGLAGES.items()}

    def seuil(self, projet: str) -> int | None:
        """Le seuil de réinitialisation du projet, en pour cent, ou `None`."""
        return self.reglages(projet)[CHAMP_SEUIL]

    def regler_champs(self, projet: str, valeurs: dict) -> None:
        """Règle ces champs, et eux seuls, en une écriture ; `None` retire. À
        l'appelant de les avoir jugés (`refus`)."""
        with _VERROU:
            projets = self._lire()
            objet = projets.get(projet)
            objet = dict(objet) if isinstance(objet, dict) else {}
            for champ, valeur in valeurs.items():
                objet.pop(champ, None)
                if valeur is not None:
                    objet[champ] = valeur
            projets[projet] = objet
            self._ecrire(projets)
