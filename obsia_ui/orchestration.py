"""L'interrupteur de l'orchestration (O4a ; US-123) et le modèle de
l'orchestrateur (O4b).

Dans `orchestration.json`, au dossier de données de l'interface. `active` : un
booléen pour tous les projets, allumé par défaut. Éteint, il coupe les cycles de
l'orchestrateur et la réinitialisation programmée (O3b), et coupera les départs
sans carte. Les configurations des projets ne sont jamais touchées. `outil` et
`modele` : le modèle qui fait tourner les cycles, choisi au menu ; vides, aucun
cycle ne part.

Un fichier illisible vaut « éteint », et se dit : dans le doute, rien n'agit
sans la personne. L'écrire de nouveau le répare — le modèle est à rechoisir.
"""

from __future__ import annotations

import json
import os
import tempfile
import threading

FICHIER = "orchestration.json"
MODELE_MAX = 200
_VERROU = threading.Lock()


class Interrupteur:
    def __init__(self, dossier_donnees: str):
        self.chemin = os.path.join(dossier_donnees, FICHIER)

    def _lire(self) -> dict | None:
        """Le contenu ; vide sans fichier, `None` s'il est illisible."""
        try:
            with open(self.chemin, encoding="utf-8") as f:
                donnees = json.load(f)
        except FileNotFoundError:
            return {}
        except (OSError, ValueError):
            return None
        return donnees if isinstance(donnees, dict) and isinstance(donnees.get("active"), bool) else None

    def etat(self) -> dict:
        """`{active, erreur}` ; `erreur` dit pourquoi un fichier présent ne se
        lit pas."""
        donnees = self._lire()
        if donnees is None:
            return {"active": False,
                    "erreur": f"Le réglage de l'orchestration est illisible ({FICHIER}) : elle est tenue pour éteinte."}
        return {"active": donnees.get("active", True), "erreur": ""}

    def active(self) -> bool:
        return self.etat()["active"]

    def moteur(self) -> dict[str, str]:
        """`{outil, modele}` de l'orchestrateur, vides sans choix."""
        donnees = self._lire() or {}
        outil, modele = donnees.get("outil"), donnees.get("modele")
        if not (isinstance(outil, str) and outil and isinstance(modele, str) and modele):
            return {"outil": "", "modele": ""}
        return {"outil": outil, "modele": modele}

    def regler(self, active: bool) -> None:
        with _VERROU:
            self._ecrire({**(self._lire() or {}), "active": active})

    def regler_moteur(self, outil: str, modele: str) -> None:
        with _VERROU:
            donnees = self._lire()
            # Illisible, il vaut « éteint » : choisir un modèle ne le rallume pas.
            active = False if donnees is None else donnees.get("active", True)
            self._ecrire({**(donnees or {}), "active": active, "outil": outil, "modele": modele})

    def _ecrire(self, donnees: dict) -> None:
        dossier = os.path.dirname(self.chemin)
        os.makedirs(dossier, exist_ok=True)
        descripteur, temporaire = tempfile.mkstemp(dir=dossier, prefix=".orchestration-")
        try:
            with os.fdopen(descripteur, "w", encoding="utf-8") as f:
                json.dump(donnees, f, ensure_ascii=False)
                f.flush()
                os.fsync(f.fileno())
            os.replace(temporaire, self.chemin)
        except BaseException:
            if os.path.exists(temporaire):
                os.unlink(temporaire)
            raise
