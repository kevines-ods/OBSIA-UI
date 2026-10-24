"""La disposition de l'interface (phase 20, tranche C2, US-52).

Une disposition, c'est un **réglage** : un preset (les largeurs des colonnes,
choisies d'avance) et, par colonne, la liste ordonnée des modules qui s'y
partagent la hauteur à parts égales. Elle vit dans `disposition.json`, au
**dossier de données** de l'interface — jamais dans le coffre, jamais dans le
dépôt (critère 16).

Ce que ce module tient :

- les **cinq dispositions toutes faites** : deux-fil-large, trois-fil-centre,
  trois-egales, quatre-egales, une-colonne-fil-seul ;
- la **disposition par défaut** : deux colonnes, conversations à gauche, le fil
  sur le reste — elle sert la conversation d'abord ;
- le **fil est obligatoire** : une disposition sans le fil est refusée, la
  conversation ne disparaît jamais sans un mot ;
- un module n'apparaît qu'**une fois** : un doublon est refusé ;
- ce module ne lit pas le coffre. Quels modules existent, c'est la page qui le
  sait ; le serveur valide seulement la forme et la présence du fil.
"""

from __future__ import annotations

import copy
import json
import os
import tempfile
import threading

FICHIER = "disposition.json"

#: Les cinq dispositions toutes faites : preset → largeurs des colonnes (CSS grid).
PRESETS: dict[str, list[str]] = {
    "deux-fil-large": ["minmax(0, 1fr)", "minmax(0, 3fr)"],
    "trois-fil-centre": ["minmax(0, 1fr)", "minmax(0, 2fr)", "minmax(0, 1fr)"],
    "trois-egales": ["minmax(0, 1fr)", "minmax(0, 1fr)", "minmax(0, 1fr)"],
    "quatre-egales": ["minmax(0, 1fr)", "minmax(0, 1fr)", "minmax(0, 1fr)", "minmax(0, 1fr)"],
    "une-colonne-fil-seul": ["minmax(0, 1fr)"],
}

#: La disposition par défaut : deux colonnes, conversations à gauche, le fil sur le reste.
PAR_DEFAUT: dict = {"preset": "deux-fil-large", "colonnes": [["conversations"], ["fil"]]}

#: Le module qui porte la conversation : obligatoire dans toute disposition.
FIL = "fil"


class DispositionInvalide(ValueError):
    """Une disposition mal formée — la raison dit quoi corriger."""


class DispositionIllisible(Exception):
    """Le fichier existe mais ne se lit pas. Jamais lu comme vide : la
    prochaine écriture effacerait le réglage sans un mot.

    Le message ne porte **pas** le chemin du fichier : il est destiné à
    l'utilisateur, et le chemin est une affaire de serveur. L'attribut
    `chemin` est là pour le journal (relecture #84, 5e passe, FAIBLE-1 :
    un chemin contenant une espace fuyait le masquage côté page)."""

    def __init__(self, message: str, chemin: str):
        super().__init__(message)
        self.chemin = chemin


