"""Fournisseur Ollama — HTTP local, bibliothèque standard uniquement
(urllib), streaming NDJSON. `think: true` demande le raisonnement séparé
quand le modèle le fournit (ex. deepseek-r1) ; un modèle qui ne le fournit
pas (ex. llama3) laisse le champ absent, et c'est l'appelant qui traduit
cette absence en message explicite (US-8, décision produit du cadrage) —
pas ce fournisseur, qui ne fait que relayer ce qu'Ollama envoie.
"""

from __future__ import annotations

import json
import socket
import urllib.error
import urllib.request
from typing import Iterator

from .base import Fournisseur, FournisseurInjoignable, Morceau


class OllamaProvider(Fournisseur):
    def __init__(self, hote: str, modele: str, delai_connexion: float = 5.0):
        self.hote = hote.rstrip("/")
        self.modele = modele
        self.delai_connexion = delai_connexion

    def repondre(self, prompt_systeme: str, instruction: str) -> Iterator[Morceau]:
        charge = json.dumps(
            {
                "model": self.modele,
                "stream": True,
                "think": True,
                "messages": [
                    {"role": "system", "content": prompt_systeme},
                    {"role": "user", "content": instruction},
                ],
            }
        ).encode("utf-8")

        requete = urllib.request.Request(
            f"{self.hote}/api/chat",
            data=charge,
            headers={"Content-Type": "application/json"},
            method="POST",
        )

        try:
            reponse = urllib.request.urlopen(requete, timeout=self.delai_connexion)
        except (urllib.error.URLError, ConnectionError, socket.timeout, OSError) as exc:
            raise FournisseurInjoignable(
                f"Le modèle « {self.modele} » (Ollama, {self.hote}) ne répond pas : {exc}"
            ) from exc

        try:
            with reponse:
                for ligne in reponse:
                    ligne = ligne.strip()
                    if not ligne:
                        continue
                    try:
                        objet = json.loads(ligne)
                    except json.JSONDecodeError:
                        continue
                    message = objet.get("message", {})
                    pensee = message.get("thinking")
                    if pensee:
                        yield Morceau(type="raisonnement", texte=pensee)
                    contenu = message.get("content")
                    if contenu:
                        yield Morceau(type="reponse", texte=contenu)
                    if objet.get("done"):
                        break
        except (urllib.error.URLError, ConnectionError, socket.timeout, OSError) as exc:
            raise FournisseurInjoignable(
                f"Le modèle « {self.modele} » (Ollama, {self.hote}) a coupé la connexion : {exc}"
            ) from exc
