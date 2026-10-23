"""Fournisseur générique pour toute API compatible OpenAI (OpenAI lui-même,
OpenRouter, un serveur llama.cpp/vLLM en mode compatible…) — c'est le
second fournisseur de la Phase 2, dont le seul but est de prouver que
`obsia_ui.providers` n'est pas câblé en dur sur Ollama.

Même contrat que providers/ollama.py : bibliothèque standard uniquement,
sépare raisonnement et réponse quand le fournisseur le donne (certaines
API compatibles OpenAI exposent `delta.reasoning_content`), lève une
erreur nommant le modèle si la connexion échoue.
"""

from __future__ import annotations

import json
import socket
import urllib.error
import urllib.request
from typing import Iterator

from .base import Fournisseur, FournisseurInjoignable, FournisseurMalConfigure, Morceau, serveur_muet, coupure



#: Les niveaux de l'interface vers les valeurs du schéma `ReasoningEffort`.
#: « normal » n'y est pas : il n'envoie rien.
VALEURS_EFFORT = {"aucun": "none", "faible": "low", "eleve": "high"}

class OpenAICompatProvider(Fournisseur):
    def __init__(self, base_url: str, cle_api: str, modele: str, delai_connexion: float = 10.0,
                 effort: str = "normal"):
        if not cle_api:
            # vérifié AVANT toute tentative de connexion — jamais une
            # erreur réseau qui masquerait qu'il manque juste une clé
            raise FournisseurMalConfigure(
                f"Aucune clé configurée pour le fournisseur API (modèle « {modele} »). "
                "Exporter OBSIA_UI_OPENAI_API_KEY avant de démarrer "
                "(voir .env.example)."
            )
        self.base_url = base_url.rstrip("/")
        self.cle_api = cle_api
        #: Phase 21 (US-58) : `reasoning_effort` du schéma officiel
        #: (`ReasoningEffort`, défaut `medium`). « Normal » n'envoie rien : le
        #: défaut du service, comme avant la phase.
        self.effort = effort
        self.modele = modele
        self.delai_connexion = delai_connexion

    def modeles(self) -> list[str]:
        requete = urllib.request.Request(
            f"{self.base_url}/models", headers={"Authorization": f"Bearer {self.cle_api}"}
        )
        try:
            with urllib.request.urlopen(requete, timeout=self.delai_connexion) as reponse:
                return [m.get("id", "") for m in json.loads(reponse.read()).get("data", []) if m.get("id")]
        except (urllib.error.URLError, OSError) as exc:
            raise serveur_muet(self.base_url, exc) from exc
        except ValueError:
            return []

    def repondre(
        self, prompt_systeme: str, instruction: str, historique: list[dict] | None = None
    ) -> Iterator[Morceau]:
        corps = {
            "model": self.modele,
            "stream": True,
            "messages": [
                {"role": "system", "content": prompt_systeme},
                *(historique or []),
                {"role": "user", "content": instruction},
            ],
        }
        if self.effort in VALEURS_EFFORT:
            corps["reasoning_effort"] = VALEURS_EFFORT[self.effort]
        charge = json.dumps(corps).encode("utf-8")

        requete = urllib.request.Request(
            f"{self.base_url}/chat/completions",
            data=charge,
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {self.cle_api}",
            },
            method="POST",
        )

        try:
            reponse = urllib.request.urlopen(requete, timeout=self.delai_connexion)
        except (urllib.error.URLError, ConnectionError, socket.timeout, OSError) as exc:
            raise serveur_muet(self.base_url, exc, self.modele) from exc

        try:
            with reponse:
                for ligne_brute in reponse:
                    ligne = ligne_brute.decode("utf-8").strip()
                    if not ligne or not ligne.startswith("data:"):
                        continue
                    contenu = ligne[len("data:"):].strip()
                    if contenu == "[DONE]":
                        break
                    try:
                        objet = json.loads(contenu)
                    except json.JSONDecodeError:
                        continue
                    choix = (objet.get("choices") or [{}])[0]
                    delta = choix.get("delta", {})
                    pensee = delta.get("reasoning_content") or delta.get("reasoning")
                    if pensee:
                        yield Morceau(type="raisonnement", texte=pensee)
                    texte = delta.get("content")
                    if texte:
                        yield Morceau(type="reponse", texte=texte)
        except (urllib.error.URLError, ConnectionError, socket.timeout, OSError) as exc:
            raise coupure(self.base_url, self.modele, self.delai_connexion, exc) from exc
