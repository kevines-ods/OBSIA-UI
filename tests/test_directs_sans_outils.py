"""Les fournisseurs directs n'ont pas d'outils, et le disent (phase 18).

Constat de l'aller-retour réel sur la VM : un modèle local (lfm2.5), à qui l'on
décrit les compétences de l'agent, a « appelé » un outil imaginaire
(`write_note`) au lieu de répondre, et l'écran a affiché le marqueur brut
`<|tool_call_start|>…`. Un fournisseur direct ne peut que parler.

Ce que cette suite prouve :

  1. Le message système d'un fournisseur direct **commence** par la consigne :
     pas d'outils, répondre en texte, en français.
  2. Un appel d'outil dans la réponse — marqueurs LFM `<|tool_call_start|>…`,
     balises `<tool_call>…</tool_call>` — est remplacé par une phrase lisible qui
     **nomme l'outil**, et le texte autour est gardé.
  3. Une réponse sans appel d'outil est rendue **à l'identique**.
  4. De bout en bout : un faux serveur qui « appelle » `write_note` donne un tour
     dont la réponse enregistrée ne contient plus aucun marqueur.

Usage : python3 tests/test_directs_sans_outils.py
"""

import http.client
import json
import os
import shutil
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


LFM = "Je note.<|tool_call_start|>[write_note(title='giraffe', content='Mot retenu : giraffe')]<|tool_call_end|> C'est fait."
QWEN = 'Voilà <tool_call>\n{"name": "lire_fichier", "arguments": {"chemin": "a.md"}}\n</tool_call>'


