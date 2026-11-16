#!/usr/bin/env python3
"""Les réglages de la voix — STT et TTS réglés depuis l'écran (2026-11-16).

Ce que cette suite prouve :

  1. sans fichier, l'environnement fait foi (valeurs par défaut) ;
  2. un réglage enregistré vit dans le dossier de données (`voix.json`), et
     l'emporte sur l'environnement — `GET /voix` et la dictée le suivent sans
     redémarrage ;
  3. une adresse qui porte un identifiant (`user:mdp@`) ou un autre schéma que
     http(s) est refusée en 400, et rien n'est écrit : une clé n'entre jamais
     par ce formulaire, elle reste dans sops ;
  4. un champ vide revient à la valeur de l'environnement ;
  5. « tester » dit joignable / injoignable pour chaque service, sans rien
     renvoyer d'autre que l'hôte et le port.

Bibliothèque standard seule.
"""
from __future__ import annotations

import contextlib
import io
import json
import os
import socket
import sys
import tempfile
import threading
import urllib.error
import urllib.request

ICI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(ICI))
ECHECS = []


def verifier(nom, condition, detail=""):
    print(f"[{'OK ' if condition else 'ÉCHEC'}] {nom}" + (f" — {detail}" if detail and not condition else ""))
    if not condition:
        ECHECS.append(nom)


def port_libre():
    with socket.socket() as prise:
        prise.bind(("127.0.0.1", 0))
        return prise.getsockname()[1]


racine = tempfile.mkdtemp(prefix="obsia-reglages-voix-")
coffre = os.path.join(racine, "coffre")
donnees = os.path.join(racine, "donnees")
os.makedirs(os.path.join(coffre, "OBSIA", "IA", "agents"))
with open(os.path.join(coffre, "OBSIA", "IA", "agents", "assistant.md"), "w", encoding="utf-8") as f:
    f.write("---\nname: assistant\ndescription: a\nread_only: false\n---\n\nFICHE.\n")
os.environ.update({"OBSIA_UI_TOKEN": "j", "OBSIA_VAULT_PATH": coffre, "OBSIA_UI_HOST": "127.0.0.1",
                   "OBSIA_UI_PORT": "0", "OBSIA_UI_DATA": donnees, "OBSIA_UI_TERMINAL": "",
                   "OBSIA_UI_STT_URL": "", "OBSIA_UI_TTS_URL": "http://env.invalid:8000/v1",
                   "OBSIA_UI_STT_MODELE": "whisper-1", "OBSIA_UI_TTS_MODELE": "tts-1",
                   "OBSIA_UI_TTS_VOIX": "", "OBSIA_UI_VOIX_DELAI": "2"})
from obsia_ui import config, server  # noqa: E402

with contextlib.redirect_stderr(io.StringIO()):
    srv = server.construire_serveur(config.charger())
threading.Thread(target=srv.serve_forever, daemon=True).start()
base = f"http://127.0.0.1:{srv.server_address[1]}"


def appel(methode, chemin, corps=None):
    donnees_corps = json.dumps(corps).encode() if corps is not None else None
    req = urllib.request.Request(f"{base}{chemin}?token=j", data=donnees_corps, method=methode)
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            return r.status, json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as exc:
        return exc.code, json.loads(exc.read() or b"{}")


# 1. L'environnement par défaut.
statut, lu = appel("GET", "/voix/reglages")
verifier("GET /voix/reglages répond 200", statut == 200, f"{statut} {lu}")
verifier("sans fichier : l'environnement fait foi",
         lu.get("tts_url") == "http://env.invalid:8000/v1" and lu.get("stt_url") == ""
         and lu.get("stt_modele") == "whisper-1", str(lu))
verifier("les valeurs de l'environnement sont dites", lu.get("environnement", {}).get("tts_modele") == "tts-1", str(lu))
statut, etat = appel("GET", "/voix")
verifier("dictée indisponible sans STT", etat["dictee"]["disponible"] is False, str(etat))

# 2. Enregistrer.
stt = f"http://127.0.0.1:{port_libre()}/v1"
statut, lu = appel("POST", "/voix/reglages", {"stt_url": stt, "stt_modele": "large-v3",
                                              "tts_voix": "fr_FR-siwis"})
verifier("POST /voix/reglages répond 200", statut == 200, f"{statut} {lu}")
chemin = os.path.join(donnees, "voix.json")
verifier("voix.json écrit dans le dossier de données", os.path.isfile(chemin))
if os.path.isfile(chemin):
    verifier("voix.json en 600", (os.stat(chemin).st_mode & 0o777) == 0o600, oct(os.stat(chemin).st_mode))
statut, etat = appel("GET", "/voix")
verifier("GET /voix suit le réglage sans redémarrage", etat["dictee"]["disponible"] is True
         and etat["dictee"]["service"] == stt.split("/")[2], str(etat))
statut, lu = appel("GET", "/voix/reglages")
verifier("le réglage l'emporte sur l'environnement", lu.get("stt_modele") == "large-v3"
         and lu.get("tts_url") == "http://env.invalid:8000/v1", str(lu))

# 3. Refus.
for mauvaise in ("http://moi:secret@hote:9000/v1", "file:///etc/passwd", "ftp://hote/x", "pas une adresse"):
    statut, lu = appel("POST", "/voix/reglages", {"tts_url": mauvaise})
    verifier(f"adresse refusée : {mauvaise.split(':')[0]}…", statut == 400, f"{statut} {lu}")
    verifier("le refus ne recopie pas l'identifiant", "secret" not in json.dumps(lu), str(lu))
statut, lu = appel("POST", "/voix/reglages", {"inconnu": "x"})
verifier("champ inconnu refusé", statut == 400, f"{statut} {lu}")
with open(chemin, encoding="utf-8") as f:
    verifier("rien d'écrit après un refus", "secret" not in f.read())

# 4. Champ vide → environnement.
statut, lu = appel("POST", "/voix/reglages", {"stt_modele": ""})
verifier("vide : retour à l'environnement", statut == 200 and lu.get("stt_modele") == "whisper-1", f"{statut} {lu}")

# 5. Tester.
ecoute = socket.socket()
ecoute.bind(("127.0.0.1", 0))
ecoute.listen(4)
tts = f"http://127.0.0.1:{ecoute.getsockname()[1]}/v1/audio"
appel("POST", "/voix/reglages", {"tts_url": tts})
statut, lu = appel("POST", "/voix/test", {})
verifier("POST /voix/test répond 200", statut == 200, f"{statut} {lu}")
verifier("STT éteint : injoignable", lu.get("dictee", {}).get("joignable") is False, str(lu))
verifier("TTS qui écoute : joignable", lu.get("ecoute", {}).get("joignable") is True, str(lu))
verifier("le test ne renvoie pas le chemin", "/v1/audio" not in json.dumps(lu), str(lu))
ecoute.close()

srv.shutdown()
print(f"\n{len(ECHECS)} échec(s)" if ECHECS else "\nTout est vert.")
sys.exit(1 if ECHECS else 0)
