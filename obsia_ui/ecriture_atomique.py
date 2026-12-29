"""Remplacer un fichier d'un coup : une coupure laisse l'ancien ou le nouveau,
jamais un fichier à moitié écrit. Lisible par son seul propriétaire."""

import os
import tempfile


def ecrire(chemin: str, texte: str) -> None:
    dossier = os.path.dirname(chemin)
    os.makedirs(dossier, exist_ok=True)
    descripteur, temporaire = tempfile.mkstemp(dir=dossier, prefix=".orchestrateur-")
    try:
        with os.fdopen(descripteur, "w", encoding="utf-8") as f:
            f.write(texte)
            f.flush()
            os.fsync(f.fileno())
        os.replace(temporaire, chemin)
    except BaseException:
        if os.path.exists(temporaire):
            os.unlink(temporaire)
        raise
