#!/usr/bin/env python3
"""L'adresse du QR d'appairage suit le nom public — tenue par la **route**.

Le QR composait en dur `http://<hote>:<port>/?token=…` : dès que l'interface est
servie en HTTPS derrière un nom, le téléphone scannait une porte fermée (schéma
faux, port faux). `OBSIA_UI_PUBLIC_URL` — une origine seule — prend désormais la
main ; absente, la composition d'avant est conservée à l'identique.

`tests/test_adresse_appairage.py` éprouve la fonction de configuration ; il ne dit
rien de la route qui doit l'appeler. Or c'est là que la reprise du commit de Kev
pouvait se perdre : le découpage du serveur avait déplacé `GET /appairage` dans
`obsia_ui/gestionnaire/agents.py`, et une fonction juste que personne n'appelle
laisse le QR faux.

Rouge sur `main` avant la reprise : `adresse_d_appairage` n'y existe pas encore.
"""

import contextlib
import io
import json
import os
import sys
import tempfile
import threading
import urllib.request


ICI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(ICI))

echecs = 0


def verifier(libelle, condition, detail=""):
    global echecs
    print(f"[{'OK ' if condition else 'ÉCHEC'}] {libelle}" + (f" — {detail}" if detail and not condition else ""))
    echecs += 0 if condition else 1


def port_libre():
    """Un port que personne n'écoute : 8443 est pris par l'instance réelle."""
    import socket

    with socket.socket() as sonde:
        sonde.bind(("127.0.0.1", 0))
        return sonde.getsockname()[1]


def servir(adresse_publique):
    """Un serveur qui sert une vraie page d'appairage, avec ou sans nom public."""
    coffre = tempfile.mkdtemp(prefix="obsia-qr-coffre-")
    donnees = tempfile.mkdtemp(prefix="obsia-qr-donnees-")
    os.makedirs(os.path.join(coffre, "OBSIA", "IA", "agents"))
    with open(os.path.join(coffre, "OBSIA", "IA", "agents", "assistant.md"), "w", encoding="utf-8") as f:
        f.write("---\nname: assistant\ndescription: un agent\nread_only: true\n---\n\nBonjour.\n")
    port = port_libre()
    avant = dict(os.environ)
    os.environ.update({
        "OBSIA_UI_TOKEN": "le-vrai-jeton",
        "OBSIA_VAULT_PATH": coffre,
        "OBSIA_UI_HOST": "127.0.0.1",
        "OBSIA_UI_PORT": str(port),
        "OBSIA_UI_DATA": donnees,
        "OBSIA_UI_OPENAI_BASE_URL": "http://127.0.0.1:1",
        "OBSIA_UI_OPENAI_API_KEY": "cle",
        "OBSIA_UI_PUBLIC_URL": adresse_publique,
    })
    try:
        from obsia_ui import config, server

        with contextlib.redirect_stderr(io.StringIO()):
            srv = server.construire_serveur(config.charger())
    finally:
        os.environ.clear()
        os.environ.update(avant)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, f"http://127.0.0.1:{srv.server_address[1]}", port


def appairage(base):
    """Ce que la page d'appairage sert vraiment : l'adresse, et le QR en data URI."""
    requete = urllib.request.Request(f"{base}/appairage?token=le-vrai-jeton")
    with urllib.request.urlopen(requete) as reponse:
        return reponse.status, json.loads(reponse.read()), reponse.headers.get_content_type()


# ---- derrière un nom public : c'est lui, et rien d'autre -------------------
srv_public, base_public, _ = servir("https://mon-nom.example.org:8443")
statut, charge, type_ = appairage(base_public)
verifier("la route d'appairage répond", statut == 200, statut)
verifier(
    "elle sert un QR (image SVG en data URI)",
    charge.get("qr_data_uri", "").startswith("data:image/svg+xml"),
    str(charge.get("qr_data_uri"))[:40],
)
verifier(
    "le QR porte le nom public, schéma et port compris",
    charge.get("url") == "https://mon-nom.example.org:8443/?token=le-vrai-jeton",
    charge.get("url"),
)
verifier(
    "il porte toujours le jeton — sans lui le QR ne sert à rien",
    "token=le-vrai-jeton" in charge.get("url", ""),
    charge.get("url"),
)
srv_public.shutdown()

# ---- sans nom public : la composition d'avant, à l'identique ----------------
srv_local, base_local, port_local = servir("")
statut, charge, type_ = appairage(base_local)
verifier("sans nom public, la route répond aussi", statut == 200, statut)
verifier(
    "sans nom public, le QR garde http://<hote>:<port> (rien ne change pour qui n'en a pas)",
    charge.get("url") == f"http://127.0.0.1:{port_local}/?token=le-vrai-jeton",
    charge.get("url"),
)
srv_local.shutdown()

