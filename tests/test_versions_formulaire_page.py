"""Retour du 2026-11-14 — le formulaire des versions d'agent, mesuré dans un
vrai Chromium.

  0. Un clic sur une version affiche son formulaire **tout de suite**, sans
     attendre la sonde des modèles de l'outil (ralentie à 3 s) ; rouvrir la
     version ne resonde pas l'outil.
  1. À la création, les MCP que l'agent déclare sont proposés, sans avoir à
     enregistrer la version d'abord.
  2. Changer d'agent recharge la liste des MCP.
  3. Les MCP cochés à la création partent avec « Créer la version ».
  4. Le menu « Version par défaut » n'est plus rogné par son tiroir, et son
     bouton dit la version choisie.

Usage : python3 tests/test_versions_formulaire_page.py
"""

import contextlib
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading

RACINE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
ICI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, RACINE)
sys.path.insert(0, ICI)

ECHECS = []


def verifier(nom, condition, detail=""):
    print(f"[{'OK ' if condition else 'ÉCHEC'}] {nom}" + (f" — {detail}" if detail else ""))
    if not condition:
        ECHECS.append(nom)
    return condition


def ecrire_agent(coffre, nom, mcp):
    lignes = "".join(f"  - {m}\n" for m in mcp)
    bloc = f"mcp:\n{lignes}" if mcp else "mcp: []\n"
    with open(os.path.join(coffre, "OBSIA", "IA", "agents", f"{nom}.md"), "w", encoding="utf-8") as f:
        f.write(f"---\nname: {nom}\ndescription: l'agent {nom}\nread_only: true\n{bloc}---\n\nBonjour.\n")


def fabriquer(racine):
    coffre = os.path.join(racine, "coffre")
    fiches = os.path.join(coffre, "OBSIA", "IA", "MCP")
    binaires = os.path.join(racine, "bin")
    for d in (os.path.join(coffre, "OBSIA", "IA", "agents"), fiches, binaires,
              os.path.join(racine, "donnees"), os.path.join(racine, "maison")):
        os.makedirs(d, exist_ok=True)
    ecrire_agent(coffre, "assistant", ["alpha", "beta"])
    ecrire_agent(coffre, "contradicteur", [])
    for nom in ("alpha", "beta"):
        with open(os.path.join(fiches, f"{nom}.md"), "w", encoding="utf-8") as f:
            f.write(f"---\nkind: mcp\nname: {nom}\ndescription: Le serveur {nom}.\ntransport: stdio\npermission: normal\n---\n\n# {nom}\n")
    with open(os.path.join(fiches, "mcp.example.json"), "w", encoding="utf-8") as f:
        json.dump({"mcpServers": {n: {"type": "stdio", "command": "python3", "args": ["-m", n]}
                                  for n in ("alpha", "beta")}}, f)
    # Un faux pont opencode : il suffit qu'il soit pilotable pour être proposé.
    chemin = os.path.join(binaires, "opencode")
    with open(chemin, "w", encoding="utf-8") as f:
        f.write(f"#!{sys.executable}\nimport sys\nsys.path.insert(0, {ICI!r})\n"
                "import fake_agent_acp\nfake_agent_acp.main()\n")
    os.chmod(chemin, 0o755)
    return coffre, binaires


def derouler(node, racine):
    coffre, binaires = fabriquer(racine)
    avant = dict(os.environ)
    os.environ.update({
        "OBSIA_UI_TOKEN": "j", "OBSIA_VAULT_PATH": coffre, "OBSIA_UI_HOST": "127.0.0.1",
        "OBSIA_UI_PORT": "0", "OBSIA_UI_DATA": os.path.join(racine, "donnees"),
        "PATH": binaires + os.pathsep + os.environ.get("PATH", "/usr/bin:/bin"),
        "HOME": os.path.join(racine, "maison"),
    })
    from obsia_ui import config, server
    try:
        with contextlib.redirect_stderr(io.StringIO()):
            srv = server.construire_serveur(config.charger())
        fil = threading.Thread(target=srv.serve_forever, daemon=True)
        fil.start()
        base = f"http://127.0.0.1:{srv.server_address[1]}"
        try:
            sortie = subprocess.run([node, os.path.join(ICI, "versions_formulaire.mjs"), f"{base}/?token=j"],
                                    capture_output=True, text=True, timeout=240)
        finally:
            srv.shutdown()
            srv.server_close()
            fil.join(timeout=5)
    finally:
        os.environ.clear()
        os.environ.update(avant)
    vu = {}
    for ligne in sortie.stdout.splitlines():
        with contextlib.suppress(ValueError):
            o = json.loads(ligne)
            vu[o.get("scenario")] = o
    return vu, sortie


def main():
    node = shutil.which("node")
    racine = tempfile.mkdtemp(prefix="obsia-versions-formulaire-")
    try:
        if not verifier("node est disponible pour l'épreuve de la page", bool(node)):
            return
        vu, sortie = derouler(node, racine)
        if sortie.returncode != 0 or "fin" not in vu:
            print(sortie.stdout[-3000:])
            print(sortie.stderr[-3000:])
        verifier("la page s'est déroulée jusqu'au bout", sortie.returncode == 0 and "fin" in vu,
                 f"returncode={sortie.returncode}")
        pc = vu.get("premier-clic", {})
        verifier("0. le formulaire s'affiche au premier clic, avant la fin de la sonde",
                 pc.get("visible") is True and pc.get("nom") == "assistant (api)", f"{pc}")
        ro = vu.get("reouverture", {})
        verifier("0. rouvrir la version ne resonde pas l'outil",
                 ro.get("visible") is True and ro.get("sondesAvant") == ro.get("sondesApres"), f"{ro}")
        cr = vu.get("creation", {})
        verifier("1. à la création, les MCP de l'agent sont proposés",
                 cr.get("blocVisible") is True and [c["nom"] for c in cr.get("cases", [])] == ["alpha", "beta"]
                 and all(c["actif"] and not c["coche"] for c in cr.get("cases", [])), f"{cr}")
        aa = vu.get("autre-agent", {})
        verifier("2. changer d'agent recharge la liste des MCP",
                 aa.get("cases") == [] and "ne déclare aucun MCP" in aa.get("texte", ""), f"{aa}")
        creee = {v["nom"]: v for v in vu.get("creee", {}).get("versions", [])}
        verifier("3. les MCP cochés à la création partent avec la version",
                 creee.get("assistant (oc)", {}).get("mcp") == ["alpha"], f"{creee}")
        pm = vu.get("panne-mcp", {}).get("versions")
        verifier("3b. un envoi des MCP raté puis repris ne crée pas de doublon",
                 pm == [{"nom": "assistant (panne)", "mcp": ["beta"]}], f"{pm}")
        df = vu.get("defaut", {})
        verifier("4. les entrées du menu « Version par défaut » sont atteignables",
                 len(df.get("entrees", [])) >= 2 and all(e["atteignable"] for e in df.get("entrees", [])), f"{df}")
        verifier("4. le bouton dit la version choisie",
                 "assistant (api)" in (df.get("bouton") or ""), f"{df.get('bouton')!r}")
    finally:
        shutil.rmtree(racine, ignore_errors=True)
        print(f"\n{len(ECHECS)} échec(s)" if ECHECS else "\nTout est vert.")


if __name__ == "__main__":
    main()
    sys.exit(1 if ECHECS else 0)
