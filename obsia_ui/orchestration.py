"""L'interrupteur de l'orchestration (O4a ; US-123) et le modèle de
l'orchestrateur (O4b).

Dans `orchestration.json`, au dossier de données de l'interface. `active` : un
booléen pour tous les projets, allumé par défaut. Éteint, il coupe les cycles de
l'orchestrateur et la réinitialisation programmée (O3b), et coupera les départs
sans carte. Les configurations des projets ne sont jamais touchées. `outil` et
`modele` : le modèle qui fait tourner les cycles, choisi au menu ; vides, aucun
cycle ne part. `accords` : ce que la personne a déjà accepté une fois pour
toutes (O5) ; l'orchestrateur ne répond à une question d'agent que par eux.

Un fichier illisible vaut « éteint », et se dit : dans le doute, rien n'agit
sans la personne. L'écrire de nouveau le répare — le modèle et les accords sont
à remettre : ceux de départ ne reviennent pas d'eux-mêmes.
"""

from __future__ import annotations

import json
import os
import tempfile
import threading

FICHIER = "orchestration.json"
MODELE_MAX = 200
ACCORDS_MAX, ACCORD_MAX = 10, 200
#: Décision du 2026-12-29.
ACCORDS_DEFAUT = ("Lancer la relecture d'une PR par le contradicteur.",
                  "Corriger les constats vérifiés de cette relecture.")
_VERROU = threading.Lock()


def accords_valides(accords) -> list[str] | None:
    """La liste nettoyée, une ligne par accord ; `None` si elle ne va pas."""
    if not isinstance(accords, list) or not all(isinstance(a, str) for a in accords):
        return None
    propres = [a.strip() for a in accords if a.strip()]
    if len(propres) > ACCORDS_MAX or any(len(a) > ACCORD_MAX or len(a.splitlines()) > 1 for a in propres):
        return None
    return propres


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

    def accords(self) -> list[str]:
        """Les accords permanents ; ceux de départ tant que rien n'est réglé,
        aucun si le réglage ne se lit pas."""
        donnees = self._lire()
        if donnees is None:
            return []
        if "accords" not in donnees:
            return list(ACCORDS_DEFAUT)
        return accords_valides(donnees["accords"]) or []

    def regler_accords(self, accords: list[str]) -> None:
        with _VERROU:
            # Illisible, il vaut « éteint » : comme pour le modèle.
            self._ecrire({**(self._lire() or {"active": self.active()}), "accords": accords})

    def _ou_vide(self) -> dict:
        """Le contenu à compléter ; illisible, la personne avait peut-être retiré
        les accords de départ : aucun ne revient sans elle."""
        donnees = self._lire()
        return {"accords": []} if donnees is None else donnees

    def regler(self, active: bool) -> None:
        with _VERROU:
            self._ecrire({**self._ou_vide(), "active": active})

    def regler_moteur(self, outil: str, modele: str) -> None:
        with _VERROU:
            donnees = self._lire()
            # Illisible, il vaut « éteint » : choisir un modèle ne le rallume pas.
            active = False if donnees is None else donnees.get("active", True)
            self._ecrire({**self._ou_vide(), "active": active, "outil": outil, "modele": modele})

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
