#!/usr/bin/env python3
"""Le premier message à opencode part une fois ses outils visibles.

Le vrai opencode rend `session/new` un court instant avant de montrer au modèle les outils des
serveurs MCP, sans l'annoncer. Le faux pont d'ici fait pareil : il répond « vu » si le message
arrive après ce retard, « manqué » sinon.

Lancer : python3 tests/test_attente_opencode.py
"""
import os
import shutil
import sys
import tempfile
import threading
import time

ICI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(ICI))
from obsia_ui.providers.acp import AcpProvider  # noqa: E402

RETARD = 0.4
ECHECS = []
PONT = f"""#!{sys.executable}
import json, sys, time
ouverte = 0.0
for ligne in sys.stdin:
    m = json.loads(ligne)
    rendu = {{}}
    if m.get("method") == "session/new":
        ouverte = time.monotonic()
        rendu = {{"sessionId": "s1"}}
    elif m.get("method") == "session/prompt":
        ecart = time.monotonic() - ouverte
        open(sys.argv[0] + ".recus", "a").write("x")
        texte = ("vu" if ecart >= {RETARD} else "manqué") + f" {{ecart:.2f}}"
        print(json.dumps({{"jsonrpc": "2.0", "method": "session/update", "params": {{"sessionId": "s1", "update": {{
            "sessionUpdate": "agent_message_chunk", "content": {{"type": "text", "text": texte}}}}}}}}), flush=True)
        rendu = {{"stopReason": "end_turn"}}
    if "id" in m:
        print(json.dumps({{"jsonrpc": "2.0", "id": m["id"], "result": rendu}}), flush=True)
"""
SERVEUR = [{"name": "alpha", "command": "/bin/true", "args": [], "env": []}]


def verifier(nom, condition, detail=""):
    print(f"[{'OK ' if condition else 'ÉCHEC'}] {nom}" + (f" — {detail}" if detail and not condition else ""))
    if not condition:
        ECHECS.append(nom)


def main():
    dossier = tempfile.mkdtemp(prefix="obsia-attente-")
    avant = os.environ["PATH"]
    os.environ["PATH"] = dossier + os.pathsep + avant
    ouverts = []
    try:
        for nom in ("opencode", "vibe", "vibe-acp"):
            with open(os.path.join(dossier, nom), "w", encoding="utf-8") as f:
                f.write(PONT)
            os.chmod(os.path.join(dossier, nom), 0o755)

        def ouvrir(nom, serveurs):
            f = AcpProvider(nom, dossier_travail=dossier, serveurs_mcp=serveurs)
            f.persistante = True
            ouverts.append(f)
            return f

        def dire(f):
            debut = time.monotonic()
            texte = "".join(m.texte for m in f.repondre("", "bonjour") if m.texte)
            return texte, time.monotonic() - debut

        oc = ouvrir("opencode", SERVEUR)
        texte, _ = dire(oc)
        verifier("opencode voit les outils cochés dès le premier message", texte.startswith("vu"), texte)
        _, duree = dire(oc)
        verifier("le message suivant n'attend pas", duree < RETARD, duree)
        texte, _ = dire(ouvrir("opencode", []))
        verifier("sans outil coché, rien n'est attendu", texte.startswith("manqué"), texte)
        texte, _ = dire(ouvrir("vibe", SERVEUR))
        verifier("un autre agent n'attend pas", texte.startswith("manqué"), texte)

        recus = os.path.join(dossier, "opencode.recus")
        deja = os.path.getsize(recus)
        oc = ouvrir("opencode", SERVEUR)
        ouverture = threading.Event()
        attendre = oc._annulation.wait
        oc._annulation.wait = lambda d=None: (ouverture.set(), attendre(d))[1]
        fil = threading.Thread(target=dire, args=(oc,), daemon=True)
        fil.start()
        verifier("l'attente a commencé", ouverture.wait(10))
        debut = time.monotonic()
        oc.annuler()
        fil.join(5)
        duree = time.monotonic() - debut
        verifier("« Arrêter » pendant l'attente rend la main tout de suite", not fil.is_alive() and duree < 0.5, duree)
        verifier("… et le message ne part pas", os.path.getsize(recus) == deja)
        verifier("… la session reste ouverte pour le suivant", oc.vivant)
    finally:
        for f in ouverts:
            f.fermer()
        os.environ["PATH"] = avant
        shutil.rmtree(dossier, ignore_errors=True)
    print("Tout est vert." if not ECHECS else f"{len(ECHECS)} échec(s) : {ECHECS}")
    return 1 if ECHECS else 0


if __name__ == "__main__":
    sys.exit(main())
