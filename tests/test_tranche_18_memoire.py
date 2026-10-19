"""Phase 18, tranche MÉMOIRE — des fournisseurs directs utilisables (US-46).

Ce que cette suite prouve, avec de faux serveurs qui **enregistrent** ce qu'ils
reçoivent (on juge ce qui part, pas ce que le code croit envoyer) :

  1. **L'historique part** : au 3ᵉ tour, la requête porte le message système,
     puis les deux tours précédents (question, réponse) dans l'ordre, puis la
     nouvelle question — chez le fournisseur compatible OpenAI comme chez Ollama.
  2. **Le contexte OBSIA part, compact, et relu à chaque envoi** : le message
     système porte la fiche de l'agent, les règles du contrat (titres et
     premières phrases) et la liste de ses compétences sur une ligne chacune ;
     modifier une compétence dans le coffre change le message du tour suivant,
     sans redémarrer.
  3. **« Repartir à zéro » vide l'historique renvoyé.**
  4. **La jauge compte ce qui part** : message système réellement envoyé, plus
     les tours.
  5. **Le modèle par défaut est annoncé par le fournisseur**, jamais écrit dans
     le dépôt : sans modèle, la session prend le premier de `/models` (ou de
     `/api/tags`) ; sans modèle annoncé, la création est refusée en le disant.
  6. **Une erreur se lit** : un serveur injoignable donne « Le serveur de
     modèles ne répond pas sur … », sans exception brute ; et l'écran, dans un
     vrai Chromium, ne laisse pas de bloc de tâche vide.
  7. **Ollama ne reçoit `think` que si le modèle annonce savoir réfléchir**
     (`capabilities` de `/api/show`).

Usage : python3 tests/test_tranche_18_memoire.py
"""

import http.client
import json
import os
import shutil
import socket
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


class FauxServeur:
    """Un faux serveur de modèles qui retient chaque corps reçu."""

    def __init__(self, sorte, modeles, reflechissants=()):
        self.recus = []
        faux = self

        class Gestionnaire(BaseHTTPRequestHandler):
            def _json(self, objet):
                corps = json.dumps(objet).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(corps)))
                self.end_headers()
                self.wfile.write(corps)

            def do_GET(self):
                if sorte == "openai" and self.path.endswith("/models"):
                    return self._json({"data": [{"id": m} for m in modeles]})
                if sorte == "ollama" and self.path == "/api/tags":
                    return self._json({"models": [{"name": m} for m in modeles]})
                self.send_response(404)
                self.end_headers()

            def do_POST(self):
                corps = json.loads(self.rfile.read(int(self.headers.get("Content-Length", "0"))) or b"{}")
                if sorte == "ollama" and self.path == "/api/show":
                    capacites = ["completion"] + (["thinking"] if corps.get("model") in reflechissants else [])
                    return self._json({"capabilities": capacites})
                faux.recus.append(corps)
                rang = len(faux.recus)
                dernier_message = (corps.get("messages") or [{}])[-1].get("content", "")
                if dernier_message == "ÉCHOUE":
                    self.send_response(404)
                    self.end_headers()
                    return
                self.send_response(200)
                if sorte == "openai":
                    self.send_header("Content-Type", "text/event-stream")
                    self.end_headers()
                    morceau = {"choices": [{"delta": {"content": f"réponse {rang}"}}]}
                    self.wfile.write(f"data: {json.dumps(morceau)}\n\ndata: [DONE]\n\n".encode("utf-8"))
                else:
                    self.send_header("Content-Type", "application/x-ndjson")
                    self.end_headers()
                    self.wfile.write((json.dumps({"message": {"content": f"réponse {rang}"}, "done": False}) + "\n").encode())
                    self.wfile.write((json.dumps({"message": {"content": ""}, "done": True}) + "\n").encode())

            def log_message(self, *args):
                pass

        self.srv = ThreadingHTTPServer(("127.0.0.1", 0), Gestionnaire)
        self.port = self.srv.server_address[1]
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()

    def arreter(self):
        self.srv.shutdown()
        self.srv.server_close()


def port_ferme():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


