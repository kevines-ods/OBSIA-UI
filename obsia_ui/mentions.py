"""Une arobase collée à un chemin fait joindre le fichier par l'agent lui-même.

Mesuré le 2026-12-28 avec un fichier témoin : claude joint tout fichier lisible,
vibe ceux de son dossier de travail et toute image. Aucun outil n'est appelé, donc
aucune carte ne s'affiche et aucun juge ne passe. Le compte rendu d'un sous-agent,
une page ou un courrier cité dans un message pouvait faire partir une clé.

Deux barrières : le texte envoyé à tout agent (`neutraliser`), et pour claude son
propre réglage (`REGLAGE_CLAUDE`, compris depuis sa version 2.1.299). L'agent voit
toujours le chemin : s'il en a besoin, il l'ouvre par ses outils, qui sont jugés.
"""
from __future__ import annotations

import os
import re

REGLAGE_CLAUDE = {"CLAUDE_CODE_DISABLE_FILE_MENTIONS": "1"}

#: L'arobase, si rien d'un mot ne la précède (une adresse n'est pas une mention),
#: puis ce qu'elle désigne : entre guillemets, ou les caractères d'un chemin.
_MENTION = re.compile(r"""(?<![^\W_])(?<!_)@(?=(?P<cite>["'])(?P<entre>[^\n]*?)(?P=cite)|(?P<nu>[\w./\\\-()\[\]{}~:]+))""")
_ABSOLU = re.compile(r"[/\\~]|\.\.?[/\\]|[A-Za-z]:[/\\]")


def _designe_un_fichier(candidat: str, dossier: str) -> bool:
    if _ABSOLU.match(candidat):
        return True
    # La ponctuation d'une phrase colle au nom sans en faire partie.
    for nom in {candidat, candidat.rstrip(".:)]}"), candidat.split(":", 1)[0]}:
        try:
            if nom and os.path.lexists(os.path.join(dossier, nom)):
                return True
        except (OSError, ValueError):
            continue
    return False


def neutraliser(texte: str, dossier: str) -> str:
    """`texte`, une espace glissée entre l'arobase et ce qui désigne un fichier.

    Un chemin absolu l'est toujours, qu'il existe ou non ici : l'agent peut tourner
    sous un autre compte. Un nom relatif ne l'est que s'il existe dans `dossier`,
    sinon `@dataclass` ou le nom d'un paquet npm seraient abîmés."""
    def couper(m: re.Match) -> str:
        candidat = m["entre"] if m["cite"] else m["nu"]
        return "@ " if _designe_un_fichier(candidat, dossier) else "@"
    return _MENTION.sub(couper, texte)
