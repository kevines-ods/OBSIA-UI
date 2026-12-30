"""Les flux sans jeton dans l'adresse (2026-12-16, chantier « mémoire du service »).

`EventSource` ne sait pas envoyer d'en-tête : la page mettait le jeton dans
l'URL des flux (`/sessions/<id>/events`, `/terminal/sortie`), et Caddy la
recopiait dans son journal à chaque flux coupé. Désormais la page demande,
jeton en en-tête, un cookie de flux (`POST /flux/cookie`) ; ce cookie n'ouvre
que les flux, et le jeton dans l'URL d'un flux est refusé.
"""
import contextlib
import http.client
import io
import os
import sys
import tempfile
import threading

ICI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(ICI))
ECHECS = []


def verifier(nom, condition, detail=""):
    print(f"[{'OK ' if condition else 'ÉCHEC'}] {nom}" + (f" — {detail}" if detail and not condition else ""))
    if not condition:
        ECHECS.append(nom)


racine = tempfile.mkdtemp(prefix="obsia-flux-cookie-")
coffre = os.path.join(racine, "coffre")
os.makedirs(os.path.join(coffre, "OBSIA", "IA", "agents"))
with open(os.path.join(coffre, "OBSIA", "IA", "agents", "assistant.md"), "w", encoding="utf-8") as f:
    f.write("---\nname: assistant\ndescription: a\nread_only: false\n---\n\nFICHE.\n")
JETON = "jeton-de-test-flux"
os.environ.update({"OBSIA_UI_TOKEN": JETON, "OBSIA_VAULT_PATH": coffre, "OBSIA_UI_HOST": "127.0.0.1",
                   "OBSIA_UI_PORT": "0", "OBSIA_UI_DATA": os.path.join(racine, "donnees"), "OBSIA_UI_TERMINAL": ""})
from obsia_ui import config, server  # noqa: E402

with contextlib.redirect_stderr(io.StringIO()):
    srv = server.construire_serveur(config.charger())
threading.Thread(target=srv.serve_forever, daemon=True).start()
PORT = srv.server_address[1]


def requete(methode, chemin, entetes=None):
    conn = http.client.HTTPConnection("127.0.0.1", PORT, timeout=10)
    try:
        conn.request(methode, chemin, body=b"{}" if methode == "POST" else None, headers=entetes or {})
        r = conn.getresponse()
        return r.status, r.getheader("Set-Cookie") or "", r.read()
    finally:
        conn.close()


EN_TETE = {"Authorization": f"Bearer {JETON}"}
FLUX = "/sessions/inconnue/events"  # 404 « session introuvable » une fois la garde passée
TERMINAL = "/terminal/sortie?depuis=0"  # 404 « terminal éteint » une fois la garde passée

try:
    st, cookie, _ = requete("POST", "/flux/cookie")
    verifier("sans jeton, pas de cookie de flux : 401", st == 401 and not cookie, (st, cookie))

    st, cookie, _ = requete("POST", "/flux/cookie", EN_TETE)
    verifier("jeton en en-tête : 204 et un cookie de flux", st == 204 and cookie.startswith("obsia_flux="), (st, cookie))
    attributs = [a.strip().lower() for a in cookie.split(";")]
    verifier("le cookie est HttpOnly", "httponly" in attributs, cookie)
    verifier("le cookie est SameSite=Strict", "samesite=strict" in attributs, cookie)
    verifier("le cookie vaut pour tout le site (Path=/)", "path=/" in attributs, cookie)
    verifier("en clair (sans proxy https), pas de Secure : le navigateur le refuserait", "secure" not in attributs,
             cookie)
    valeur = cookie.split(";")[0].split("=", 1)[1]
    verifier("le cookie ne porte pas le jeton lui-même", valeur and JETON not in valeur, valeur)

    _, cookie_https, _ = requete("POST", "/flux/cookie", {**EN_TETE, "X-Forwarded-Proto": "https"})
    verifier("derrière le proxy https : Secure", "secure" in [a.strip().lower() for a in cookie_https.split(";")],
             cookie_https)

    AVEC_COOKIE = {"Cookie": f"autre=1; obsia_flux={valeur}"}
    st, _, corps = requete("GET", FLUX, AVEC_COOKIE)
    verifier("le cookie ouvre le flux d'une session", st == 404 and b"route inconnue" not in corps, (st, corps[:80]))
    st, _, corps = requete("GET", TERMINAL, AVEC_COOKIE)
    verifier("le cookie ouvre le flux du terminal", st == 404 and b"terminal est" in corps, (st, corps[:80]))
    st, _, _ = requete("GET", FLUX, EN_TETE)
    verifier("le jeton en en-tête ouvre toujours un flux", st == 404, st)

    st, _, _ = requete("GET", f"{FLUX}?token={JETON}")
    verifier("le jeton dans l'URL d'un flux est refusé", st == 401, st)
    st, _, _ = requete("GET", f"{TERMINAL}&token={JETON}")
    verifier("le jeton dans l'URL du terminal est refusé", st == 401, st)
    st, _, _ = requete("GET", FLUX, {"Cookie": "obsia_flux=faux"})
    verifier("un cookie faux est refusé", st == 401, st)
    st, _, _ = requete("GET", FLUX, {"Cookie": f"obsia_flux={JETON}"})
    verifier("le jeton brut en cookie est refusé", st == 401, st)

    st, _, _ = requete("GET", "/sessions", AVEC_COOKIE)
    verifier("le cookie n'ouvre rien d'autre qu'un flux (GET)", st == 401, st)
    st, _, _ = requete("POST", "/sessions", AVEC_COOKIE)
    verifier("le cookie n'ouvre rien d'autre qu'un flux (POST)", st == 401, st)

    page = open(os.path.join(os.path.dirname(ICI), "obsia_ui", "static", "terminal.js"), encoding="utf-8").read()
    verifier("la page n'écrit plus le jeton dans l'URL d'un flux", "token=" not in page)
finally:
    srv.shutdown()
    srv.server_close()

print()
print("Toutes les vérifications passent." if not ECHECS else f"{len(ECHECS)} échec(s).")
sys.exit(1 if ECHECS else 0)
