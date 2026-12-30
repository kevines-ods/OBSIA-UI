"""La page se rafraîchit sans redemander le jeton (retour d'usage, 2026-10-30).

La page lit le jeton dans l'adresse, le range dans le stockage du navigateur
et le retire de l'adresse (US-47). Mais le serveur exigeait ce jeton **dans
l'adresse** pour servir la page elle-même : au rafraîchissement, « jeton
manquant ou invalide », avant que la page ait pu relire le sien.

La page n'est qu'une coquille — aucune donnée, aucun secret : tout ce qui est
réel passe par des routes qui, elles, gardent le jeton obligatoire. Ce que
cette suite prouve :

  1. `GET /` répond la page sans jeton ;
  2. les routes de données refusent toujours sans jeton, ou avec un faux (401) ;
  3. bout à bout (Chromium) : ouverte avec le jeton, la page le retire de
     l'adresse ; rafraîchie, elle se recharge et liste les conversations, sans
     aucun refus ;
  4. la page n'envoie rien à un autre serveur (requête, image, formulaire…),
     et garde ce dont elle a besoin : ses routes, ses images, le code QR
     d'appairage, le son lu.
"""
import contextlib
import http.server
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import urllib.error
import urllib.request

ICI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, ICI)
sys.path.insert(0, os.path.dirname(ICI))
import page_source  # noqa: E402

echecs = 0


def verifier(libelle, condition, detail=""):
    global echecs
    print(f"[{'OK ' if condition else 'ÉCHEC'}] {libelle}" + (f" — {detail}" if detail and not condition else ""))
    echecs += 0 if condition else 1


coffre = tempfile.mkdtemp(prefix="obsia-jeton-coffre-")
donnees = tempfile.mkdtemp(prefix="obsia-jeton-donnees-")
os.makedirs(os.path.join(coffre, "OBSIA", "IA", "agents"))
with open(os.path.join(coffre, "OBSIA", "IA", "agents", "assistant.md"), "w", encoding="utf-8") as f:
    f.write("---\nname: assistant\ndescription: un agent\nread_only: true\n---\n\nBonjour.\n")
avant = dict(os.environ)
os.environ.update({"OBSIA_UI_TOKEN": "le-vrai-jeton", "OBSIA_VAULT_PATH": coffre, "OBSIA_UI_HOST": "127.0.0.1",
                   "OBSIA_UI_PORT": "0", "OBSIA_UI_DATA": donnees,
                   "OBSIA_UI_OPENAI_BASE_URL": "http://127.0.0.1:1", "OBSIA_UI_OPENAI_API_KEY": "cle"})
from obsia_ui import config, server  # noqa: E402

try:
    with contextlib.redirect_stderr(io.StringIO()):
        srv = server.construire_serveur(config.charger())
finally:
    os.environ.clear()
    os.environ.update(avant)
threading.Thread(target=srv.serve_forever, daemon=True).start()
base = f"http://127.0.0.1:{srv.server_address[1]}"