def main():
    coffre = tempfile.mkdtemp(prefix="obsia-memoire-coffre-")
    donnees = tempfile.mkdtemp(prefix="obsia-memoire-donnees-")
    ia = os.path.join(coffre, "OBSIA", "IA")
    for d in ("agents", "skills", "system"):
        os.makedirs(os.path.join(ia, d), exist_ok=True)
    with open(os.path.join(ia, "agents", "assistant.md"), "w", encoding="utf-8") as f:
        f.write("---\nname: assistant\ndescription: un agent pour la suite\nread_only: true\nskills:\n"
                "  - recherche\n  - mermaid\n---\n\nTu es la fiche de l'assistant.\n")
    def ecrire_skill(nom, description):
        with open(os.path.join(ia, "skills", f"{nom}.md"), "w", encoding="utf-8") as f:
            f.write(f"---\nname: {nom}\ndescription: {description}\n---\n\nProcédure longue qui ne doit pas partir.\n")
    ecrire_skill("recherche", "Choisir où chercher avant de chercher.")
    os.makedirs(os.path.join(ia, "skills", "mermaid"), exist_ok=True)
    with open(os.path.join(ia, "skills", "mermaid", "mermaid.md"), "w", encoding="utf-8") as f:
        f.write("---\nname: mermaid\ndescription: Générer des diagrammes Mermaid.\n---\n\nCorps.\n")
    with open(os.path.join(ia, "system", "VAULT-CONTRACT.md"), "w", encoding="utf-8") as f:
        f.write("# Contrat du coffre\n\nPréambule.\n\n## 1. Vocabulaire\n\nUn agent décide. Le reste est détaillé.\n\n"
                "## 4. Exécution de code\n\n- Toute exécution se fait en sandbox, sans exception.\n- Suite.\n")

    openai = FauxServeur("openai", ["petit-modele", "gros-modele"])
    ollama = FauxServeur("ollama", ["sans-pensee", "avec-pensee"], reflechissants=("avec-pensee",))
    jeton = "jeton-memoire"
    os.environ.update({
        "OBSIA_UI_TOKEN": jeton, "OBSIA_VAULT_PATH": coffre, "OBSIA_UI_HOST": "127.0.0.1",
        "OBSIA_UI_PORT": "0", "OBSIA_UI_DATA": donnees,
        "OBSIA_UI_OPENAI_BASE_URL": f"http://127.0.0.1:{openai.port}/v1",
        "OBSIA_UI_OPENAI_API_KEY": "cle-factice",
        "OLLAMA_HOST": f"http://127.0.0.1:{ollama.port}",
    })
    from obsia_ui import config, server

    srv = server.construire_serveur(config.charger())
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    port = srv.server_address[1]

    def appel(methode, chemin, corps=None):
        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=15)
        donnees_ = json.dumps(corps).encode("utf-8") if corps is not None else None
        conn.request(methode, f"{chemin}?token={jeton}", body=donnees_,
                     headers={"Content-Type": "application/json"} if donnees_ else {})
        r = conn.getresponse()
        brut = r.read()
        conn.close()
        return r.status, (json.loads(brut) if brut else {})

    def tour(id_session, texte):
        avant = len(appel("GET", f"/sessions/{id_session}")[1].get("tours", []))
        appel("POST", f"/sessions/{id_session}/tours", {"instruction": texte})
        for _ in range(100):
            tours = appel("GET", f"/sessions/{id_session}")[1].get("tours", [])
            if len(tours) > avant and tours[-1].get("termine"):
                return tours[-1]
            time.sleep(0.05)
        return {}

    try:
        # -- 5. le modèle par défaut -------------------------------------------
        statut, s = appel("POST", "/sessions", {"agent": "assistant", "fournisseur": "openai_compat"})
        verifier("sans modèle, la session se crée sans attendre le serveur", statut == 201, str(statut))
        statut, so = appel("POST", "/sessions", {"agent": "assistant", "fournisseur": "ollama", "modele": ""})

        # -- 1, 2, 4. l'historique et le contexte --------------------------------
        sid = s["id"]
        tour(sid, "Première question")
        verifier("au premier tour, elle prend le premier modèle annoncé par /models, et le retient",
                 openai.recus[-1].get("model") == "petit-modele"
                 and appel("GET", f"/sessions/{sid}")[1].get("modele") == "petit-modele",
                 str(openai.recus[-1].get("model")))
        tour(sid, "Deuxième question")
        dernier = tour(sid, "Troisième question")
        verifier("le 3ᵉ tour a abouti", dernier.get("reponse") == "réponse 3", str(dernier))
        msgs = openai.recus[-1].get("messages", [])
        roles = [m["role"] for m in msgs]
        verifier("au 3ᵉ tour : système, puis les deux tours précédents, puis la question",
                 roles == ["system", "user", "assistant", "user", "assistant", "user"], str(roles))
        verifier("les tours précédents partent avec leur texte, dans l'ordre",
                 [m["content"] for m in msgs[1:]] == ["Première question", "réponse 1", "Deuxième question", "réponse 2", "Troisième question"],
                 str([m["content"] for m in msgs[1:]]))
        systeme = msgs[0]["content"] if msgs else ""
        verifier("le message système porte la fiche de l'agent", "Tu es la fiche de l'assistant." in systeme)
        verifier("il porte les règles du contrat, titre et première phrase",
                 "Vocabulaire" in systeme and "Un agent décide." in systeme and "sandbox" in systeme)
        verifier("il porte les compétences de l'agent, une ligne chacune",
                 "recherche — Choisir où chercher avant de chercher." in systeme
                 and "mermaid — Générer des diagrammes Mermaid." in systeme)
        verifier("le corps des compétences, lui, ne part pas", "Procédure longue" not in systeme)

        etat = appel("GET", f"/sessions/{sid}")[1]
        attendu = len(systeme) + sum(len(t["instruction"]) + len(t["reponse"]) for t in etat["tours"])
        verifier("la jauge compte le message système réellement envoyé, plus les tours",
                 etat["usage_contexte"]["caracteres"] == attendu, f"{etat['usage_contexte']} / attendu {attendu}")

        ecrire_skill("recherche", "Description changée dans le coffre.")
        tour(sid, "Quatrième question")
        systeme4 = openai.recus[-1]["messages"][0]["content"]
        verifier("modifier une compétence dans le coffre change le message du tour suivant, sans redémarrer",
                 "Description changée dans le coffre." in systeme4 and "Choisir où chercher" not in systeme4)

        # Un tour en échec ne repart pas (relecture de la PR #57) ; un 404 se
        # dit comme une réponse, pas comme un serveur absent.
        rate = tour(sid, "ÉCHOUE")
        verifier("un 404 du serveur se dit comme une réponse, pas « ne répond pas »",
                 "a répondu HTTP 404" in (rate.get("erreur") or "") and "ne répond pas" not in (rate.get("erreur") or ""),
                 rate.get("erreur", ""))
        tour(sid, "Après l'échec")
        contenus = [m["content"] for m in openai.recus[-1]["messages"]]
        verifier("un tour en échec ne repart pas dans l'historique", "ÉCHOUE" not in contenus, str(contenus[-3:]))

        # Une session ACP sans nom d'agent est refusée nettement.
        statut, rep = appel("POST", "/sessions", {"agent": "assistant", "fournisseur": "acp"})
        verifier("une session ACP sans nom d'agent est refusée en le disant (400)",
                 statut == 400 and "par son nom" in rep.get("erreur", ""), f"{statut} {rep}")

        # Le message système n'est pas recomposé quand rien n'a changé.
        from obsia_ui import memoire, vault as module_vault
        agent_lu = module_vault.lire_agent(coffre, "assistant")
        premier_message = memoire.prompt_systeme(coffre, agent_lu)
        appels = []
        compose = memoire._composer
        memoire._composer = lambda *a: appels.append(1) or compose(*a)
        try:
            memoire.prompt_systeme(coffre, agent_lu)
            verifier("sans changement dans le coffre, le message n'est pas recomposé", not appels)
            time.sleep(0.01)
            ecrire_skill("recherche", "Encore une description.")
            nouveau = memoire.prompt_systeme(coffre, agent_lu)
            verifier("une fiche modifiée fait recomposer le message", appels and "Encore une description." in nouveau)
        finally:
            memoire._composer = compose

        # -- 3. repartir à zéro ------------------------------------------------
        appel("POST", f"/sessions/{sid}/reinitialisation", {})
        tour(sid, "Après la remise à zéro")
        roles = [m["role"] for m in openai.recus[-1]["messages"]]
        verifier("« Repartir à zéro » vide l'historique renvoyé", roles == ["system", "user"], str(roles))

        # -- 1 et 7. Ollama ----------------------------------------------------
        sido = so["id"]
        tour(sido, "Ollama un")
        verifier("une session Ollama sans modèle prend le premier de /api/tags", ollama.recus[-1].get("model") == "sans-pensee",
                 str(ollama.recus[-1].get("model")))
        tour(sido, "Ollama deux")
        dernier_o = ollama.recus[-1]
        verifier("Ollama reçoit aussi l'historique",
                 [m["role"] for m in dernier_o.get("messages", [])] == ["system", "user", "assistant", "user"],
                 str([m["role"] for m in dernier_o.get("messages", [])]))
        verifier("un modèle Ollama qui ne sait pas réfléchir ne reçoit pas « think »", "think" not in dernier_o, str(dernier_o.keys()))
        _, sp = appel("POST", "/sessions", {"agent": "assistant", "fournisseur": "ollama", "modele": "avec-pensee"})
        tour(sp["id"], "Réfléchis")
        verifier("un modèle Ollama qui annonce « thinking » reçoit « think »", ollama.recus[-1].get("think") is True)

        # -- 6. erreurs lisibles -------------------------------------------------
        ferme = port_ferme()
        from obsia_ui import config as module_config
        import dataclasses
        cfg_mort = dataclasses.replace(module_config.charger(), openai_base_url=f"http://127.0.0.1:{ferme}/v1")
        srv_mort = server.construire_serveur(cfg_mort)
        threading.Thread(target=srv_mort.serve_forever, daemon=True).start()
        port_vivant, port = port, srv_mort.server_address[1]
        _, sans = appel("POST", "/sessions", {"agent": "assistant", "fournisseur": "openai_compat"})
        echec_sans = tour(sans["id"], "Quel modèle ?")
        verifier("sans modèle et sans serveur, le premier tour le dit lisiblement",
                 (echec_sans.get("erreur") or "").startswith("Le serveur de modèles ne répond pas"), echec_sans.get("erreur", ""))
        _, morte = appel("POST", "/sessions", {"agent": "assistant", "fournisseur": "openai_compat", "modele": "petit-modele"})
        echec = tour(morte["id"], "Personne ne répondra")
        verifier("un serveur injoignable donne « Le serveur de modèles ne répond pas sur … »",
                 (echec.get("erreur") or "").startswith(f"Le serveur de modèles ne répond pas sur http://127.0.0.1:{ferme}/v1"),
                 echec.get("erreur", ""))
        verifier("l'erreur ne recopie pas l'exception brute", "urlopen error" not in (echec.get("erreur") or ""))

        sortie = subprocess.run(
            ["node", os.path.join(RACINE, "tests", "fil_en_echec.mjs"), f"http://127.0.0.1:{port}/?token={jeton}", morte["id"]],
            capture_output=True, text=True, timeout=120,
        )
        mesure = next((json.loads(l) for l in sortie.stdout.splitlines() if l.startswith("{")), {})
        if verifier("le navigateur a rendu sa mesure", sortie.returncode == 0 and mesure, sortie.stderr.strip()[-300:]):
            verifier("l'écran montre l'erreur lisible", "Le serveur de modèles ne répond pas" in mesure.get("erreurs", ""), str(mesure))
            verifier("aucun bloc de tâche vide ne reste à l'écran", mesure.get("blocsVides") == 0, str(mesure))
        srv_mort.shutdown()
        srv_mort.server_close()
        port = port_vivant

        page = open(os.path.join(RACINE, "obsia_ui", "static", "app.html"), encoding="utf-8").read()
        source = open(os.path.join(RACINE, "obsia_ui", "server.py"), encoding="utf-8").read()
        verifier("aucun modèle n'est plus écrit en dur dans la page ni le serveur", "llama3" not in page and "llama3" not in source)
    finally:
        srv.shutdown()
        srv.server_close()
        openai.arreter()
        ollama.arreter()
        shutil.rmtree(coffre, ignore_errors=True)
        shutil.rmtree(donnees, ignore_errors=True)

    if ECHECS:
        print(f"\n{len(ECHECS)} échec(s).")
        sys.exit(1)
    print("\nTranche MÉMOIRE : tout est vert.")


if __name__ == "__main__":
    main()
