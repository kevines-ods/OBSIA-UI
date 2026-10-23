"""L'effort de réflexion d'une version (phase 21, tranche B, US-58).

Quatre niveaux lisibles — aucun, faible, normal, élevé —, jamais ceux de chaque
fournisseur. **Normal n'envoie rien** : c'est le défaut du fournisseur, et le
comportement d'avant la phase. Les deux autres se traduisent :

- Ollama : un seul levier, `think` oui ou non ; « aucun » le retire, « faible »
  et « élevé » sont **dits** identiques à « normal » ;
- API compatibles OpenAI : `reasoning_effort` `none` / `low` / `high` (schéma
  officiel `ReasoningEffort`, https://github.com/openai/openai-openapi). Sur
  llama.cpp, `none` coupe la réflexion ; `low` et `high` ne sont que passés au
  gabarit du modèle, qui en tient compte ou non (README du serveur) ;
- ACP : l'option de catégorie `thought_level` que le pont expose, réglée par
  `session/set_config_option` avec **son** `configId` et `low` / `high` (forme
  lue dans la source du pont de claude, `src/session-effort.ts`). Opencode
  2.0.32 n'en expose aucune (mesuré le 2026-10-22).

Ce qu'un pont ACP expose dépend du **modèle** : on le retient par couple
(agent, modèle), à chaque ouverture de session, dans le dossier de données —
jamais dans le coffre. Avant toute session, on ne sait pas, et on le dit.
"""

from __future__ import annotations

import json
import os
import tempfile
import threading

NIVEAUX = ("aucun", "faible", "normal", "eleve")
#: Les valeurs ACP demandées pour chaque niveau ; « normal » n'en a pas.
#: « aucun » (ajouté le 2026-10-23 à la demande de l'utilisateur) coupe la
#: réflexion : `none`, qui la coupe vraiment sur llama.cpp.
VALEURS_ACP = {"aucun": "none", "faible": "low", "eleve": "high"}
FICHIER = "efforts-exposes.json"


class Exposes:
    """Ce que chaque couple (agent, modèle) a exposé à sa dernière session :
    la liste des valeurs `thought_level`, vide quand il n'expose rien."""

    def __init__(self, dossier_donnees: str):
        self.chemin = os.path.join(dossier_donnees, FICHIER)
        self._verrou = threading.Lock()

    @staticmethod
    def cle(agent: str, modele: str) -> str:
        return f"{agent}\n{modele}"

    def _lire(self) -> dict:
        try:
            with open(self.chemin, encoding="utf-8") as f:
                donnees = json.load(f)
        except (OSError, ValueError):
            # Perdre ce fichier ne perd qu'un savoir qui revient à la prochaine
            # session : on repart de « inconnu », sans bloquer personne.
            return {}
        return donnees if isinstance(donnees, dict) else {}

    def obtenir(self, agent: str, modele: str) -> list[str] | None:
        with self._verrou:
            valeur = self._lire().get(self.cle(agent, modele))
        return valeur if isinstance(valeur, list) else None

    def noter(self, agent: str, modele: str, valeurs: list[str]) -> None:
        with self._verrou:
            donnees = self._lire()
            donnees[self.cle(agent, modele)] = list(valeurs)
            os.makedirs(os.path.dirname(self.chemin), exist_ok=True)
            descripteur, temporaire = tempfile.mkstemp(dir=os.path.dirname(self.chemin), prefix=".efforts.", suffix=".tmp")
            try:
                with os.fdopen(descripteur, "w", encoding="utf-8") as f:
                    json.dump(donnees, f, ensure_ascii=False, indent=2)
                os.replace(temporaire, self.chemin)
            except BaseException:
                if os.path.exists(temporaire):
                    os.unlink(temporaire)
                raise


def niveaux(outil: str, agent_cli: str, modele: str, exposes: Exposes) -> dict[str, dict]:
    """`niveau → {possible, raison}` pour une version. « Normal » est toujours
    possible ; une raison accompagne tout niveau impossible, ou qui ne change
    rien."""
    possibles = {"normal": {"possible": True, "raison": ""}}
    if outil == "ollama":
        possibles["aucun"] = {"possible": True, "raison": ""}
        for n in ("faible", "eleve"):
            possibles[n] = {"possible": True, "raison": "identique à normal sur Ollama, qui ne sait que penser ou non"}
    elif agent_cli:
        valeurs = exposes.obtenir(agent_cli, modele)
        for niveau, valeur in VALEURS_ACP.items():
            if valeurs is None:
                possibles[niveau] = {"possible": False, "raison": "inconnu tant qu'aucune session n'a été ouverte sur ce modèle"}
            elif valeur not in valeurs:
                possibles[niveau] = {"possible": False, "raison": f"« {agent_cli} » n'expose pas ce réglage pour ce modèle"}
            else:
                possibles[niveau] = {"possible": True, "raison": ""}
    else:
        possibles["aucun"] = {"possible": True, "raison": ""}
        for n in ("faible", "eleve"):
            # Vrai sur l'API d'OpenAI ; sur llama.cpp, l'effet dépend du modèle.
            possibles[n] = {"possible": True, "raison": "sur llama.cpp, l'effet dépend du modèle chargé"}
    return {n: possibles[n] for n in NIVEAUX}