def code(chemin, methode="GET"):
    requete = urllib.request.Request(f"{base}{chemin}", method=methode, data=b"{}" if methode == "POST" else None,
                                     headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(requete) as r:
            return r.status, r.read()
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read()


try:
    requete = urllib.request.Request(f"{base}/")
    with urllib.request.urlopen(requete) as r:
        st, corps, entetes = r.status, r.read(), r.headers
    verifier("la page s'ouvre sans jeton", st == 200 and b"<html" in corps.lower(), f"{st}")
    verifier("… et ne porte pas le jeton", b"le-vrai-jeton" not in corps)
    verifier("… et refuse d'être encadrée par un site tiers",
             entetes.get("X-Frame-Options") == "DENY" and "frame-ancestors 'none'" in (entetes.get("Content-Security-Policy") or ""),
             str(dict(entetes)))
    verifier("… et se revalide à chaque chargement", entetes.get("Cache-Control") == "no-cache", str(dict(entetes)))
    st, _ = code("/?token=faux")
    verifier("la page s'ouvre aussi avec un faux jeton (c'est l'API qui refuse)", st == 200, f"{st}")
    st_css, corps_css = code("/app.css")
    verifier("le style de la page se charge sans jeton, et ne porte pas le jeton",
             st_css == 200 and b"le-vrai-jeton" not in corps_css and b"{" in corps_css, f"{st_css}")
    verifier("la page charge bien ce style", b'href="./app.css"' in corps)
    st_js, corps_js = code("/app.js")
    verifier("le script de la page se charge sans jeton, et ne porte pas le jeton",
             st_js == 200 and b"le-vrai-jeton" not in corps_js, f"{st_js}")
    verifier("la page charge bien ce script", b'src="./app.js"' in corps)
    with open(os.path.join(ICI, "..", "obsia_ui", "static", "app.js"), "rb") as f:
        verifier("le script servi est le fichier entier, octet pour octet", corps_js == f.read())
    # Les autres scripts que la page charge (découpage de app.js, T0) : chacun se
    # sert sans jeton, se charge bien, et arrive entier. La liste se lit dans
    # `app.html` : un fichier ajouté à la page sans être déclaré au serveur
    # répondrait 401, et cette boucle est ce qui le dit.
    scripts = page_source.scripts_de_la_page()
    verifier("la page charge ses scripts, et app.js reste le premier", scripts[:1] == ["app.js"], str(scripts))
    verifier("aucun script n'est chargé deux fois", len(scripts) == len(set(scripts)), str(scripts))
    for script in scripts:
        st_script, corps_script = code("/" + script)
        verifier(f"{script} se charge sans jeton, et ne porte pas le jeton",
                 st_script == 200 and b"le-vrai-jeton" not in corps_script, f"{st_script}")
        verifier(f"la page charge bien {script}", f'src="./{script}"'.encode() in corps)
        with open(os.path.join(ICI, "..", "obsia_ui", "static", script), "rb") as f:
            verifier(f"{script} : le fichier servi est le fichier entier, octet pour octet", corps_script == f.read())
    with open(os.path.join(ICI, "..", "obsia_ui", "static", "app.css"), "rb") as f:
        verifier("le style servi est le fichier entier, octet pour octet", corps_css == f.read())

    appel = urllib.request.Request(f"{base}/sessions?token=le-vrai-jeton", method="POST",
                                   data=json.dumps({"agent": "assistant", "fournisseur": "openai_compat", "modele": "m"}).encode(),
                                   headers={"Content-Type": "application/json"})
    sid = json.load(urllib.request.urlopen(appel))["id"]
    # Les routes dont une exemption serait la pire : le jeton lui-même
    # (/appairage), un fil entier et son flux, les gestes sur un fil.
    for chemin, methode in (("/sessions", "GET"), ("/chantiers", "GET"), ("/agents", "GET"), ("/mcp", "GET"),
                            ("/versions", "GET"), ("/appairage", "GET"), (f"/sessions/{sid}", "GET"),
                            (f"/sessions/{sid}/events", "GET"), ("/sessions", "POST"),
                            (f"/sessions/{sid}/tours", "POST"), (f"/sessions/{sid}/arret", "POST")):
        st, corps = code(chemin, methode)
        verifier(f"{methode} {chemin.replace(sid, '<id>')} : refusé sans jeton (401)", st == 401, f"{st}")
        st, _ = code(chemin + "?token=faux", methode)
        verifier(f"{methode} {chemin.replace(sid, '<id>')} : refusé avec un faux jeton (401)", st == 401, f"{st}")
    st, corps = code("/appairage?token=faux")
    verifier("un refus d'/appairage ne laisse pas sortir le jeton", b"le-vrai-jeton" not in corps)
    st, _ = code("/sessions?token=le-vrai-jeton")
    verifier("avec le bon jeton, les données répondent", st == 200, f"{st}")
    node = shutil.which("node")
    verifier("node est là (requis pour l'épreuve de page)", bool(node))
    if node:
        recus: list[str] = []

        class Ailleurs(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                recus.append(self.path)
                self.send_response(204)
                self.end_headers()

            do_POST = do_GET

            def log_message(self, *_):
                pass

        ailleurs = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Ailleurs)
        threading.Thread(target=ailleurs.serve_forever, daemon=True).start()
        try:
            sortie = subprocess.run([node, os.path.join(ICI, "page_sans_jeton.mjs"), f"{base}/?token=le-vrai-jeton",
                                     f"http://127.0.0.1:{ailleurs.server_address[1]}"],
                                    capture_output=True, text=True, timeout=120)
        finally:
            ailleurs.shutdown()
            ailleurs.server_close()
        m = {x["scenario"]: x for x in (json.loads(l) for l in sortie.stdout.splitlines() if l.startswith("{"))}
        verifier("le navigateur a rendu ses mesures", sortie.returncode == 0 and len(m) == 4, sortie.stderr.strip()[-300:])
        p, r = m.get("premier", {}), m.get("rafraichi", {})
        i = m.get("injection", {})
        verifier("la page s'amorce sans que sa politique refuse rien", i.get("amorce") == [], str(i.get("amorce")))
        # `jauge.js` déclare des constantes : rechargé, il lève à l'exécution,
        # mais il est bien chargé — c'est ce que le témoin constate.
        verifier("un script injecté (en ligne, data:, blob:, gestionnaire, lien javascript:) ne s'exécute pas",
                 i.get("execute") == ["temoin"], str(i.get("execute")))
        refus = i.get("refus", [])
        verifier("… et le navigateur dit chaque refus, objet et adresse de base compris",
                 sum(x.startswith("script-src") for x in refus) == 5
                 and any(x.startswith("object-src") for x in refus) and any(x.startswith("base-uri") for x in refus)
                 and i.get("base", "").startswith(base), f"{refus} {i.get('base')}")
        e = m.get("envois", {})
        verifier("la page n'envoie rien à un autre serveur", recus == [], str(sorted(recus)))
        # Un refus par voie ; un cadre se dit par son origine seule, sans chemin.
        dits = sorted({(x.split()[0], x.split()[1].partition("//")[2].partition("/")[2]) for x in e.get("refus", [])})
        verifier("… et le navigateur dit le refus de chacune des dix voies",
                 dits == [("connect-src", "balise"), ("connect-src", "fetch"), ("connect-src", "flux"),
                          ("connect-src", "prise"), ("form-action", "formulaire"), ("frame-src", ""),
                          ("img-src", "fond"), ("img-src", "image"), ("media-src", "son"),
                          ("style-src-elem", "style")], str(e.get("refus")))
        verifier("… et garde ses routes, ses images, le code QR (data:) et le son lu (blob:)",
                 e.get("route") == 200 and e.get("image") is True and e.get("qr") is True and e.get("gene") == [], str(e))
        verifier("ouverte avec le jeton, la page le retire de l'adresse et liste la conversation",
                 "token" not in p.get("adresse", "token") and p.get("conversations") == 1, str(p))
        verifier("rafraîchie, la page se recharge sans redemander le jeton",
                 r.get("conversations") == 1 and r.get("refus") == 0, str(r))
finally:
    srv.shutdown()
    srv.server_close()
    shutil.rmtree(coffre, ignore_errors=True)
    shutil.rmtree(donnees, ignore_errors=True)

sys.exit(1 if echecs else 0)