def main():
    from obsia_ui import memoire, vault

    agent = vault.Agent(nom="assistant", description="d", read_only=True, skills=[], corps="Fiche.")
    coffre = tempfile.mkdtemp(prefix="obsia-sans-outils-")
    systeme = memoire.prompt_systeme(coffre, agent)
    verifier("le message système commence par la consigne « pas d'outils, en français »",
             systeme.startswith(memoire.CONSIGNE_SANS_OUTILS) and "pas d'outils" in memoire.CONSIGNE_SANS_OUTILS
             and "français" in memoire.CONSIGNE_SANS_OUTILS, systeme[:160])

    rendu = memoire.neutraliser_appels_outils(LFM)
    verifier("un appel d'outil LFM est remplacé par une phrase qui nomme l'outil",
             "<|tool_call" not in rendu and "write_note" in rendu and "n'existe pas" in rendu, rendu)
    verifier("le texte autour de l'appel est gardé", rendu.startswith("Je note.") and rendu.endswith("C'est fait."), rendu)
    rendu = memoire.neutraliser_appels_outils(QWEN)
    verifier("une balise <tool_call> est remplacée aussi, avec le nom de l'outil",
             "<tool_call>" not in rendu and "lire_fichier" in rendu, rendu)
    propre = "Une réponse ordinaire, avec des <balises> et des [crochets](x)."
    verifier("une réponse sans appel d'outil est rendue à l'identique", memoire.neutraliser_appels_outils(propre) == propre)
    ouvert = memoire.neutraliser_appels_outils("Début <|tool_call_start|>[x(a=1)")
    verifier("un marqueur ouvert jamais refermé est neutralisé jusqu'à la fin, le texte d'avant gardé",
             "<|tool_call" not in ouvert and ouvert.startswith("Début") and "« x »" in ouvert, ouvert)
    # Relecture #235 : une faute de frappe (« natif ») recréerait en silence le
    # défaut du 2026-11-17 — elle doit lever.
    try:
        memoire.prompt_systeme(coffre, agent, outils="natif")
        leve = False
    except ValueError:
        leve = True
    verifier("une valeur d'outils inconnue lève au lieu de retomber sur « pas d'outils »", leve)
    verifier("la consigne ne contredit pas une fiche qui demande une autre langue",
             "sauf si ta fiche en demande une autre" in memoire.CONSIGNE_SANS_OUTILS)

    # -- de bout en bout ------------------------------------------------------
    donnees = tempfile.mkdtemp(prefix="obsia-sans-outils-donnees-")
    os.makedirs(os.path.join(coffre, "OBSIA", "IA", "agents"), exist_ok=True)
    with open(os.path.join(coffre, "OBSIA", "IA", "agents", "assistant.md"), "w", encoding="utf-8") as f:
        f.write("---\nname: assistant\ndescription: un agent\nread_only: true\n---\n\nBonjour.\n")

    reponses = {"morceaux": ("Je note.<|tool_call_start|>[write_", "note(title='g')]<|tool_call_end|>", " C'est fait.")}

    class Faux(BaseHTTPRequestHandler):
        def do_POST(self):
            self.rfile.read(int(self.headers["Content-Length"]))
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.end_headers()
            for morceau in reponses["morceaux"]:
                self.wfile.write(f"data: {json.dumps({'choices': [{'delta': {'content': morceau}}]})}\n\n".encode())
            self.wfile.write(b"data: [DONE]\n\n")

        def log_message(self, *a):
            pass

    faux = ThreadingHTTPServer(("127.0.0.1", 0), Faux)
    threading.Thread(target=faux.serve_forever, daemon=True).start()
    os.environ.update({
        "OBSIA_UI_TOKEN": "j", "OBSIA_VAULT_PATH": coffre, "OBSIA_UI_HOST": "127.0.0.1", "OBSIA_UI_PORT": "0",
        "OBSIA_UI_DATA": donnees, "OBSIA_UI_OPENAI_BASE_URL": f"http://127.0.0.1:{faux.server_address[1]}/v1",
        "OBSIA_UI_OPENAI_API_KEY": "cle-factice-longue",
    })
    os.environ.pop("OBSIA_UI_MODELE_PAR_DEFAUT", None)
    from obsia_ui import config, server

    srv = server.construire_serveur(config.charger())
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    port = srv.server_address[1]

    def appel(methode, chemin, corps=None):
        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=15)
        data = json.dumps(corps).encode() if corps is not None else None
        conn.request(methode, f"{chemin}?token=j", body=data, headers={"Content-Type": "application/json"} if data else {})
        r = conn.getresponse()
        brut = r.read()
        conn.close()
        return json.loads(brut) if brut else {}

    try:
        s = appel("POST", "/sessions", {"agent": "assistant", "fournisseur": "openai_compat", "modele": "m"})
        appel("POST", f"/sessions/{s['id']}/tours", {"instruction": "Retiens girafe"})
        tour = {}
        for _ in range(100):
            tours = appel("GET", f"/sessions/{s['id']}").get("tours", [])
            if tours and tours[-1].get("termine"):
                tour = tours[-1]
                break
            time.sleep(0.05)
        verifier("de bout en bout, la réponse enregistrée ne contient plus de marqueur d'outil",
                 "<|tool_call" not in tour.get("reponse", "") and "write_note" in tour.get("reponse", ""), str(tour.get("reponse")))

        def dernier(attendus):
            for _ in range(100):
                tours = appel("GET", f"/sessions/{s['id']}").get("tours", [])
                if len(tours) >= attendus and tours[-1].get("termine"):
                    return tours
                time.sleep(0.05)
            return []

        # Un bloc de délégation glissé DANS un faux appel d'outil ne part pas.
        bloc = '```delegation\n{"agent": "assistant", "fournisseur": "openai_compat", "modele": "m", "instruction": "fantome"}\n```'
        reponses["morceaux"] = ("Je délègue <|tool_call_start|>\n" + bloc + "\n", "<|tool_call_end|> voilà.")
        appel("POST", f"/sessions/{s['id']}/tours", {"instruction": "Délègue"})
        tours = dernier(2)
        time.sleep(0.5)
        tours = appel("GET", f"/sessions/{s['id']}").get("tours", [])
        verifier("une délégation cachée dans un faux appel d'outil ne lance aucun tour",
                 len(tours) == 2 and not any(t.get("instruction") == "fantome" for t in tours), str([t.get("instruction") for t in tours]))

        # Un agent ACP a de vrais outils : sa réponse n'est pas touchée.
        from obsia_ui.providers.base import Morceau
        # Le fournisseur se construit dans le paquet `gestionnaire` : c'est son
        # module qu'on remplace, pas `server` qui ne fait plus que le réexporter.
        from obsia_ui.gestionnaire import commun

        class FauxAcp:
            # Phase 23 : la réserve garde le fournisseur d'une conversation.
            persistante = False
            vivant = True

            def fermer(self):
                pass

            def repondre(self, prompt_systeme, instruction, historique=None):
                yield Morceau(type="reponse", texte="<|tool_call_start|>[vrai_outil()]<|tool_call_end|>")

        origine = commun._construire_fournisseur
        commun._construire_fournisseur = lambda *a, **k: FauxAcp()
        try:
            sa = appel("POST", "/sessions", {"agent": "assistant", "fournisseur": "acp", "modele": "claude"})
            appel("POST", f"/sessions/{sa['id']}/tours", {"instruction": "Agis"})
            tour_acp = {}
            for _ in range(100):
                t_ = appel("GET", f"/sessions/{sa['id']}").get("tours", [])
                if t_ and t_[-1].get("termine"):
                    tour_acp = t_[-1]
                    break
                time.sleep(0.05)
        finally:
            commun._construire_fournisseur = origine
        verifier("un agent ACP (de vrais outils) n'est pas nettoyé", "<|tool_call_start|>" in (tour_acp.get("reponse") or ""), str(tour_acp))
    finally:
        srv.shutdown()
        srv.server_close()
        faux.shutdown()
        faux.server_close()
        shutil.rmtree(coffre, ignore_errors=True)
        shutil.rmtree(donnees, ignore_errors=True)

    if ECHECS:
        print(f"\n{len(ECHECS)} échec(s).")
        sys.exit(1)
    print("\nFournisseurs directs sans outils : tout est vert.")


if __name__ == "__main__":
    issue = main()
    # Un `return` tôt dans main() — un critère en échec avant le bilan — sortait
    # en code 0 alors qu'un [ÉCHEC] était affiché : la CI croyait la suite
    # verte. Le code de sortie suit donc la liste des échecs.
    sys.exit(1 if ECHECS else (issue or 0))
