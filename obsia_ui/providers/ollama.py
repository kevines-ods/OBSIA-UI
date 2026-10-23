"""Fournisseur Ollama — HTTP local, bibliothèque standard uniquement
(urllib), streaming NDJSON. `think: true` demande le raisonnement séparé, et
n'est envoyé qu'aux modèles qui annoncent la capacité `thinking` dans
`/api/show` (phase 18) — Ollama refuse la requête entière d'un modèle qui ne
sait pas réfléchir. Un modèle qui ne fournit pas de raisonnement laisse le
champ absent, et c'est l'appelant qui traduit
cette absence en message explicite (US-8, décision produit du cadrage) —
pas ce fournisseur, qui ne fait que relayer ce qu'Ollama envoie.
"""

from __future__ import annotations

import json
import socket
import urllib.error
import urllib.request
from typing import Iterator

from .base import Fournisseur, FournisseurInjoignable, Morceau, serveur_muet, coupure


class OllamaProvider(Fournisseur):
    def __init__(self, hote: str, modele: str, delai_connexion: float = 5.0, effort: str = "normal"):
        self.hote = hote.rstrip("/")
        self.modele = modele
        self.delai_connexion = delai_connexion
        #: Phase 21 (US-58). Ollama n'a qu'un levier, `think` oui ou non :
        #: « aucun » le retire ; les trois autres gardent le comportement
        #: d'avant — le panneau dit qu'ils sont identiques ici.
        self.effort = effort

    def _sait_reflechir(self) -> bool:
        """Le modèle annonce-t-il `thinking` ? Toute réponse inattendue vaut
        non : sans `think`, on perd au pire le raisonnement séparé ; avec un
        `think` de trop, on perd la réponse entière. (Non éprouvé sur une vraie
        instance Ollama : la forme de `/api/show` vient de sa documentation.)"""
        requete = urllib.request.Request(
            f"{self.hote}/api/show",
            data=json.dumps({"model": self.modele}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(requete, timeout=self.delai_connexion) as reponse:
                return "thinking" in (json.loads(reponse.read()).get("capabilities") or [])
        except (urllib.error.URLError, OSError, ValueError, AttributeError):
            return False

    def modeles(self) -> list[str]:
        try:
            with urllib.request.urlopen(f"{self.hote}/api/tags", timeout=self.delai_connexion) as reponse:
                return [m.get("name", "") for m in json.loads(reponse.read()).get("models", []) if m.get("name")]
        except (urllib.error.URLError, OSError) as exc:
            raise serveur_muet(self.hote, exc) from exc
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
        if self.effort != "aucun" and self._sait_reflechir():
            corps["think"] = True
        charge = json.dumps(corps).encode("utf-8")

        requete = urllib.request.Request(
            f"{self.hote}/api/chat",
            data=charge,
            headers={"Content-Type": "application/json"},
            method="POST",
        )

        try:
            reponse = urllib.request.urlopen(requete, timeout=self.delai_connexion)
        except (urllib.error.URLError, ConnectionError, socket.timeout, OSError) as exc:
            raise serveur_muet(self.hote, exc, self.modele) from exc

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
            raise coupure(self.hote, self.modele, self.delai_connexion, exc) from exc
