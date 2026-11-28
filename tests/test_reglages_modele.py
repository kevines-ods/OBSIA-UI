"""Le délai d'attente du modèle et le modèle par défaut, réglables (phase 18).

Sur la VM, sans carte graphique, un modèle met plusieurs dizaines de secondes à
se charger à sa première activation : le délai figé à 10 s faisait échouer
chaque premier envoi, et « le premier modèle annoncé » était le plus lourd.

Ce que cette suite prouve :

  1. `OBSIA_UI_DELAI_MODELE` règle le **silence en cours de réponse** des deux
     fournisseurs directs — 45 s par défaut ; `OBSIA_UI_DELAI_DEMARRAGE` règle
     l'attente du **premier octet** — 180 s par défaut, pour laisser un
     chargement à froid (swap llama-swap) finir. Une valeur illisible, nulle ou
     infinie est refusée au démarrage, en la nommant.
  2. Le premier octet attend le délai de démarrage : un serveur qui répond sous
     lui donne sa réponse, au-delà l'erreur le dit ; le silence entre deux
     morceaux d'une réponse déjà commencée, lui, garde le délai de silence.
  3. `OBSIA_UI_MODELE_PAR_DEFAUT` est le modèle d'une session ouverte sans
     modèle — avant « le premier annoncé », qui reste le repli ; s'il n'est pas
     annoncé, le tour le dit en nommant les modèles annoncés, et la session ne
     le retient pas.

Usage : python3 tests/test_reglages_modele.py
"""

import http.client
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

RACINE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, RACINE)

ECHECS = []


def verifier(nom, condition, detail=""):
    marque = "OK " if condition else "ÉCHEC"
    print(f"[{marque}] {nom}" + (f" — {detail}" if detail else ""))
    if not condition:
        ECHECS.append(nom)
    return condition


