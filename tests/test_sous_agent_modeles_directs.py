#!/usr/bin/env python3
"""2026-11-22 — proposer_sous_agent ouvert aux modèles directs.

Mesuré le même jour en service : une session sur une version `enregistre:`
(modèle direct) ne recevait jamais l'outil de l'interface —
`_ouvrir_mcp_direct` l'écartait exprès (« l'outil de l'interface sert les
agents ACP »), et le parent deepseek répondait honnêtement « cet outil
n'existe pas ici ». Décision de l'utilisateur : une version de modèle direct
qui coche `proposer-un-sous-agent` reçoit l'outil, et l'appel suit
**exactement** le même chemin que l'agent ACP.

Cette suite prouve, sur un faux modèle OpenAI-compatible (parent) et le faux
agent ACP (sous-agent, cf. test_silence_visible.py) :

  1. l'outil part au modèle direct, nom exact dans sa carte d'outils,
     schéma rempli des versions lançables (propositions figées au premier
     tour de la conversation) ; l'outil rend l'accusé, pas le compte rendu ;
  2. la carte validée aboutit et le compte rendu **revient au modèle**
     dans un tour de la même conversation ;
  3. la carte refusée revient aussi — un refus n'est pas un silence ;
  4. un tour délégué ne reçoit **jamais** l'outil, même si sa version le
     coche : un délégué ne délègue pas.

Usage : python3 tests/test_sous_agent_modeles_directs.py
"""

import contextlib
import http.client
import io
import json
import os
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, HTTPServer

# Le faux agent se pilote par ces variables : l'interface ne les transmet que listées.
os.environ.setdefault("OBSIA_UI_ENV_AGENTS", "FAKE_ACP_*")

RACINE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
ICI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, RACINE)

from obsia_ui import bac as _bac  # noqa: E402

# Comme test_silence_visible : les murs neutralisés, on juge la carte, pas
# bwrap. Aucune de ces suites ne prétend éprouver le bac.
_bac.commande = lambda cible, **clefs: list(cible)
_bac.epurer = (lambda env, supplement=None:
               {k: v for k, v in {**(env or {}), **(supplement or {})}.items()
                if not k.startswith("OBSIA_UI_")})

OUTIL = "proposer-un-sous-agent"
ECHECS = []
JOURNAL = io.StringIO()
CORPS = []  # tout ce que le faux modèle reçoit, dans l'ordre


def verifier(nom, condition, detail=""):
    marque = "OK " if condition else "ÉCHEC"
    print(f"[{marque}] {nom}" + (f" — {detail}" if detail and not condition else ""))
    if not condition:
        ECHECS.append(nom)
    return condition


class FauxModele(BaseHTTPRequestHandler):
    """Un serveur compatible OpenAI : appelle l'outil demandé (« Propose X »),
    cite le résultat reçu, et émet un bloc de délégation quand l'instruction
    contient « délègue » (cf. tests/fake_openai.py pour la forme du bloc)."""

    def do_GET(self):
        corps = json.dumps({"data": [{"id": "m"}]}).encode()
        self.send_response(200)
        self.send_header("Content-Length", str(len(corps)))
        self.end_headers()
        self.wfile.write(corps)

    def do_POST(self):
        corps = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        CORPS.append(corps)
        resultats = [m["content"] for m in corps["messages"] if m.get("role") == "tool"]
        demande = next((m["content"] for m in corps["messages"] if m.get("role") == "user"), "")
        deja_delegue = any((m.get("content") or "").startswith("Je confie")
                           for m in corps["messages"])
        if "délègue" in (demande or "").lower() and not resultats and not deja_delegue:
            bloc = ("Je confie ceci à l'aide.\n```delegation\n" + json.dumps({
                "agent": "aide", "fournisseur": "enregistre:loc", "modele": "m",
                "instruction": "sous-tâche déléguée"}, ensure_ascii=False) + "\n```")
            delta = {"content": bloc}
        elif corps.get("tools") and not resultats and demande.startswith("Propose "):
            delta = {"tool_calls": [{
                "index": 0, "id": "m1", "type": "function",
                "function": {"name": demande.split(" ", 1)[1],
                             "arguments": json.dumps(
                                 {"tache": "Fais le point du relevé.",
                                  "version": "lecteur"})}}]}
        elif resultats:
            delta = {"content": "Résultat : " + resultats[0]}
        elif demande.startswith("Propose "):
            delta = {"content": "Aucun outil, aucune proposition."}
        else:
            delta = {"content": "Résultat : rien"}
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.end_headers()
        self.wfile.write(f"data: {json.dumps({'choices': [{'delta': delta}]})}\n\n".encode())
        self.wfile.write(b"data: [DONE]\n\n")

    def log_message(self, *a):
        pass


