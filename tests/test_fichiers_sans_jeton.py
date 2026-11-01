"""Les fichiers servis sans jeton : leur réponse exacte, figée.

Test de caractérisation écrit avant le découpage de `server.py` (P1 de
l'analyse extérieure) : pour chaque route sans jeton — la page, son style, son
script, l'icône, les polices, `favicon.ico` —, le code, le type et les en-têtes
de protection, tels qu'ils sont. Un réagencement du serveur ne doit rien y
changer ; une route oubliée en chemin ferait un 401, et ce test le dirait.
"""
import contextlib
import io
import os
import sys
import tempfile
import threading
import urllib.error
import urllib.request

ICI = os.path.dirname(os.path.abspath(__file__))
RACINE = os.path.dirname(ICI)
sys.path.insert(0, RACINE)
STATIQUE = os.path.join(RACINE, "obsia_ui", "static")

ECHECS = []


def verifier(nom, condition, detail=""):
    print(f"[{'OK ' if condition else 'ÉCHEC'}] {nom}" + (f" — {detail}" if detail and not condition else ""))
    if not condition:
        ECHECS.append(nom)


racine = tempfile.mkdtemp(prefix="obsia-statiques-")
coffre = os.path.join(racine, "coffre")
os.makedirs(os.path.join(coffre, "OBSIA", "IA", "agents"))
os.environ.update({"OBSIA_UI_TOKEN": "le-vrai-jeton", "OBSIA_VAULT_PATH": coffre, "OBSIA_UI_HOST": "127.0.0.1",
                   "OBSIA_UI_PORT": "0", "OBSIA_UI_DATA": os.path.join(racine, "donnees")})
from obsia_ui import config, server  # noqa: E402

with contextlib.redirect_stderr(io.StringIO()):
    srv = server.construire_serveur(config.charger())
threading.Thread(target=srv.serve_forever, daemon=True).start()
base = f"http://127.0.0.1:{srv.server_address[1]}"


def lire(chemin):
    try:
        with urllib.request.urlopen(f"{base}{chemin}") as r:
            return r.status, dict(r.headers), r.read()
    except urllib.error.HTTPError as exc:
        return exc.code, dict(exc.headers), exc.read()


PROTEGES = ("X-Frame-Options", "Content-Security-Policy", "X-Content-Type-Options", "Referrer-Policy",
            "Cross-Origin-Resource-Policy", "Cache-Control")
ATTENDU = {
    "/": ("app.html", "text/html; charset=utf-8",
          {"X-Frame-Options": "DENY", "Content-Security-Policy": "frame-ancestors 'none'",
           "X-Content-Type-Options": "nosniff", "Referrer-Policy": "no-referrer", "Cache-Control": "no-cache"}),
    "/app.css": ("app.css", "text/css; charset=utf-8",
                 {"X-Content-Type-Options": "nosniff", "Cross-Origin-Resource-Policy": "same-origin",
                  "Cache-Control": "no-cache"}),
    "/app.js": ("app.js", "text/javascript; charset=utf-8",
                {"X-Content-Type-Options": "nosniff", "Cross-Origin-Resource-Policy": "same-origin",
                 "Cache-Control": "no-cache"}),
    "/icone.svg": ("icone.svg", "image/svg+xml", {}),
}
for police in sorted(server.POLICES):
    ATTENDU[f"/fonts/{police}"] = (os.path.join("fonts", police), "font/woff2", {})

try:
    for chemin, (fichier, type_attendu, entetes) in ATTENDU.items():
        st, h, corps = lire(chemin)
        with open(os.path.join(STATIQUE, fichier), "rb") as f:
            attendu = f.read()
        verifier(f"{chemin} : 200 sans jeton, le fichier entier", st == 200 and corps == attendu, st)
        verifier(f"{chemin} : type {type_attendu}", h.get("Content-Type") == type_attendu, h.get("Content-Type"))
        verifier(f"{chemin} : longueur annoncée exacte", h.get("Content-Length") == str(len(attendu)))
        vus = {k: h[k] for k in PROTEGES if k in h}
        verifier(f"{chemin} : en-têtes de protection inchangés", vus == entetes, vus)
        # Dans les deux sens : un en-tête ajouté (CORS, cookie…) se voit aussi.
        tous = {k for k in h if k not in ("Server", "Date", "Connection", "Content-Type", "Content-Length")}
        verifier(f"{chemin} : aucun autre en-tête", tous == set(entetes), sorted(tous - set(entetes)))
    # Toute exemption du jeton est une décision : la liste du serveur et celle
    # de ce test ne divergent pas en silence.
    verifier("toute route sans jeton du serveur est figée ici",
             set(ATTENDU) == set(server.FICHIERS_SANS_JETON) | {f"/fonts/{p}" for p in server.POLICES},
             sorted(set(server.FICHIERS_SANS_JETON) ^ {k for k in ATTENDU if not k.startswith("/fonts/")}))
    # `//app.js` n'en est pas un : http.server ramène les « / » de tête à un
    # seul (même fichier public), constaté sur le service.
    for detour in ("/fonts/../app.js", "/APP.JS", "/app.js/", "/fonts/%2e%2e/app.js",
                   "/fonts/..%2fapp.js", "/static/app.js"):
        verifier(f"{detour} : pas un détour vers un fichier sans jeton", lire(detour)[0] == 401, lire(detour)[0])
    st, h, corps = lire("/favicon.ico")
    verifier("/favicon.ico : 204 vide, sans jeton", st == 204 and corps == b"", st)
    verifier("une police inconnue n'est pas servie sans jeton", lire("/fonts/inconnue.woff2")[0] == 401)
    verifier("un autre fichier du dossier statique n'est pas servi sans jeton", lire("/app.html")[0] == 401)
    verifier("une route de données reste fermée sans jeton", lire("/sessions")[0] == 401)
finally:
    srv.shutdown()
    srv.server_close()

print()
print("Toutes les vérifications passent." if not ECHECS else f"{len(ECHECS)} échec(s).")
sys.exit(1 if ECHECS else 0)