def main():
    coffre = tempfile.mkdtemp(prefix="obsia-reglages-coffre-")
    donnees = tempfile.mkdtemp(prefix="obsia-reglages-donnees-")
    os.makedirs(os.path.join(coffre, "OBSIA", "IA", "agents"), exist_ok=True)
    with open(os.path.join(coffre, "OBSIA", "IA", "agents", "assistant.md"), "w", encoding="utf-8") as f:
        f.write("---\nname: assistant\ndescription: un agent\nread_only: true\n---\n\nBonjour.\n")
    recus = []
    lenteur = {"s": 0.0}

    class Lent(BaseHTTPRequestHandler):
        def do_GET(self):
            corps = json.dumps({"data": [{"id": "gros-modele"}, {"id": "lfm2.5"}]}).encode()
            self.send_response(200)
            self.send_header("Content-Length", str(len(corps)))
            self.end_headers()
            self.wfile.write(corps)

        def do_POST(self):
            try:
                self._repondre()
            except (BrokenPipeError, ConnectionResetError):
                pass  # le client a renoncé après son délai : c'est ce qu'on éprouve

        def _repondre(self):
            recus.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
            time.sleep(lenteur["s"])
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.end_headers()
            self.wfile.write(b'data: {"choices":[{"delta":{"content":"arrive"}}]}\n\n')
            self.wfile.flush()
            time.sleep(lenteur.get("silence", 0.0))
            self.wfile.write(b'data: {"choices":[{"delta":{"content":" encore"}}]}\n\ndata: [DONE]\n\n')

        def log_message(self, *a):
            pass

    faux = ThreadingHTTPServer(("127.0.0.1", 0), Lent)
    threading.Thread(target=faux.serve_forever, daemon=True).start()
    base_env = {
        "OBSIA_UI_TOKEN": "j", "OBSIA_VAULT_PATH": coffre, "OBSIA_UI_HOST": "127.0.0.1", "OBSIA_UI_PORT": "0",
        "OBSIA_UI_DATA": donnees, "OBSIA_UI_OPENAI_BASE_URL": f"http://127.0.0.1:{faux.server_address[1]}/v1",
        "OBSIA_UI_OPENAI_API_KEY": "cle-factice",
    }
    os.environ.update(base_env)
    for v in ("OBSIA_UI_DELAI_MODELE", "OBSIA_UI_DELAI_DEMARRAGE", "OBSIA_UI_MODELE_PAR_DEFAUT"):
        os.environ.pop(v, None)
    from obsia_ui import config, server
    # Le fournisseur se construit dans le paquet `gestionnaire` : `server` ne le
    # réexporte plus (un alias y serait un point d'injection trompeur).
    from obsia_ui.gestionnaire import commun

    try:
        # -- 1. les délais ------------------------------------------------------
        cfg = config.charger()
        verifier("sans réglage, le délai de silence vaut 45 s", cfg.delai_modele == 45.0, str(cfg.delai_modele))
        verifier("sans réglage, le délai de démarrage vaut 180 s", cfg.delai_demarrage == 180.0, str(cfg.delai_demarrage))
        for nom in ("openai_compat",):
            f = commun._construire_fournisseur(cfg, nom, "m")
            verifier(f"{nom} reçoit le délai de silence réglé", f.delai_connexion == 45.0, str(f.delai_connexion))
            verifier(f"{nom} reçoit le délai de démarrage réglé", f.delai_demarrage == 180.0, str(f.delai_demarrage))
        for variable in ("OBSIA_UI_DELAI_MODELE", "OBSIA_UI_DELAI_DEMARRAGE"):
            for mauvais in ("abc", "0", "-3", "nan", "inf"):
                r = subprocess.run([sys.executable, "-c", "from obsia_ui import config; config.charger()"],
                                   cwd=RACINE, env={**os.environ, variable: mauvais}, capture_output=True, text=True)
                verifier(f"un délai illisible ou nul ({variable}={mauvais!r}) est refusé au démarrage, en le nommant",
                         r.returncode != 0 and variable in r.stderr, r.stderr.strip()[-120:])
        r = subprocess.run([sys.executable, "-c", "from obsia_ui import config; config.charger()"],
                           cwd=RACINE, env={**os.environ, "OBSIA_UI_DELAI_DEMARRAGE": "30"}, capture_output=True, text=True)
        verifier("un délai de démarrage plus court que le délai de silence est refusé, en le nommant",
                 r.returncode != 0 and "OBSIA_UI_DELAI_DEMARRAGE" in r.stderr and "OBSIA_UI_DELAI_MODELE" in r.stderr,
                 r.stderr.strip()[-140:])

        # -- 2 et 3. un serveur lent, et le modèle par défaut ----------------------
        os.environ["OBSIA_UI_DELAI_MODELE"] = "4"
        os.environ["OBSIA_UI_DELAI_DEMARRAGE"] = "6"
        os.environ["OBSIA_UI_MODELE_PAR_DEFAUT"] = "lfm2.5"
        cfg = config.charger()
        verifier("OBSIA_UI_DELAI_MODELE est lu", cfg.delai_modele == 4.0)
        verifier("OBSIA_UI_DELAI_DEMARRAGE est lu", cfg.delai_demarrage == 6.0)
        verifier("OBSIA_UI_MODELE_PAR_DEFAUT est lu", cfg.modele_par_defaut == "lfm2.5")
        srv = server.construire_serveur(cfg)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        port = srv.server_address[1]

        def appel(methode, chemin, corps=None):
            conn = http.client.HTTPConnection("127.0.0.1", port, timeout=20)
            data = json.dumps(corps).encode() if corps is not None else None
            conn.request(methode, f"{chemin}?token=j", body=data, headers={"Content-Type": "application/json"} if data else {})
            r = conn.getresponse()
            brut = r.read()
            conn.close()
            return r.status, (json.loads(brut) if brut else {})

        _, s = appel("POST", "/sessions", {"agent": "assistant", "fournisseur": "openai_compat"})

        def dernier_tour(attendus):
            for _ in range(300):
                tours = appel("GET", f"/sessions/{s['id']}")[1].get("tours", [])
                if len(tours) == attendus and tours[-1].get("termine"):
                    return tours[-1]
                time.sleep(0.05)
            return {}

        lenteur["s"] = 2.5
        appel("POST", f"/sessions/{s['id']}/tours", {"instruction": "Bonjour"})
        tour = dernier_tour(1)
        verifier("un serveur qui répond en 2,5 s, sous les deux délais, donne sa réponse",
                 tour.get("reponse") == "arrive encore" and not tour.get("erreur"), str(tour))
        verifier("sans modèle, la session part sur OBSIA_UI_MODELE_PAR_DEFAUT, pas sur le premier annoncé",
                 recus and recus[-1].get("model") == "lfm2.5", str(recus[-1].get("model") if recus else None))

        # Un premier octet plus long que le délai de silence (4 s) mais sous le
        # délai de démarrage (6 s) : c'est le chargement à froid (swap
        # llama-swap) — il ne doit plus échouer.
        lenteur["s"] = 5.0
        appel("POST", f"/sessions/{s['id']}/tours", {"instruction": "Chargement à froid"})
        froid = dernier_tour(2)
        verifier("un premier octet au-delà du délai de silence mais sous le délai de démarrage donne sa réponse",
                 froid.get("reponse") == "arrive encore" and not froid.get("erreur"), str(froid))

        # Au-delà du délai de démarrage, le premier octet est dit muet.
        lenteur["s"] = 8.0
        appel("POST", f"/sessions/{s['id']}/tours", {"instruction": "Démarrage trop lent"})
        muet = dernier_tour(3)
        verifier("au-delà du délai de démarrage, l'erreur le dit lisiblement",
                 "pas de réponse dans le délai" in (muet.get("erreur") or ""), muet.get("erreur", ""))

        lenteur["s"], lenteur["silence"] = 0.0, 6.0
        appel("POST", f"/sessions/{s['id']}/tours", {"instruction": "Silence au milieu"})
        coupe = dernier_tour(4)
        verifier("un silence entre deux morceaux, au-delà du délai, est dit aussi",
                 coupe.get("reponse") == "arrive" and "s'est tu au milieu de sa réponse" in (coupe.get("erreur") or ""), str(coupe))
        lenteur["silence"] = 0.0
        srv.shutdown()
        srv.server_close()

        os.environ["OBSIA_UI_MODELE_PAR_DEFAUT"] = "lfm2-5"
        srv = server.construire_serveur(config.charger())
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        port = srv.server_address[1]
        _, s = appel("POST", "/sessions", {"agent": "assistant", "fournisseur": "openai_compat"})
        appel("POST", f"/sessions/{s['id']}/tours", {"instruction": "Bonjour"})
        faux_defaut = dernier_tour(1)
        verifier("un modèle par défaut que le serveur n'annonce pas est dit, avec les modèles annoncés",
                 "lfm2-5" in (faux_defaut.get("erreur") or "") and "lfm2.5" in (faux_defaut.get("erreur") or ""),
                 faux_defaut.get("erreur", ""))
        verifier("et la session ne le retient pas", appel("GET", f"/sessions/{s['id']}")[1].get("modele") == "")
        srv.shutdown()
        srv.server_close()
    finally:
        faux.shutdown()
        faux.server_close()
        shutil.rmtree(coffre, ignore_errors=True)
        shutil.rmtree(donnees, ignore_errors=True)

    if ECHECS:
        print(f"\n{len(ECHECS)} échec(s).")
        sys.exit(1)
    print("\nRéglages du modèle : tout est vert.")


if __name__ == "__main__":
    issue = main()
    # Un `return` tôt dans main() — un critère en échec avant le bilan — sortait
    # en code 0 alors qu'un [ÉCHEC] était affiché : la CI croyait la suite
    # verte. Le code de sortie suit donc la liste des échecs.
    sys.exit(1 if ECHECS else (issue or 0))