def valider(disposition: dict, modules_connus: list[str] | None = None) -> dict:
    """Valide une disposition ; lève `DispositionInvalide` avec la raison.

    `modules_connus` est la liste des modules que la page déclare ; si elle
    est fournie, un module inconnu est refusé. Le serveur ne connaît pas les
    modules — il valide la forme et la présence du fil.
    """
    if not isinstance(disposition, dict):
        raise DispositionInvalide("Une disposition est un objet : {\"preset\": …, \"colonnes\": [[…], …]}.")
    preset = disposition.get("preset")
    if not isinstance(preset, str) or preset not in PRESETS:
        raise DispositionInvalide(
            f"Disposition inconnue : « {preset} ». Choisissez parmi : {', '.join(sorted(PRESETS))}."
        )
    colonnes = disposition.get("colonnes")
    if not isinstance(colonnes, list) or not colonnes:
        raise DispositionInvalide("Une disposition porte au moins une colonne : {\"colonnes\": [[…]]}.")
    # Le nombre de colonnes doit correspondre au preset.
    if len(colonnes) != len(PRESETS[preset]):
        raise DispositionInvalide(
            f"La disposition « {preset} » porte {len(PRESETS[preset])} colonne(s) ; "
            f"vous en avez donné {len(colonnes)}."
        )
    vus: set[str] = set()
    for i, colonne in enumerate(colonnes):
        if not isinstance(colonne, list):
            raise DispositionInvalide(f"La colonne {i + 1} n'est pas une liste de modules.")
        for id_module in colonne:
            if not isinstance(id_module, str) or not id_module:
                raise DispositionInvalide(f"La colonne {i + 1} porte un module sans nom.")
            if id_module in vus:
                raise DispositionInvalide(
                    f"Le module « {id_module} » apparaît deux fois : un module n'a qu'une place."
                )
            vus.add(id_module)
            if modules_connus is not None and id_module not in modules_connus:
                raise DispositionInvalide(f"Module inconnu : « {id_module} ».")
    if FIL not in vus:
        raise DispositionInvalide(
            "Le fil est obligatoire : la conversation ne disparaît jamais sans un mot."
        )
    return {"preset": preset, "colonnes": [list(c) for c in colonnes]}


class Registre:
    def __init__(self, dossier_donnees: str):
        self.chemin = os.path.join(dossier_donnees, FICHIER)
        self._verrou = threading.Lock()

    def _lire(self) -> dict:
        try:
            with open(self.chemin, encoding="utf-8") as f:
                donnees = json.load(f)
        except FileNotFoundError:
            # Copie profonde : `dict` ne copierait que la surface, et les listes
            # imbriquées resteraient celles du module — un `append` sur la
            # disposition courante modifierait le défaut pour tout le processus
            # (relecture #84, N1).
            return copy.deepcopy(PAR_DEFAUT)
        except (OSError, ValueError) as exc:
            raise DispositionIllisible(
                f"Le fichier de disposition ne se lit pas ({type(exc).__name__}). "
                "Rien n'y sera écrit tant qu'il n'est pas réparé ou retiré.",
                self.chemin,
            ) from exc
        if not isinstance(donnees, dict):
            raise DispositionIllisible(
                "Le fichier de disposition n'a pas la forme attendue. "
                "Rien n'y sera écrit tant qu'il n'est pas réparé ou retiré.",
                self.chemin,
            )
        # Une disposition d'avant C2, ou écrite à la main : on valide ce qu'on lit.
        try:
            return valider(donnees)
        except DispositionInvalide as exc:
            raise DispositionIllisible(
                f"Le fichier de disposition n'a pas la forme attendue ({exc}). "
                "Rien n'y sera écrit tant qu'il n'est pas réparé ou retiré.",
                self.chemin,
            ) from exc

    def _ecrire(self, disposition: dict) -> None:
        dossier = os.path.dirname(self.chemin)
        os.makedirs(dossier, exist_ok=True)
        descripteur, temporaire = tempfile.mkstemp(dir=dossier, prefix=".disposition.", suffix=".tmp")
        try:
            with os.fdopen(descripteur, "w", encoding="utf-8") as f:
                json.dump(disposition, f, ensure_ascii=False, indent=2)
            os.replace(temporaire, self.chemin)
        except BaseException:
            try:
                os.unlink(temporaire)
            except OSError:
                pass
            raise

    def obtenir(self) -> dict:
        """La disposition courante — par défaut si rien n'est enregistré."""
        with self._verrou:
            return self._lire()

    def enregistrer(self, disposition: dict) -> dict:
        """Valide et enregistre une disposition ; lève `DispositionInvalide`.

        Lit d'abord le fichier : un fichier illisible est signalé, jamais
        écrasé en silence (même règle que les versions, relecture de la PR #60).
        """
        valide = valider(disposition)
        with self._verrou:
            self._lire()
            self._ecrire(valide)
        return valide

    @staticmethod
    def presets() -> list[str]:
        """Les cinq dispositions toutes faites, dans l'ordre du menu."""
        return list(PRESETS)
