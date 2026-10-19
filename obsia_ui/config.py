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
    hote_public: str
    openai_base_url: str
    openai_cle_api: str
    # La voix (phase 16) : deux adresses de services du réseau privé. Vides par
    # défaut, et **c'est l'état normal** tant que le chantier « Voix et dictée »
    # du homelab n'est pas fait — l'absence d'adresse retire les commandes de
    # l'écran, elle ne casse rien (voix.py, critère 12).
    stt_url: str = ""
    tts_url: str = ""
    stt_modele: str = "whisper-1"
    tts_modele: str = "tts-1"
    tts_voix: str = ""
    # Un service vocal local est rapide ; un service qui ne répond pas en 30 s
    # ne répondra pas, et l'écran ne doit pas rester bloqué dessus.
    voix_delai: float = 30.0
    # Le terminal (US-16) ouvre un shell sur la machine à quiconque tient le
    # jeton : il est **éteint par défaut** et ne s'allume que par
    # `OBSIA_UI_TERMINAL=1` (US-47). Éteint, ses routes répondent 404 et la
    # page ne montre pas son bouton.
    terminal_actif: bool = False


def charger() -> Config:
    jeton = os.environ.get("OBSIA_UI_TOKEN", "")
    if not jeton:
        print(
            "OBSIA_UI_TOKEN n'est pas défini — exporter les variables "
            "d'environnement avant de démarrer (export OBSIA_UI_TOKEN=…, ou "
            "set -a puis . ./.env). Le serveur ne lit pas .env lui-même : "
            "seul le shell le source.",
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
        hote=os.environ.get("OBSIA_UI_HOST", "127.0.0.1"),
        port=int(os.environ.get("OBSIA_UI_PORT", "8080")),
        chemin_coffre=chemin_coffre,
        ollama_host=os.environ.get("OLLAMA_HOST", "http://localhost:11434"),
        dossier_donnees=os.environ.get("OBSIA_UI_DATA", "data"),
        # l'adresse à laquelle le TÉLÉPHONE peut joindre ce service — pas
        # forcément la même que OBSIA_UI_HOST (0.0.0.0 n'est pas une
        # adresse qu'un autre appareil peut composer). À défaut, on
        # retombe sur OBSIA_UI_HOST : correct en local, à corriger dans
        # l'environnement pour un vrai appairage depuis le téléphone
        # (README).
        hote_public=os.environ.get(
            "OBSIA_UI_PUBLIC_HOST", os.environ.get("OBSIA_UI_HOST", "127.0.0.1")
        ),
        # second fournisseur (Phase 2) — optionnels au démarrage : l'absence
        # de clé ne bloque que la CRÉATION d'une session sur ce fournisseur,
        # jamais le démarrage du service (FournisseurMalConfigure, levée à
        # ce moment-là seulement, providers/openai_compat.py).
        openai_base_url=os.environ.get("OBSIA_UI_OPENAI_BASE_URL", "https://api.openai.com/v1"),
        openai_cle_api=os.environ.get("OBSIA_UI_OPENAI_API_KEY", ""),
        terminal_actif=os.environ.get("OBSIA_UI_TERMINAL", "") == "1",
        stt_url=os.environ.get("OBSIA_UI_STT_URL", ""),
        tts_url=os.environ.get("OBSIA_UI_TTS_URL", ""),
        stt_modele=os.environ.get("OBSIA_UI_STT_MODELE", "whisper-1"),
        tts_modele=os.environ.get("OBSIA_UI_TTS_MODELE", "tts-1"),
        tts_voix=os.environ.get("OBSIA_UI_TTS_VOIX", ""),
        voix_delai=float(os.environ.get("OBSIA_UI_VOIX_DELAI", "30")),
    )