# ---- les bornes de la valeur : ce qui produirait un QR faux -----------------
# `test_adresse_appairage.py` couvre déjà le schéma, le chemin, la requête et le
# fragment. Restent trois valeurs qui passaient : un port hors 1-65535 (faute de
# frappe `84443`), une valeur non vide qui se réduit à rien (`/`), et un userinfo
# (`user:pass@`) qui finirait recopié dans le QR, donc dans l'historique du
# téléphone.
import obsia_ui.config as configuration  # noqa: E402


def refuse(valeur):
    try:
        configuration._valider_adresse_publique(valeur)
    except SystemExit:
        return True
    return False


for valeur in (
    "https://mon-nom.example.org:99999",  # au-delà de 65535
    "https://mon-nom.example.org:84443",  # faute de frappe
    "https://mon-nom.example.org:0",      # port 0 : aucune adresse
    "/",                                        # non vide, mais ne reste rien
    "https://user:motdepasse@mon-nom.example.org:8443",
):
    verifier(f"OBSIA_UI_PUBLIC_URL {valeur!r} est refusée au démarrage", refuse(valeur))

for valeur, attendu in (
    ("https://mon-nom.example.org:8443", "https://mon-nom.example.org:8443"),
    ("http://192.168.1.10:8443", "http://192.168.1.10:8443"),
    ("https://mon-nom.example.org", "https://mon-nom.example.org"),
    ("", ""),
):
    obtenu = ""
    try:
        obtenu = configuration._valider_adresse_publique(valeur)
    except SystemExit:
        obtenu = "<refusée>"
    verifier(f"une origine valable reste acceptée : {valeur!r}", obtenu == attendu, obtenu)

# Un jeton collé dans la variable — le format même de l'adresse d'appairage —
# ne doit jamais ressortir dans stderr : c'est le journal du service, et il se
# garde. Le refus ne recopie donc que `scheme://netloc`, jamais le brut.
import contextlib  # noqa: E402
import io  # noqa: E402

SECRET = "SECRET123"


def message_de_refus(valeur):
    tampon = io.StringIO()
    try:
        with contextlib.redirect_stderr(tampon):
            configuration._valider_adresse_publique(valeur)
    except SystemExit:
        pass
    return tampon.getvalue()


for valeur in (
    f"https://mon-nom.example.org:8443/?token={SECRET}",
    f"https://mon-nom.example.org:8443#token={SECRET}",
    f"https://mon-nom.example.org:8443/?token={SECRET}#frag",
):
    message = message_de_refus(valeur)
    verifier(
        f"le refus de {valeur!r} ne recopie pas le jeton dans stderr",
        SECRET not in message and "token" not in message,
        message.strip()[:160],
    )

# Hôte volontairement **différent** de l'exemple figé du message de refus : si
# la branche citait l'exemple au lieu de la valeur reçue, le critère passerait à
# vide — c'était le cas avant cette retouche.
HOTE_USERINFO = "relais-perso.example.net:9443"
mot_de_passe = message_de_refus(f"https://user:motdepasse@{HOTE_USERINFO}")
verifier(
    "le refus d'un userinfo ne recopie ni identifiant ni mot de passe",
    "motdepasse" not in mot_de_passe and "user:" not in mot_de_passe,
    mot_de_passe.strip()[:160],
)
verifier(
    "le refus nomme quand même la variable et l'hôte reçu, pour qu'on puisse corriger",
    "OBSIA_UI_PUBLIC_URL" in mot_de_passe and HOTE_USERINFO in mot_de_passe,
    mot_de_passe.strip()[:160],
)

# `84443` est un nombre : c'est un port hors bornes. Le message doit le dire
# ainsi, sans confondre la faute de frappe avec une valeur qui n'est pas un
# nombre.
message_port = message_de_refus("https://mon-nom.example.org:84443")
verifier(
    "un port hors 1-65535 est dit hors bornes, avec sa valeur",
    "84443" in message_port and "hors de 1-65535" in message_port
    and "pas un nombre" not in message_port,
    message_port.strip()[:160],
)
message_texte = message_de_refus("https://mon-nom.example.org:http")
verifier(
    "un port qui n'est pas un nombre est dit tel quel",
    "pas un nombre" in message_texte,
    message_texte.strip()[:160],
)

print()
if echecs:
    print(f"{echecs} vérification(s) en échec.")
else:
    print("Toutes les vérifications passent.")
sys.exit(1 if echecs else 0)
