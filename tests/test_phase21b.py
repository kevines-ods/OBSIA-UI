"""Phase 21, tranche B — l'effort de réflexion d'une version (US-58).

Trois niveaux, faible / normal / élevé, « normal » au départ. **Normal
n'envoie rien** : c'est le défaut du fournisseur, et le comportement d'avant
la phase reste intact. Ce que cette suite prouve, sur ce qui part réellement :

  1. Ollama : « faible » envoie sans `think`, « normal » et « élevé » avec —
     « élevé » est **dit** identique à « normal » au panneau.
  2. API compatibles OpenAI : « faible » envoie `reasoning_effort: low`,
     « élevé » `high`, « normal » rien (schéma officiel `ReasoningEffort`).
  3. ACP : l'option de catégorie `thought_level` est demandée par
     `session/set_config_option` avec **son** `configId` et `low` / `high` ;
     « normal » ne demande rien.
  4. Le panneau sait ce qu'un agent expose par la dernière ouverture de
     session pour le couple (agent, modèle) : « inconnu » avant, grisé quand
     l'option manque — un autre modèle du même agent a son propre état.
  5. Un niveau impossible est refusé au réglage ; le choix survit à un
     redémarrage ; rien n'est écrit dans le coffre.
  6. La page, dans un vrai Chromium (`phase21b.mjs`) : le choix d'effort,
     ses niveaux inactifs avec leur raison, l'enregistrement au changement.

Usage : python3 tests/test_phase21b.py
"""

import contextlib
import hashlib
import http.client
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, HTTPServer

RACINE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
ICI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, RACINE)

ECHECS = []
JOURNAL = io.StringIO()


def verifier(nom, condition, detail=""):
    marque = "OK " if condition else "ÉCHEC"
    print(f"[{marque}] {nom}" + (f" — {detail}" if detail and not condition else ""))
    if not condition:
        ECHECS.append(nom)
    return condition


class Capteur(BaseHTTPRequestHandler):
    """Un faux Ollama et un faux service compatible OpenAI à la fois : il
    garde le corps de chaque requête de conversation, et répond le minimum."""

    corps = []

    def log_message(self, *a):
        pass

    def do_POST(self):
        brut = self.rfile.read(int(self.headers.get("Content-Length", "0")))
        if self.path == "/api/show":
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(json.dumps({"capabilities": ["completion", "thinking"]}).encode())
            return
        Capteur.corps.append(json.loads(brut or b"{}"))
        if self.path == "/api/chat":
            self.send_response(200)
            self.send_header("Content-Type", "application/x-ndjson")
            self.end_headers()
            self.wfile.write(json.dumps({"message": {"content": "ok"}, "done": True}).encode() + b"\n")
            return
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.end_headers()
        self.wfile.write(b'data: {"choices":[{"delta":{"content":"ok"}}]}\n\ndata: [DONE]\n\n')


def empreinte(dossier):
    h = hashlib.sha256()
    for racine, dossiers, fichiers in sorted(os.walk(dossier)):
        dossiers.sort()
        for nom in sorted(fichiers):
            chemin = os.path.join(racine, nom)
            h.update(os.path.relpath(chemin, dossier).encode())
            with open(chemin, "rb") as f:
                h.update(f.read())
    return h.hexdigest()


