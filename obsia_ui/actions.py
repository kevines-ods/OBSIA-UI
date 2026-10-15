"""Une action proposée par l'agent est un bloc balisé dans sa réponse :

    ```action
    {"type": "ecrire_fichier", "chemin": "mémoire/assistant/note.md", "contenu": "…"}
    ```

Pas d'appel d'outil natif du fournisseur ici (Ollama en connaît, mais tous
les modèles ne le supportent pas) : une convention textuelle simple, que le
prompt de l'agent (le corps de son fichier dans IA/agents/) doit expliquer
au modèle. Le serveur ne fait jamais confiance à ce que contient le bloc —
`permissions.py` vérifie le chemin avant toute écriture réelle.
"""

from __future__ import annotations

import json
import re

_MOTIF_ACTION = re.compile(r"```action\s*\n(.*?)\n```", re.DOTALL)


def extraire_action(texte: str) -> tuple[str, dict | None]:
    """Retire le bloc balisé du texte affiché, et retourne l'action décrite
    (ou None si le bloc est absent ou illisible — une action mal formée
    n'est pas une action, pas une erreur qui bloque la réponse).
    """
    correspondance = _MOTIF_ACTION.search(texte)
    if not correspondance:
        return texte, None

    texte_nettoye = (texte[: correspondance.start()] + texte[correspondance.end() :]).strip()
    try:
        action = json.loads(correspondance.group(1))
    except json.JSONDecodeError:
        return texte_nettoye, None

    if not isinstance(action, dict) or "type" not in action or "chemin" not in action:
        return texte_nettoye, None

    return texte_nettoye, action
