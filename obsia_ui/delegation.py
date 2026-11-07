"""Une délégation proposée par un agent est un bloc balisé dans sa réponse :

    ```delegation
    {"agent": "assistant", "fournisseur": "openai_compat", "modele": "un-autre-modele",
     "instruction": "sous-tâche à confier"}
    ```

Elle désigne un AUTRE agent du coffre, sur un fournisseur/modèle explicite —
c'est le modèle qui choisit la répartition (US-10 : répartir coût et charge
entre plusieurs modèles), pas l'outil. Le serveur ne fait confiance ni au nom
d'agent ni au reste du bloc : il vérifie que l'agent existe déjà dans
`IA/agents/` (vault.py) avant de lancer quoi que ce soit — aucun rôle n'est
inventé ici (§1 de VAULT-CONTRACT.md, agents fantômes).
"""

from __future__ import annotations

import json
import re

_MOTIF_DELEGATION = re.compile(r"```delegation\s*\n(.*?)\n```", re.DOTALL)

_CLES_REQUISES = ("agent", "fournisseur", "modele", "instruction")
# `compte_rendu_attendu` (tranche 4b-a) est facultatif : hors des clés requises,
# un bloc à quatre clés reste une délégation valide.


def extraire_delegation(texte: str) -> tuple[str, dict | None]:
    """Retire le bloc balisé du texte affiché, et retourne la délégation
    décrite (ou None si le bloc est absent ou incomplet — une délégation mal
    formée n'est pas une délégation).
    """
    correspondance = _MOTIF_DELEGATION.search(texte)
    if not correspondance:
        return texte, None

    texte_nettoye = (texte[: correspondance.start()] + texte[correspondance.end() :]).strip()
    try:
        delegation = json.loads(correspondance.group(1))
    except json.JSONDecodeError:
        return texte_nettoye, None

    if not isinstance(delegation, dict) or any(cle not in delegation for cle in _CLES_REQUISES):
        return texte_nettoye, None

    return texte_nettoye, delegation