def main():
    from obsia_ui.providers.ollama import OllamaProvider
    from obsia_ui.providers.openai_compat import OpenAICompatProvider

    capteur = HTTPServer(("127.0.0.1", 0), Capteur)
    threading.Thread(target=capteur.serve_forever, daemon=True).start()
    adresse = f"http://127.0.0.1:{capteur.server_address[1]}"

    def envoye(fournisseur):
        Capteur.corps.clear()
        list(fournisseur.repondre("Tu es un test.", "Bonjour."))
        return Capteur.corps[-1] if Capteur.corps else {}

    # -- 1. Ollama ------------------------------------------------------------
    corps = {e: envoye(OllamaProvider(adresse, "m", effort=e)) for e in ("aucun", "faible", "normal", "eleve")}
    verifier("Ollama, aucun : la requête part sans `think`", "think" not in corps["aucun"] and corps["aucun"], f"{corps['aucun']}")
    verifier("Ollama, normal : `think` comme avant la phase", corps["normal"].get("think") is True, f"{corps['normal']}")
    verifier("Ollama, faible et élevé : la même requête que normal",
             corps["eleve"] == corps["normal"] == corps["faible"], f"{corps['faible']} {corps['eleve']}")

    # -- 2. API compatibles OpenAI ---------------------------------------------
    corps = {e: envoye(OpenAICompatProvider(adresse + "/v1", "cle", "m", effort=e)) for e in ("aucun", "faible", "normal", "eleve")}
    verifier("OpenAI, aucun : reasoning_effort none — sur llama.cpp, la réflexion coupée",
             corps["aucun"].get("reasoning_effort") == "none", f"{corps['aucun']}")
    verifier("OpenAI, faible : reasoning_effort low", corps["faible"].get("reasoning_effort") == "low", f"{corps['faible']}")
    verifier("OpenAI, normal : rien n'est envoyé", "reasoning_effort" not in corps["normal"] and corps["normal"], f"{corps['normal']}")
    verifier("OpenAI, élevé : reasoning_effort high", corps["eleve"].get("reasoning_effort") == "high", f"{corps['eleve']}")
    capteur.shutdown()
    capteur.server_close()

    # -- le serveur, sur un faux pont ACP --------------------------------------
    racine = tempfile.mkdtemp(prefix="obsia-21b-")
    coffre = os.path.join(racine, "coffre")
    donnees = os.path.join(racine, "donnees")
    binaires = os.path.join(racine, "bin")
    journal = os.path.join(binaires, "journal-opencode")
    for d in (os.path.join(coffre, "OBSIA", "IA", "agents"), donnees, binaires):
        os.makedirs(d, exist_ok=True)
    with open(os.path.join(coffre, "OBSIA", "IA", "agents", "assistant.md"), "w", encoding="utf-8") as f:
        f.write("---\nname: assistant\ndescription: l'agent assistant\nread_only: true\nmcp: []\n---\n\nBonjour.\n")
    with open(os.path.join(binaires, "opencode"), "w", encoding="utf-8") as f:
        f.write(
            f"#!{sys.executable}\nimport os, sys\n"
            "os.environ['FAKE_ACP_MODELES'] = 'oc/a,oc/b'\n"
            "os.environ['FAKE_ACP_EFFORTS'] = 'low,medium,high'\n"
            "os.environ['FAKE_ACP_SANS_EFFORT_POUR'] = 'oc/b'\n"
            f"os.environ['FAKE_ACP_JOURNAL'] = {journal!r}\n"
            f"sys.path.insert(0, {ICI!r})\nimport fake_agent_acp\nfake_agent_acp.main()\n"
        )
    os.chmod(os.path.join(binaires, "opencode"), 0o755)

    os.environ.update({
        "OBSIA_UI_TOKEN": "j", "OBSIA_VAULT_PATH": coffre, "OBSIA_UI_HOST": "127.0.0.1",
        "OBSIA_UI_PORT": "0", "OBSIA_UI_DATA": donnees,
        "PATH": binaires + os.pathsep + "/usr/bin:/bin", "HOME": racine,
    })
    from obsia_ui import config, server

    etat = {}

    def demarrer():
        with contextlib.redirect_stderr(JOURNAL):
            srv = server.construire_serveur(config.charger())
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        etat.update(srv=srv, port=srv.server_address[1])

    def arreter():
        etat["srv"].shutdown()
        etat["srv"].server_close()

    def appel(methode, chemin, corps=None):
        conn = http.client.HTTPConnection("127.0.0.1", etat["port"], timeout=30)
        data = json.dumps(corps).encode() if corps is not None else None
        conn.request(methode, f"{chemin}?token=j", body=data,
                     headers={"Content-Type": "application/json"} if data else {})
        r = conn.getresponse()
        brut = r.read().decode("utf-8", "replace")
        conn.close()
        return r.status, (json.loads(brut) if brut.startswith(("{", "[")) else {})

    def tour(sid):
        with contextlib.suppress(FileNotFoundError):
            os.unlink(journal)
        avant = len(appel("GET", f"/sessions/{sid}")[1].get("tours", []))
        appel("POST", f"/sessions/{sid}/tours", {"instruction": "Bonjour."})
        for _ in range(400):
            tours = appel("GET", f"/sessions/{sid}")[1].get("tours", [])
            if len(tours) > avant and tours[-1].get("termine"):
                return tours[-1]
            time.sleep(0.05)
        return {}

    def efforts_demandes():
        try:
            with open(journal, encoding="utf-8") as f:
                lignes = [json.loads(l) for l in f if l.strip()]
        except FileNotFoundError:
            return []
        return [l["set_config_option"]["value"] for l in lignes
                if "set_config_option" in l and l["set_config_option"].get("configId") == "effort"]

    def version(vid):
        return next((v for v in appel("GET", "/versions")[1].get("versions", []) if v["id"] == vid), {})

    try:
        demarrer()
        empreinte_avant = empreinte(coffre)
        _, va = appel("POST", "/versions", {"nom": "assistant (a)", "agent": "assistant", "outil": "acp:opencode", "modele": "oc/a"})
        _, vb = appel("POST", "/versions", {"nom": "assistant (b)", "agent": "assistant", "outil": "acp:opencode", "modele": "oc/b"})
        _, vo = appel("POST", "/versions", {"nom": "assistant (ollama)", "agent": "assistant", "outil": "ollama", "modele": "m"})
        _, vc = appel("POST", "/versions", {"nom": "assistant (compat)", "agent": "assistant", "outil": "openai_compat", "modele": "m"})

        # -- 4. avant toute session : inconnu -----------------------------------
        a = version(va["id"])
        niveaux = a.get("effort_niveaux", {})
        verifier("une version neuve est à l'effort normal", a.get("effort") == "normal", f"{a.get('effort')}")
        verifier("avant toute session, faible et élevé sont inactifs : « inconnu tant qu'aucune session »",
                 niveaux.get("faible", {}).get("possible") is False and "aucune session" in niveaux.get("faible", {}).get("raison", "")
                 and niveaux.get("normal", {}).get("possible") is True, f"{niveaux}")
        s, r = appel("POST", f"/versions/{va['id']}/effort", {"effort": "faible"})
        verifier("régler un niveau encore inconnu est refusé", s == 400 and r.get("erreur"), f"{s} {r}")

        # -- 3. normal ne demande rien -----------------------------------------
        _, sa = appel("POST", "/sessions", {"version": va["id"]})
        t = tour(sa["id"])
        verifier("à l'effort normal, aucun effort n'est demandé au pont",
                 t.get("termine") and efforts_demandes() == [], f"{efforts_demandes()} {t.get('erreur')}")
        niveaux = version(va["id"]).get("effort_niveaux", {})
        verifier("après une session, le panneau sait que l'agent expose low et high pour ce modèle",
                 niveaux.get("faible", {}).get("possible") is True and niveaux.get("eleve", {}).get("possible") is True, f"{niveaux}")
        verifier("et qu'il n'expose pas `none` : « aucun » grisé, avec sa raison",
                 niveaux.get("aucun", {}).get("possible") is False and "n'expose" in niveaux.get("aucun", {}).get("raison", ""), f"{niveaux}")

        s, r = appel("POST", f"/versions/{va['id']}/effort", {"effort": "faible"})
        verifier("régler faible répond 200", s == 200 and r.get("effort") == "faible", f"{s} {r}")
        tour(sa["id"])
        verifier("faible : `session/set_config_option` part avec l'id de l'option et `low`",
                 efforts_demandes() == ["low"], f"{efforts_demandes()}")
        appel("POST", f"/versions/{va['id']}/effort", {"effort": "eleve"})
        tour(sa["id"])
        verifier("élevé : `high`", efforts_demandes() == ["high"], f"{efforts_demandes()}")

        # -- 4. un autre modèle du même agent ---------------------------------
        _, sb = appel("POST", "/sessions", {"version": vb["id"]})
        tour(sb["id"])
        niveaux = version(vb["id"]).get("effort_niveaux", {})
        verifier("sur un modèle qui n'expose pas l'effort, faible et élevé sont grisés et disent pourquoi",
                 niveaux.get("faible", {}).get("possible") is False and "n'expose" in niveaux.get("faible", {}).get("raison", ""), f"{niveaux}")
        verifier("l'autre modèle du même agent garde son propre état",
                 version(va["id"]).get("effort_niveaux", {}).get("eleve", {}).get("possible") is True)

        # -- 1, 2. les fournisseurs directs au panneau ------------------------
        o = version(vo["id"]).get("effort_niveaux", {})
        verifier("Ollama : aucun possible, faible et élevé dits identiques à normal",
                 o.get("aucun", {}).get("possible") is True
                 and "identique" in o.get("eleve", {}).get("raison", "") and "identique" in o.get("faible", {}).get("raison", ""), f"{o}")
        c = version(vc["id"]).get("effort_niveaux", {})
        verifier("API compatible OpenAI : les quatre niveaux sont possibles, et faible/élevé disent leur limite sur llama.cpp",
                 all(c.get(n, {}).get("possible") for n in ("aucun", "faible", "normal", "eleve"))
                 and "llama.cpp" in c.get("faible", {}).get("raison", ""), f"{c}")

        # -- 5. refus, persistance, coffre -----------------------------------
        s, r = appel("POST", f"/versions/{vo['id']}/effort", {"effort": "extreme"})
        verifier("un niveau inconnu est refusé", s == 400, f"{s} {r}")
        appel("POST", f"/versions/{vc['id']}/effort", {"effort": "aucun"})
        arreter()
        demarrer()
        verifier("le choix survit à un redémarrage",
                 version(vc["id"]).get("effort") == "aucun" and version(va["id"]).get("effort") == "eleve")
        verifier("ce que l'agent expose survit aussi à un redémarrage",
                 version(va["id"]).get("effort_niveaux", {}).get("faible", {}).get("possible") is True)

        # -- 6. la page -------------------------------------------------------
        node = shutil.which("node", path="/usr/bin:/usr/local/bin")
        if verifier("node est disponible pour l'épreuve de la page", bool(node)):
            sortie = subprocess.run(
                [node, os.path.join(ICI, "phase21b.mjs"), f"http://127.0.0.1:{etat['port']}/?token=j", va["id"], vb["id"]],
                capture_output=True, text=True, timeout=180,
                env={**os.environ, "PATH": os.pathsep.join(["/usr/bin", "/usr/local/bin", binaires])},
            )
            vu = {}
            for ligne in sortie.stdout.splitlines():
                with contextlib.suppress(ValueError):
                    objet = json.loads(ligne)
                    vu[objet.get("scenario")] = objet
            verifier("la page s'est déroulée jusqu'au bout", sortie.returncode == 0 and "fin" in vu, sortie.stderr[-500:])
            choix = vu.get("agents", {})
            verifier("le choix d'effort montre la valeur enregistrée",
                     (choix.get("a") or {}).get("valeur") == "eleve", f"{choix.get('a')}")
            b = {o["valeur"]: o for o in (choix.get("b") or {}).get("options", [])}
            verifier("un niveau impossible est inactif, avec sa raison",
                     b.get("faible", {}).get("inactif") is True and "n'expose" in b.get("faible", {}).get("titre", "")
                     and b.get("normal", {}).get("inactif") is False, f"{b}")
            verifier("changer le choix à l'écran l'enregistre",
                     vu.get("change", {}).get("valeur") == "faible" and version(va["id"]).get("effort") == "faible", f"{vu.get('change')}")

        verifier("rien n'a été écrit dans le coffre", empreinte(coffre) == empreinte_avant)
    finally:
        with contextlib.suppress(Exception):
            arreter()
        shutil.rmtree(racine, ignore_errors=True)

    print()
    if ECHECS:
        print(f"{len(ECHECS)} échec(s) :")
        for nom in ECHECS:
            print(f"  - {nom}")
        return 1
    print("Phase 21, tranche B : tout est vert.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