def main():
    racine = tempfile.mkdtemp(prefix="obsia-direct-sous-agent-")
    coffre = os.path.join(racine, "coffre")
    donnees = os.path.join(racine, "donnees")
    binaires = os.path.join(racine, "bin")
    evenements = os.path.join(racine, "evenements.jsonl")
    journal = os.path.join(racine, "journal.jsonl")
    agents = os.path.join(coffre, "OBSIA", "IA", "agents")
    fiches = os.path.join(coffre, "OBSIA", "IA", "MCP")
    for d in (agents, fiches, donnees, binaires, os.path.join(coffre, "EN-VRAC")):
        os.makedirs(d, exist_ok=True)
    with open(os.path.join(coffre, "AGENTS.md"), "w", encoding="utf-8") as f:
        f.write("CONTRAT-AGENTS-DD\n")
    os.makedirs(os.path.join(coffre, "OBSIA", "IA", "system"), exist_ok=True)
    with open(os.path.join(coffre, "OBSIA", "IA", "system", "VAULT-CONTRACT.md"), "w",
              encoding="utf-8") as f:
        f.write("noyau de test\n")
    os.makedirs(os.path.join(coffre, "OBSIA", "scripts"), exist_ok=True)
    with open(os.path.join(coffre, "OBSIA", "scripts", "generer_prompt.py"), "w",
              encoding="utf-8") as f:
        f.write("import sys\n"
                "print('CONTRAT-POCHE-DD') if '--poche' in sys.argv else sys.exit(1)\n")
    # Le parent (assistant, modèle direct) coche l'outil de l'interface ; le
    # délégué (aide, modèle direct) le coche aussi — c'est le garde qui doit
    # parler, pas la version. Le sous-agent lis un : visionnaire, prudent.
    for nom, mcp in (("assistant", [OUTIL]), ("aide", [OUTIL]), ("visionnaire", [])):
        with open(os.path.join(agents, f"{nom}.md"), "w", encoding="utf-8") as f:
            f.write(f"---\nschema: 1\nkind: agent\nname: {nom}\ndescription: test\n"
                    f"skills: []\nread_only: false\nmcp:\n"
                    + "".join(f"  - {m}\n" for m in mcp) + "---\n\nAgent {nom}.\n")
    with open(os.path.join(fiches, f"{OUTIL}.md"), "w", encoding="utf-8") as f:
        f.write(f"---\nschema: 1\nkind: mcp\nname: {OUTIL}\ndescription: sous-agent\n"
                "transport: http\npermission: elevated\n---\n")
    # Le gabarit ne porte que l'entrée fictive de l'outil : la vraie adresse
    # vient de l'instance (clé propre à la conversation), pas d'ici — même
    # configuration que la production, où mcp.local.json ne le porte pas.
    with open(os.path.join(fiches, "mcp.example.json"), "w", encoding="utf-8") as f:
        json.dump({"mcpServers": {
            OUTIL: {"type": "http", "url": "http://127.0.0.1:8081/mcp",
                    "headers": {"Authorization": "Bearer ${OBSIA_UI_TOKEN}"}}}}, f)
    # Le faux pont opencode du sous-agent (cf. test_silence_visible.py).
    with open(os.path.join(binaires, "opencode"), "w", encoding="utf-8") as f:
        f.write(f"#!{sys.executable}\nimport os, sys\n"
                f"os.environ['FAKE_ACP_EVENEMENTS'] = {evenements!r}\n"
                f"os.environ['FAKE_ACP_JOURNAL'] = {journal!r}\n"
                f"os.environ['FAKE_ACP_JOURNAL_ENV'] = '1'\n"
                f"sys.path.insert(0, {ICI!r})\nimport fake_agent_acp\n"
                "fake_agent_acp.main()\n")
    os.chmod(os.path.join(binaires, "opencode"), 0o755)

    modele = HTTPServer(("127.0.0.1", 0), FauxModele)
    threading.Thread(target=modele.serve_forever, daemon=True).start()
    with open(os.path.join(donnees, "fournisseurs.json"), "w", encoding="utf-8") as f:
        json.dump({"fournisseurs": [
            {"id": "loc", "nom": "local",
             "adresse": f"http://127.0.0.1:{modele.server_address[1]}/v1"}]}, f)
    os.chmod(os.path.join(donnees, "fournisseurs.json"), 0o600)

    os.environ.update({
        "OBSIA_UI_TOKEN": "jeton-direct", "OBSIA_VAULT_PATH": coffre,
        "OBSIA_UI_HOST": "127.0.0.1", "OBSIA_UI_PORT": "0",
        "OBSIA_UI_DATA": donnees, "HOME": racine,
        "PATH": binaires + os.pathsep + "/usr/bin:/bin",
    })
    os.environ.pop("OBSIA_UI_OPENAI_API_KEY", None)
    for k in ("FAKE_ACP_APPEL", "FAKE_ACP_SANS_REPONSE", "FAKE_ACP_SOUS_OUTILS",
              "FAKE_ACP_LENT_APRES", "FAKE_ACP_REPONSE"):
        os.environ.pop(k, None)
    from obsia_ui import config, server, versions  # noqa: E402

    registre = versions.Registre(donnees)
    parent = registre.creer("parent direct", "assistant", "enregistre:loc", "m",
                            niveau="confiance", outils_harnais=True)
    registre.regler_mcp(parent["id"], [OUTIL])
    lecteur = registre.creer("lecteur", "visionnaire", "acp:opencode", "",
                             niveau="prudent", catalogue="sous-agent")
    registre.regler_mcp(lecteur["id"], [])
    aide_v = registre.creer("aide directe", "aide", "enregistre:loc", "m",
                            niveau="confiance", outils_harnais=True)
    registre.regler_mcp(aide_v["id"], [OUTIL])

    etat = {}

    def demarrer():
        with contextlib.redirect_stderr(JOURNAL):
            srv = server.construire_serveur(config.charger())
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        etat.update(srv=srv, port=srv.server_address[1])

    demarrer()

    def appel(methode, chemin, corps=None):
        conn = http.client.HTTPConnection("127.0.0.1", etat["port"], timeout=30)
        data = json.dumps(corps).encode() if corps is not None else None
        conn.request(methode, f"{chemin}?token=jeton-direct", body=data,
                     headers={"Content-Type": "application/json"} if data else {})
        r = conn.getresponse()
        brut = r.read().decode("utf-8", "replace")
        conn.close()
        return r.status, (json.loads(brut) if brut.startswith(("{", "[")) else {})

    def etat_de(sid):
        return appel("GET", f"/sessions/{sid}")[1]

    def dernier_tour(sid):
        tours = etat_de(sid).get("tours", [])
        return tours[-1] if tours else {}

    def attendre(sid, condition, essais=400):
        for _ in range(essais):
            t = dernier_tour(sid)
            if condition(t):
                return t
            time.sleep(0.05)
        return dernier_tour(sid)

    def carte(t):
        return t.get("sous_agent") or {}

    def carte_du(sid, ident):
        """La carte `ident`, dans quelque tour qu'elle vive."""
        for t in reversed(etat_de(sid).get("tours", [])):
            sa = t.get("sous_agent") or {}
            if sa.get("id") == ident:
                return sa
        return {}

    def lancer_tour(sid, texte):
        for _ in range(200):
            st, _ = appel("POST", f"/sessions/{sid}/tours", {"instruction": texte})
            if st != 409:
                return
            time.sleep(0.05)

    # ---------------------------------------------- 1. l'outil part au modèle
    _, s = appel("POST", "/sessions", {"version": parent["id"]})
    lancer_tour(s["id"], f"Propose {OUTIL}__proposer_sous_agent")
    for _ in range(300):  # le tour tourne en fil : le modèle vient à nous
        if CORPS:
            break
        time.sleep(0.05)
    demande1 = CORPS[0] if CORPS else {}
    outils1 = [o["function"]["name"] for o in (demande1.get("tools") or [])]
    verifier("le modèle direct reçoit l'outil de l'interface, avec ses outils natifs",
             outils1 == ["lire", "ecrire", "terminal", f"{OUTIL}__proposer_sous_agent"],
             f"{outils1}")
    outil1 = next((o for o in (demande1.get("tools") or [])
                   if o["function"]["name"] == f"{OUTIL}__proposer_sous_agent"), {})
    schema = outil1["function"].get("parameters") or {}
    verifier("le schéma de la version énumère les lançables (figées au premier tour)",
             "lecteur" in json.dumps(schema), json.dumps(schema)[:200])
    # L'outil n'est déclaré par aucune classe (fiche « posée par
    # l'interface ») : sa demande se pose même en Confiance — c'est la même
    # porte qu'un agent ACP traverse, la personne tranche.
    t = attendre(s["id"], lambda t: (t.get("permission") or {}).get("statut") == "en_attente",
                 essais=600)
    appel("POST", f"/sessions/{s['id']}/permission",
          {"id": t["permission"]["id"], "accepte": True})
    t = attendre(s["id"], lambda t: carte(t).get("statut") == "proposee", essais=600)
    verifier("l'appel du modèle crée la carte « proposee »",
             carte(t).get("statut") == "proposee", carte(t).get("statut"))
    t1 = attendre(s["id"], lambda t: t.get("termine"), essais=600)
    verifier("l'outil rend l'accusé à l'appel, pas le compte rendu",
             "proposition posée" in (t1.get("reponse") or ""), t1.get("reponse"))
    # Même sémantique temporelle que l'ACP (relecture du lead, 2026-11-22) :
    # l'appel ne bloque pas sur la décision — le tour se termine pendant que
    # la carte attend la sienne. Personne ne tient la boucle du harnais.
    verifier("le tour direct se termine pendant que la carte attend sa décision",
             t1.get("termine") and carte_du(s["id"], carte(t).get("id")).get("statut") == "proposee",
             carte_du(s["id"], carte(t).get("id")).get("statut"))
    # La clé propre à la conversation ne sort jamais : ni dans l'avis des
    # outils envoyés (des noms d'outils, pas des URL), ni dans le journal.
    avis_texte = " ".join(str(a) for x in etat_de(s["id"]).get("tours", [])
                          for a in (x.get("avis") or []))
    verifier("aucun avis ne porte l'adresse ou la clé de conversation de l'outil",
             "mcp-interface/" not in avis_texte, avis_texte[:200])
    verifier("le journal du serveur ne les porte pas non plus",
             "mcp-interface/" not in JOURNAL.getvalue(), "")

    # ------------------------------ 2. validée : le compte rendu au modèle
    os.environ["FAKE_ACP_APPEL"] = json.dumps(
        {"tache": "Fais le point du relevé.", "chemins": [], "version": "lecteur"},
        ensure_ascii=False)
    appel("POST", f"/sessions/{s['id']}/sous-agent/{carte(t).get('id')}",
          {"decision": "valider"})
    for _ in range(600):
        fin = carte_du(s["id"], carte(t).get("id"))
        if fin.get("statut") == "termine":
            break
        time.sleep(0.05)
    verifier("la carte validée aboutit (sous-agent lancé selon son niveau)",
             fin.get("statut") == "termine",
             json.dumps(fin, ensure_ascii=False)[:400])
    rendu = (fin.get("compte_rendu") or "").strip()
    verifier("le compte rendu est là, non vide", bool(rendu), fin.get("compte_rendu"))
    for _ in range(600):  # le réveil tourne à son tour : le modèle relit
        if rendu and rendu in json.dumps(CORPS, ensure_ascii=False):
            break
        time.sleep(0.05)
    verifier("le compte rendu REVIENT au modèle direct, dans un tour de la conversation",
             bool(rendu) and rendu in json.dumps(CORPS, ensure_ascii=False),
             f"{len(CORPS)} corps reçus")

    # ------------------------------------------------- 3. refusée : aussi
    _, s2 = appel("POST", "/sessions", {"version": parent["id"]})
    lancer_tour(s2["id"], f"Propose {OUTIL}__proposer_sous_agent")
    t2 = attendre(s2["id"], lambda t: (t.get("permission") or {}).get("statut") == "en_attente",
                  essais=600)
    appel("POST", f"/sessions/{s2['id']}/permission",
          {"id": t2["permission"]["id"], "accepte": True})
    t2 = attendre(s2["id"], lambda t: carte(t).get("statut") == "proposee", essais=600)
    appel("POST", f"/sessions/{s2['id']}/sous-agent/{carte(t2).get('id')}",
          {"decision": "refuser"})
    for _ in range(600):
        refusee = carte_du(s2["id"], carte(t2).get("id"))
        if refusee.get("statut") == "refusee":
            break
        time.sleep(0.05)
    verifier("la carte refusée se dit refusee, pas silencieuse",
             refusee.get("statut") == "refusee", refusee.get("statut"))
    refus = refusee.get("compte_rendu") or ""
    for _ in range(600):
        if refus and any(refus in str(m.get("content"))
                         for c in CORPS for m in c.get("messages", [])):
            break
        time.sleep(0.05)
    verifier("le modèle lit le refus, mot pour mot",
             bool(refus) and any(refus in str(m.get("content"))
                                 for c in CORPS for m in c.get("messages", [])),
             f"refus : {refus[:120]!r} ; {len(CORPS)} corps reçus")

    # -------------------------------- 4. un tour délégué ne reçoit rien
    # La version du délégué (« aide directe ») coche l'outil et la case
    # outils du harnais : c'est le garde qui doit parler, pas la version.
    _, s3 = appel("POST", "/sessions", {"version": parent["id"]})
    lancer_tour(s3["id"], "Délègue la suite à l'aide.")
    for _ in range(600):
        if any("sous-tâche déléguée" in str(m.get("content"))
               for c in CORPS for m in c.get("messages", [])):
            break
        time.sleep(0.05)
    outils_delegue = [o["function"]["name"] for c in CORPS
                      if any("sous-tâche déléguée" in str(m.get("content"))
                             for m in c.get("messages", []))
                      for o in (c.get("tools") or [])]
    verifier("le tour délégué a bien tourné (son modèle a été appelé)",
             bool(outils_delegue), f"{len(CORPS)} corps reçus")
    verifier("… il reçoit ses outils du harnais, jamais l'outil de délégation",
             f"{OUTIL}__proposer_sous_agent" not in outils_delegue, f"{outils_delegue}")

    print()
    if not ECHECS:
        print("l'outil de l'interface aux modèles directs : tout passe")


if __name__ == "__main__":
    main()
    sys.exit(1 if ECHECS else 0)
