"""L'ETag des fichiers statiques et le 304 de revalidation (tranche 2, point 5).

Les statiques partaient entiers à chaque chargement : aucun ETag, donc
`Cache-Control: no-cache` obligeait le navigateur à revalider, et la
revalidation ne pouvait rien épargner — elle récupérait les 278 Ko. Ici, un
GET sans `If-None-Match` rend son ETag, et un GET qui le présente rend 304
**sans corps** : seuls les en-têtes voyagent.

Critères, un par preuve :
1. premier chargement : 200, un ETag rendu ;
2. rechargement avec le même `If-None-Match` : 304, aucun octet de corps ;
3. fichier modifié : ETag différent, et la réponse repart en 200 ;
4. `If-None-Match` inconnu ou mal formé : 200, le fichier entier ;
5. deux fichiers différents ne partagent pas le même ETag.
"""
import contextlib
import http.client
import io
import os
import sys
import shutil
import tempfile
import threading
import urllib.request

ICI = os.path.dirname(os.path.abspath(__file__))
RACINE = os.path.dirname(ICI)
sys.path.insert(0, ICI)
sys.path.insert(0, RACINE)

ECHECS = []


def verifier(nom, condition, detail=""):
    print(f"[{'OK ' if condition else 'ÉCHEC'}] {nom}" + (f" — {detail}" if detail and not condition else ""))
    if not condition:
        ECHECS.append(nom)


racine = tempfile.mkdtemp(prefix="obsia-etag-")
coffre = os.path.join(racine, "coffre")
# Une copie : cette suite modifie l'icône, et la CI en tourne d'autres en même
# temps qui lisent la vraie (test_fichiers_sans_jeton, rouge le 2026-12-26).
STATIQUE = os.path.join(racine, "static")
shutil.copytree(os.path.join(RACINE, "obsia_ui", "static"), STATIQUE)
os.makedirs(os.path.join(coffre, "OBSIA", "IA", "agents"))
os.environ.update({"OBSIA_UI_TOKEN": "le-vrai-jeton", "OBSIA_VAULT_PATH": coffre, "OBSIA_UI_HOST": "127.0.0.1",
                   "OBSIA_UI_PORT": "0", "OBSIA_UI_DATA": os.path.join(racine, "donnees")})
from obsia_ui import config, server  # noqa: E402
from obsia_ui.gestionnaire import socle  # noqa: E402

socle.DOSSIER_STATIQUE = STATIQUE

with contextlib.redirect_stderr(io.StringIO()):
    srv = server.construire_serveur(config.charger())
threading.Thread(target=srv.serve_forever, daemon=True).start()
port = srv.server_address[1]


def demande(chemin, if_none_match=None):
    """Un GET brut : `http.client` laisse lire le 304 tel quel, que
    `urllib` traiterait en erreur."""
    c = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    entetes = {"If-None-Match": if_none_match} if if_none_match is not None else {}
    c.request("GET", chemin, headers=entetes)
    r = c.getresponse()
    st, h, corps = r.status, dict(r.getheaders()), r.read()
    c.close()
    return st, h, corps


try:
    # 1 — premier chargement : 200 avec un ETag, sur la page et un script.
    police = sorted(server.POLICES)[0]
    chemins = {"/": "app.html", "/app.js": "app.js", "/fonts/" + police: os.path.join("fonts", police)}
    etags = {}
    for chemin, fichier in chemins.items():
        st, h, corps = demande(chemin)
        etags[chemin] = h.get("ETag", "")
        with open(os.path.join(STATIQUE, fichier), "rb") as f:
            attendu = f.read()
        verifier(f"{chemin} : premier chargement 200 avec le corps entier", st == 200 and corps == attendu, st)
        verifier(f"{chemin} : un ETag est rendu, entre guillemets",
                  etags[chemin].startswith('"') and etags[chemin].endswith('"') and len(etags[chemin]) > 2,
                  etags[chemin])
    verifier("la page garde son Cache-Control: no-cache (la revalidation reste obligatoire)",
             demande("/")[1].get("Cache-Control") == "no-cache", demande("/")[1].get("Cache-Control"))
    verifier("l'app.js garde son Cache-Control: no-cache",
             demande("/app.js")[1].get("Cache-Control") == "no-cache",
             demande("/app.js")[1].get("Cache-Control"))

    # 5 — deux fichiers différents ne partagent pas le même ETag.
    verifier("deux fichiers différents portent deux ETag différents",
             etags["/"] != etags["/app.js"], (etags["/"], etags["/app.js"]))

    # 2 — rechargement : l'ETag présenté rend 304 sans un octet de corps.
    for chemin, etag in etags.items():
        st, h, corps = demande(chemin, if_none_match=etag)
        verifier(f"{chemin} : If-None-Match identique rend 304", st == 304, st)
        verifier(f"{chemin} : le 304 ne porte aucun corps", corps == b"", len(corps))
        verifier(f"{chemin} : le 304 rend le même ETag", h.get("ETag") == etag, h.get("ETag"))
        verifier(f"{chemin} : le 304 garde son Content-Length à 0", h.get("Content-Length") == "0",
                  h.get("Content-Length"))
    verifier("une liste d'ETag où figure le sien rend aussi 304 (If-None-Match multiple)",
             demande("/app.js", if_none_match='"autre-etag", ' + etags["/app.js"])[0] == 304,
             demande("/app.js", if_none_match='"autre-etag", ' + etags["/app.js"])[0])

    # 4 — un If-None-Match inconnu ou mal formé rend le fichier entier.
    for malforme in ('"personne-ne-porte-ça"', "*incomplet", '""', "sans-guillemets", '"a" "b'):
        st, h, corps = demande("/app.js", if_none_match=malforme)
        verifier(f"un If-None-Match mal formé ({malforme!r}) rend 200 et le fichier",
                 st == 200 and corps != b"", st)

    # 3 — un fichier modifié change d'ETag, et repart en 200.
    icone = os.path.join(STATIQUE, "icone.svg")
    with open(icone, "rb") as f:
        original = f.read()
    st, h, _ = demande("/icone.svg")
    etag_avant = h.get("ETag", "")
    verifier("/icone.svg : un ETag est rendu (avant modification)", etag_avant.startswith('"'), etag_avant)
    try:
        with open(icone, "wb") as f:
            f.write(original + b"<!-- modifie -->")
        st, h, _ = demande("/icone.svg")
        verifier("un fichier modifié change d'ETag",
                 st == 200 and h.get("ETag", "") != etag_avant, (etag_avant, h.get("ETag")))
        st, h, corps = demande("/icone.svg", if_none_match=etag_avant)
        verifier("l'ancien ETag sur le fichier modifié rend 200 avec le nouveau contenu",
                 st == 200 and b"modifie" in corps, st)
    finally:
        with open(icone, "wb") as f:
            f.write(original)

    # 2-bis — la mesure de la tranche : ce que coûte le deuxième chargement.
    _, _, corps = demande("/app.js")
    st, h, corps304 = demande("/app.js", if_none_match=etags["/app.js"])
    verifier("le deuxième chargement n'échange plus le corps du premier",
             st == 304 and len(corps304) == 0 and len(corps) > 0, (len(corps), len(corps304)))
finally:
    srv.shutdown()
    srv.server_close()

print()
print("Toutes les vérifications passent." if not ECHECS else f"{len(ECHECS)} échec(s).")
sys.exit(1 if ECHECS else 0)
