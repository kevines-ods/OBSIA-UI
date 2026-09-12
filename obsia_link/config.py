"""Configuration lue depuis l'environnement — jamais depuis le dépôt (§3/§4
du contrat OBSIA). Voir .env.example pour la liste des variables et leur
rôle.
"""

from __future__ import annotations

import os
import sys
from dataclasses import dataclass


@dataclass(frozen=True)
class Config:
    jeton: str
    hote: str
    port: int
    chemin_coffre: str
    ollama_host: str
    dossier_donnees: str


def charger() -> Config:
    jeton = os.environ.get("OBSIA_LINK_TOKEN", "")
    if not jeton:
        print(
            "OBSIA_LINK_TOKEN n'est pas défini — copier .env.example en .env "
            "et le remplir avant de démarrer.",
            file=sys.stderr,
        )
        sys.exit(1)

    chemin_coffre = os.environ.get("OBSIA_VAULT_PATH", "")
    if not chemin_coffre:
        print(
            "OBSIA_VAULT_PATH n'est pas défini — pointer vers la racine du "
            "coffre parent (le dossier qui contient OBSIA/).",
            file=sys.stderr,
        )
        sys.exit(1)

    return Config(
        jeton=jeton,
        hote=os.environ.get("OBSIA_LINK_HOST", "127.0.0.1"),
        port=int(os.environ.get("OBSIA_LINK_PORT", "8080")),
        chemin_coffre=chemin_coffre,
        ollama_host=os.environ.get("OLLAMA_HOST", "http://localhost:11434"),
        dossier_donnees=os.environ.get("OBSIA_LINK_DATA", "data"),
    )
