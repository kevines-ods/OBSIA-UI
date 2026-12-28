"""L'interrupteur de l'orchestration (O4a ; US-123).

Un booléen pour tous les projets, allumé par défaut, dans `orchestration.json`
au dossier de données de l'interface. Éteint, il coupe la réinitialisation
programmée (O3b), et coupera les cycles, les messages et les départs sans carte
de l'orchestrateur. Les configurations des projets ne sont jamais touchées.

Un fichier illisible vaut « éteint », et se dit : dans le doute, rien n'agit
sans la personne. L'écrire de nouveau le répare — il ne porte que ce booléen.
"""

from __future__ import annotations

import json
import os
import tempfile

FICHIER = "orchestration.json"


class Interrupteur:
    def __init__(self, dossier_donnees: str):
        self.chemin = os.path.join(dossier_donnees, FICHIER)

    def etat(self) -> dict:
        """`{active, erreur}` ; `erreur` dit pourquoi un fichier présent ne se
        lit pas."""
        try:
            with open(self.chemin, encoding="utf-8") as f:
                donnees = json.load(f)
        except FileNotFoundError:
            return {"active": True, "erreur": ""}
        except (OSError, ValueError):
            donnees = None
        active = donnees.get("active") if isinstance(donnees, dict) else None
        if not isinstance(active, bool):
            return {"active": False,
                    "erreur": f"Le réglage de l'orchestration est illisible ({FICHIER}) : elle est tenue pour éteinte."}
        return {"active": active, "erreur": ""}

    def active(self) -> bool:
        return self.etat()["active"]

    def regler(self, active: bool) -> None:
        dossier = os.path.dirname(self.chemin)
        os.makedirs(dossier, exist_ok=True)
        descripteur, temporaire = tempfile.mkstemp(dir=dossier, prefix=".orchestration-")
        try:
            with os.fdopen(descripteur, "w", encoding="utf-8") as f:
                json.dump({"active": active}, f)
                f.flush()
                os.fsync(f.fileno())
            os.replace(temporaire, self.chemin)
        except BaseException:
            if os.path.exists(temporaire):
                os.unlink(temporaire)
            raise
