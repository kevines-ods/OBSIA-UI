#!/usr/bin/env python3
"""2026-11-18 — silence visible : un sous-agent clos sans texte se dit tel quel.

Mesuré (investigation du 15/11, reprise ce jour) : un sous-agent peut finir
son tour sans avoir appelé le moindre outil ni rendu de texte — le modèle
annonce puis clôt. La carte disait alors le générique
« (le sous-agent n'a rien rendu) », qui accuse le rendu, pas l'inaction :
la personne ne peut pas distinguer « rien tenté » de « outils appelés,
rien rendu ».

Cette suite prouve, sur un faux pont `opencode` qui joue le sous-agent
(scf. test_sous_agent_qui_ecrit.py, murs neutralisés pour juger la carte) :

  1. cas (a) — aucun outil appelé, aucun texte : la carte dit
     « aucune tentative : le sous-agent n'a appelé aucun outil » ;
  2. cas (b) — des outils appelés, aucun texte : la carte le dit
     autrement que (a) (les deux cas restent distincts) ;
  3. cas (c) — un compte rendu présent : inchangé, aucun des deux
     messages n'apparaît ;
  4. le statut de la carte reste « termine » dans les trois cas — le
     silence se dit, il ne change pas l'issue du tour.

Usage : python3 tests/test_silence_visible.py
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

# Le faux agent se pilote par ces variables : l'interface ne les transmet que listées.
os.environ.setdefault("OBSIA_UI_ENV_AGENTS", "FAKE_ACP_*")

RACINE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
ICI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, RACINE)

from obsia_ui import bac as _bac  # noqa: E402

_bac.commande = lambda cible, **clefs: list(cible)
_bac.epurer = (lambda env, supplement=None:
               {k: v for k, v in {**(env or {}), **(supplement or {})}.items()
                if not k.startswith("OBSIA_UI_")})

ECHECS = []
JOURNAL = io.StringIO()
OUTIL = "proposer-un-sous-agent"


def verifier(nom, condition, detail=""):
    marque = "OK " if condition else "ÉCHEC"
    print(f"[{marque}] {nom}" + (f" — {detail}" if detail and not condition else ""))
    if not condition:
        ECHECS.append(nom)
    return condition


def main():
    racine = tempfile.mkdtemp(prefix="obsia-silence-")
    coffre = os.path.join(racine, "coffre")
    donnees = os.path.join(racine, "donnees")
    binaires = os.path.join(racine, "bin")
    evenements = os.path.join(racine, "evenements.jsonl")
    journal = os.path.join(racine, "journal.jsonl")
    agents = os.path.join(coffre, "OBSIA", "IA", "agents")
    fiches = os.path.join(coffre, "OBSIA", "IA", "MCP")
    for d in (agents, fiches, donnees, binaires,
              os.path.join(coffre, "notes"), os.path.join(coffre, "EN-VRAC")):
        os.makedirs(d, exist_ok=True)
    with open(os.path.join(coffre, "AGENTS.md"), "w", encoding="utf-8") as f:
        f.write("CONTRAT-AGENTS-77\n")
    os.makedirs(os.path.join(coffre, "OBSIA", "scripts"), exist_ok=True)
    os.makedirs(os.path.join(coffre, "OBSIA", "IA", "system"), exist_ok=True)
    with open(os.path.join(coffre, "OBSIA", "IA", "system", "VAULT-CONTRACT.md"), "w",
              encoding="utf-8") as f:
        f.write("noyau de test\n")
    with open(os.path.join(coffre, "OBSIA", "scripts", "generer_prompt.py"), "w",
              encoding="utf-8") as f:
        f.write("import sys, os\nargs = sys.argv\n"
                "ok = '--poche' in args and '--racine' in args\n"
                "print('CONTRAT-POCHE-77') if ok else sys.exit(1)\n")
    with open(os.path.join(coffre, "notes", "a.md"), "w", encoding="utf-8") as f:
        f.write("note a\n")
    with open(os.path.join(agents, "assistant.md"), "w", encoding="utf-8") as f:
        f.write(f"---\nname: assistant\ndescription: assistant\nread_only: false\nmcp:\n"
                f"  - {OUTIL}\n  - alpha\n---\n\nFICHE-ASSISTANT-31.\n")
    with open(os.path.join(agents, "visionnaire.md"), "w", encoding="utf-8") as f:
        f.write("---\nname: visionnaire\ndescription: visionnaire\n"
                "read_only: false\nmcp:\n  - alpha\n---\n\nFICHE-VISIONNAIRE-42.\n")
    with open(os.path.join(fiches, f"{OUTIL}.md"), "w", encoding="utf-8") as f:
        f.write(f"---\nkind: mcp\nname: {OUTIL}\ndescription: sous-agent\n"
                "transport: http\npermission: elevated\n---\n")
    with open(os.path.join(fiches, "alpha.md"), "w", encoding="utf-8") as f:
        f.write("---\nkind: mcp\nname: alpha\ndescription: alpha\n"
                 "transport: stdio\npermission: normal\n---\n")
    with open(os.path.join(fiches, "mcp.example.json"), "w", encoding="utf-8") as f:
        json.dump({"mcpServers": {
            OUTIL: {"type": "http", "url": "http://127.0.0.1:8081/mcp",
                    "headers": {"Authorization": "Bearer ${OBSIA_UI_TOKEN}"}},
            "alpha": {"type": "stdio", "command": "python3", "args": []}}}, f)
    with open(os.path.join(binaires, "opencode"), "w", encoding="utf-8") as f:
        f.write(f"#!{sys.executable}\nimport os, sys\n"
                f"os.environ['FAKE_ACP_EVENEMENTS'] = {evenements!r}\n"
                f"os.environ['FAKE_ACP_JOURNAL'] = {journal!r}\n"
                "os.environ['FAKE_ACP_JOURNAL_ENV'] = '1'\n"
                f"sys.path.insert(0, {ICI!r})\nimport fake_agent_acp\n"
                "fake_agent_acp.main()\n")
    os.chmod(os.path.join(binaires, "opencode"), 0o755)

    os.environ.update({
        "OBSIA_UI_TOKEN": "jeton-silence", "OBSIA_VAULT_PATH": coffre,
        "OBSIA_UI_HOST": "127.0.0.1", "OBSIA_UI_PORT": "0",
        "OBSIA_UI_DATA": donnees, "HOME": racine,
        "PATH": binaires + os.pathsep + "/usr/bin:/bin",
    })
    from obsia_ui import config, server

    etat = {}

    def demarrer():
        with contextlib.redirect_stderr(JOURNAL):
            srv = server.construire_serveur(config.charger())
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        etat.update(srv=srv, port=srv.server_address[1])

    def appel(methode, chemin, corps=None):
        conn = http.client.HTTPConnection("127.0.0.1", etat["port"], timeout=30)
        data = json.dumps(corps).encode() if corps is not None else None
        conn.request(methode, f"{chemin}?token=jeton-silence", body=data,
                     headers={"Content-Type": "application/json"} if data else {})
        r = conn.getresponse()
        brut = r.read().decode("utf-8", "replace")
        conn.close()
        return r.status, (json.loads(brut) if brut.startswith(("{", "[")) else {})

    def dernier_tour(sid):
        tours = appel("GET", f"/sessions/{sid}")[1].get("tours", [])
        avec_carte = [t for t in tours if t.get("sous_agent")]
        return (avec_carte or tours)[-1] if tours else {}

    def attendre(sid, condition, essais=400):
        for _ in range(essais):
            t = dernier_tour(sid)
            if condition(t):
                return t
            time.sleep(0.05)
        return dernier_tour(sid)

    def lancer_tour(sid, texte="Fais appel à un sous-agent."):
        for _ in range(200):
            st, _ = appel("POST", f"/sessions/{sid}/tours", {"instruction": texte})
            if st != 409:
                return st
            time.sleep(0.05)
        return st

    def carte(t):
        return t.get("sous_agent") or {}

    def vider():
        for knobs in ("FAKE_ACP_APPEL", "FAKE_ACP_SOUS_OUTILS",
                      "FAKE_ACP_LENT_APRES"):
            os.environ.pop(knobs, None)

    def poser_appel(arguments):
        os.environ["FAKE_ACP_APPEL"] = json.dumps(arguments, ensure_ascii=False)

    def mener(sid, tache="Lis la note a et résume-la.", outils=""):
        """Jusqu'à la carte « termine », en retenant les `evenements` vus en
        cours : la publication finale ne les répète pas, c'est pendant que ça
        se voit (tranche B2)."""
        vider()
        if outils:
            os.environ["FAKE_ACP_SOUS_OUTILS"] = "1"
            # assez lent après ses événements pour que « en cours » soit vu
            os.environ["FAKE_ACP_LENT_APRES"] = "2"
        poser_appel({"tache": tache, "chemins": ["notes/a.md"], "version": "lecteur"})
        lancer_tour(sid)
        t = attendre(sid, lambda t: carte(t).get("statut") == "proposee")
        appel("POST", f"/sessions/{sid}/sous-agent/{carte(t).get('id')}",
              {"decision": "valider"})
        vus = []
        def suivre(x):
            vus.extend(e for e in carte(x).get("evenements") or []
                       if e.get("genre") == "outil" and e not in vus)
            return carte(x).get("statut") == "termine"
        fin = attendre(sid, suivre)
        fin = {**fin, "sous_agent": {**carte(fin), "evenements": vus}}
        return fin

    try:
        demarrer()
        _, v_app = appel("POST", "/versions", {
            "nom": "assistant (oc)", "agent": "assistant",
            "outil": "acp:opencode", "modele": ""})
        appel("POST", f"/versions/{v_app['id']}/mcp", {"mcp": [OUTIL, "alpha"]})
        appel("POST", "/versions", {
            "nom": "lecteur", "agent": "visionnaire", "outil": "acp:opencode",
            "modele": "", "catalogue": "sous-agent"})
        appel("POST", "/versions/lecteur/mcp", {"mcp": ["alpha"]})
        _, s = appel("POST", "/sessions", {"version": v_app["id"]})

        # --- (a) aucun outil, aucun texte : le silence se dit comme tel
        os.environ["FAKE_ACP_SANS_REPONSE"] = "1"
        t = mener(s["id"])
        verifier("(a) la carte reste « termine » — le silence n'est pas un échec",
                 carte(t).get("statut") == "termine", carte(t).get("statut"))
        verifier("(a) aucun tool_call n'a été publié sur la carte",
                 not [e for e in carte(t).get("evenements") or []
                      if e.get("genre") == "outil"],
                 str(carte(t).get("evenements"))[:120])
        verifier("(a) la carte dit l'inaction, pas le générique",
                 carte(t).get("compte_rendu", "").strip().lower().startswith(
                     "aucune tentative")
                 and "aucun outil" in carte(t).get("compte_rendu", "").lower(),
                 carte(t).get("compte_rendu")[:120])
        verifier("(a) le générique « n'a rien rendu » a disparu",
                 "n'a rien rendu" not in carte(t).get("compte_rendu", ""),
                 carte(t).get("compte_rendu")[:120])

        # --- (b) des outils appelés, aucun texte : distinct de (a)
        os.environ["FAKE_ACP_SANS_REPONSE"] = "1"
        t_outils = mener(s["id"], outils=True)
        verifier("(b) la carte reste « termine »", carte(t_outils).get("statut") == "termine",
                 carte(t_outils).get("statut"))
        verifier("(b) le tool_call du sous-agent a bien été publié",
                 [e for e in carte(t_outils).get("evenements") or []
                  if e.get("genre") == "outil"],
                 str(carte(t_outils).get("evenements"))[:120])
        verifier("(b) la carte le dit autrement que (a)",
                 carte(t_outils).get("compte_rendu", "").strip().lower() != ""
                 and "outils" in carte(t_outils).get("compte_rendu", "").lower()
                 and not carte(t_outils).get("compte_rendu", "").lower().startswith("aucune tentative"),
                 carte(t_outils).get("compte_rendu")[:120])

        # --- (c) un compte rendu présent : rien ne change
        vider()
        os.environ.pop("FAKE_ACP_SANS_REPONSE", None)
        t_normal = mener(s["id"])
        verifier("(c) la carte reste « termine »", carte(t_normal).get("statut") == "termine",
                 carte(t_normal).get("statut"))
        verifier("(c) le compte rendu est là, tel quel — ni silence ni inaction",
                 "faux agent" in (carte(t_normal).get("compte_rendu") or "")
                 and "aucune tentative" not in carte(t_normal).get("compte_rendu", "")
                 and "n'a rien rendu" not in carte(t_normal).get("compte_rendu", ""),
                 carte(t_normal).get("compte_rendu")[:120])

        # --- le compte rendu du silence revient à l'agent comme une donnée
        tours = appel("GET", f"/sessions/{s['id']}")[1].get("tours", [])
        dernier = tours[-1]
        verifier("le silence du sous-agent revient à l'agent dans un tour suivant",
                 any("aucune tentative" in (t.get("instruction") or "")
                     for t in tours),
                 (dernier.get("instruction") or "")[:100])
    finally:
        etat["srv"].shutdown()
        etat["srv"].server_close()

    print()
    if not ECHECS:
        print("le silence visible : tout passe")
    return 1 if ECHECS else 0


if __name__ == "__main__":
    issue = main()
    sys.exit(1 if ECHECS else (issue or 0))
