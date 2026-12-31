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
#: L'ouverture seule, en début de ligne : une demande coupée ou mal refermée.
_MOTIF_OUVERTURE = re.compile(r"^[ \t]*```delegation[ \t]*$", re.MULTILINE)

_CLES_REQUISES = ("agent", "fournisseur", "modele", "instruction")
# `compte_rendu_attendu` (tranche 4b-a) est facultatif : hors des clés requises,
# un bloc à quatre clés reste une délégation valide.


def _lire(texte: str) -> tuple[str, dict | None, str]:
    """Le texte sans le bloc, la délégation décrite, et ce qui la rend
    inutilisable ("" si elle est bonne ou s'il n'y a pas de bloc)."""
    correspondance = _MOTIF_DELEGATION.search(texte)
    if not correspondance:
        # Le texte reste entier : on ne sait pas où la demande s'arrête.
        return texte, None, "son bloc n'est pas refermé" if _MOTIF_OUVERTURE.search(texte) else ""

    texte_nettoye = (texte[: correspondance.start()] + texte[correspondance.end() :]).strip()
    try:
        delegation = json.loads(correspondance.group(1))
    except json.JSONDecodeError:
        return texte_nettoye, None, "son JSON est illisible"

    if not isinstance(delegation, dict):
        return texte_nettoye, None, "un objet JSON était attendu"
    manquantes = [cle for cle in _CLES_REQUISES if cle not in delegation]
    if manquantes:
        return texte_nettoye, None, "il manque " + ", ".join(f"« {cle} »" for cle in manquantes)

    return texte_nettoye, delegation, ""


def extraire_delegation(texte: str) -> tuple[str, dict | None]:
    """Retire le bloc balisé du texte affiché, et retourne la délégation
    décrite (ou None si le bloc est absent ou incomplet — une délégation mal
    formée n'est pas une délégation).
    """
    texte_nettoye, delegation, _ = _lire(texte)
    return texte_nettoye, delegation


def avis_de_defaut(texte: str) -> str:
    """Ce que le fil dit d'un bloc qui n'est pas suivi, ou "" : sans cet
    avis, la personne croirait la tâche confiée."""
    defaut = _lire(texte)[2]
    return f"Demande de délégation mal écrite : elle n'est pas partie ({defaut})." if defaut else ""
