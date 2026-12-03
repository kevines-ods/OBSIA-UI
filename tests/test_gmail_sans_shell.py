"""Gmail ne se coche pas sur une version qui a un shell (2026-11-18).

La fiche `gmail` réserve le MCP à une session sans shell. Décision de
l'utilisateur : impossible sur une version directe qui coche « outils du
harnais », et sur toute version ACP (son harnais porte son propre terminal).
La liste vit en un seul endroit, `versions.RESERVES_SANS_SHELL`.

  1. La liste unique et son prédicat `a_un_shell`.
  2. À la coche : gmail refusé (400) sur une version ACP et sur une directe
     aux outils du harnais ; cochable sur une directe sans outils.
  3. À l'enregistrement : donner « outils du harnais » à une version qui
     porte gmail est refusé, rien n'est écrit.
  4. `GET /versions` : gmail grisé avec sa raison sur une version qui a un
     shell, cochable et marqué `reserve_sans_shell` sinon ; une version qui
     le portait (écrit à la main) le voit retiré, dit — jamais transmis.
  5. Le formulaire avant enregistrement : grisé pour un outil ACP.
  6. Un MCP coché mais à régler se dit dans `mcp_a_regler` (écran Agents).
  7. Le formulaire, dans Chromium : cocher « outils du harnais » grise gmail,
     cocher gmail grise la case ; sur un outil ACP, gmail est grisé.

Usage : python3 tests/test_gmail_sans_shell.py
"""

import contextlib
import io
import json
import os
import sys
import tempfile
import threading
import urllib.error
import urllib.request

RACINE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, RACINE)

ECHECS = []


def verifier(nom, condition, detail=""):
    marque = "OK " if condition else "ÉCHEC"
    print(f"[{marque}] {nom}" + (f" — {detail}" if detail and not condition else ""))
    if not condition:
        ECHECS.append(nom)
    return condition


def requete(methode, url, jeton, corps=None):
    data = json.dumps(corps).encode("utf-8") if corps is not None else None
    req = urllib.request.Request(
        url, data=data, method=methode,
        headers={"Authorization": f"Bearer {jeton}", "Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=5) as rep:
            return rep.status, json.loads(rep.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        return exc.code, json.loads(exc.read().decode("utf-8"))


AGENT_MD = """---
name: assistant
description: Agent de test.
read_only: true
mcp:
  - gmail
  - searxng
---

# assistant de test
"""


def main():
    racine = tempfile.mkdtemp(prefix="obsia-gmail-shell-")
    coffre = os.path.join(racine, "coffre")
    donnees = os.path.join(racine, "donnees")
    fiches = os.path.join(coffre, "OBSIA", "IA", "MCP")
    os.makedirs(os.path.join(coffre, "OBSIA", "IA", "agents"))
    os.makedirs(fiches)
    os.makedirs(donnees)
    with open(os.path.join(coffre, "OBSIA", "IA", "agents", "assistant.md"), "w", encoding="utf-8") as f:
        f.write(AGENT_MD)
    for nom in ("gmail", "searxng"):
        with open(os.path.join(fiches, f"{nom}.md"), "w", encoding="utf-8") as f:
            f.write(f"---\nkind: mcp\nname: {nom}\ndescription: {nom}.\ntransport: stdio\npermission: elevated\n---\n\n# {nom}\n")
    # searxng garde une valeur d'exemple : coché, il est « à régler ».
    with open(os.path.join(fiches, "mcp.example.json"), "w", encoding="utf-8") as f:
        json.dump({"mcpServers": {
            "gmail": {"type": "stdio", "command": "python3", "args": ["-m", "gmail"]},
            "searxng": {"type": "stdio", "command": "python3", "args": ["-m", "searxng"],
                        "env": {"SEARXNG_URL": "/chemin/absolu/hors-depot/searxng"}},
        }}, f)
    bin = os.path.join(racine, "bin")
    os.makedirs(bin)
    with open(os.path.join(bin, "opencode"), "w") as f:
        f.write("#!/bin/sh\n")
    os.chmod(os.path.join(bin, "opencode"), 0o755)

    # -- 1. la liste unique -------------------------------------------------
    from obsia_ui import versions as module_versions
    verifier("gmail est réservé sans shell, liste unique",
             module_versions.RESERVES_SANS_SHELL == ("gmail",), str(module_versions.RESERVES_SANS_SHELL))
    verifier("un pont ACP a un shell", module_versions.a_un_shell({"outil": "acp:claude"}))
    verifier("une directe aux outils du harnais a un shell",
             module_versions.a_un_shell({"outil": "openai_compat", "outils_harnais": True}))
    verifier("une directe sans outils n'a pas de shell",
             not module_versions.a_un_shell({"outil": "openai_compat", "outils_harnais": False}))

    avant = dict(os.environ)
    os.environ.update({
        "OBSIA_UI_TOKEN": "j", "OBSIA_VAULT_PATH": coffre, "OBSIA_UI_HOST": "127.0.0.1",
        "OBSIA_UI_PORT": "0", "OBSIA_UI_DATA": donnees, "HOME": racine,
        "PATH": bin + os.pathsep + os.environ.get("PATH", ""),
    })
    from obsia_ui import config, server
    try:
        with contextlib.redirect_stderr(io.StringIO()):
            srv = server.construire_serveur(config.charger())
    finally:
        os.environ.clear()
        os.environ.update(avant)
        # Le faux opencode reste trouvable pendant les requêtes : le serveur
        # relit les outils à chaque appel (agents_cli.detecter), et une machine
        # sans opencode installé refuserait « acp:opencode ».
        os.environ["PATH"] = bin + os.pathsep + avant.get("PATH", "")
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{srv.server_address[1]}"
    try:
        def creer(nom, outil, harnais=None):
            corps = {"nom": nom, "agent": "assistant", "outil": outil, "modele": "m",
                     "niveau": "prudent", "catalogue": "agent"}
            if harnais is not None:
                corps["outils_harnais"] = harnais
            st, v = requete("POST", f"{base}/versions", "j", corps)
            verifier(f"version « {nom} » créée", st == 201, f"HTTP {st} {v}")
            return v
        v_acp = creer("acp", "acp:opencode")
        v_shell = creer("direct-shell", "openai_compat", True)
        v_sans = creer("direct-sans", "openai_compat", False)

        # -- 2. à la coche ----------------------------------------------------
        for v, quoi in ((v_acp, "ACP"), (v_shell, "directe aux outils du harnais")):
            st, r = requete("POST", f"{base}/versions/{v['id']}/mcp", "j", {"mcp": ["gmail"]})
            verifier(f"cocher gmail sur une version {quoi} : refusé",
                     st == 400 and "sans shell" in r.get("erreur", ""), f"HTTP {st} {r}")
            st, r = requete("POST", f"{base}/versions/{v['id']}/mcp", "j", {"mcp": ["searxng"]})
            verifier(f"un autre MCP reste cochable sur la version {quoi}", st == 200, f"HTTP {st} {r}")
        st, r = requete("POST", f"{base}/versions/{v_sans['id']}/mcp", "j", {"mcp": ["gmail"]})
        verifier("gmail se coche sur une directe sans outils du harnais",
                 st == 200 and r.get("mcp") == ["gmail"], f"HTTP {st} {r}")

        # -- 3. à l'enregistrement --------------------------------------------
        st, r = requete("POST", f"{base}/versions/{v_sans['id']}/edition", "j", {
            "nom": "direct-sans", "agent": "assistant", "outil": "openai_compat", "modele": "m",
            "niveau": "prudent", "catalogue": "agent", "outils_harnais": True})
        verifier("donner les outils du harnais à une version qui porte gmail : refusé",
                 st == 400 and "Décochez-le" in r.get("erreur", ""), f"HTTP {st} {r}")
        st, r = requete("POST", f"{base}/versions/{v_sans['id']}/edition", "j", {
            "nom": "direct-sans", "agent": "assistant", "outil": "acp:opencode", "modele": "m",
            "niveau": "prudent", "catalogue": "agent"})
        verifier("la passer sur un pont ACP en gardant gmail : refusé",
                 st == 400 and "pont ACP" in r.get("erreur", ""), f"HTTP {st} {r}")

        # -- 4. la version servie ---------------------------------------------
        # Une version ACP qui portait gmail (écrite avant la règle).
        chemin = os.path.join(donnees, "versions.json")
        with open(chemin, encoding="utf-8") as f:
            brut = json.load(f)
        liste = brut if isinstance(brut, list) else brut.get("versions", brut)
        for v in liste:
            if v["id"] == v_acp["id"]:
                v["mcp"] = ["gmail", "searxng"]
        with open(chemin, "w", encoding="utf-8") as f:
            json.dump(brut, f)
        st, r = requete("GET", f"{base}/versions", "j")
        servies = {v["nom"]: v for v in (r if isinstance(r, list) else r.get("versions", []))}
        verifier("GET /versions répond", st == 200 and len(servies) == 3, f"HTTP {st}")
        gm = lambda v: next((m for m in v.get("mcp_proposes", []) if m["nom"] == "gmail"), {})
        for nom in ("acp", "direct-shell"):
            verifier(f"gmail grisé avec sa raison sur « {nom} »",
                     gm(servies[nom]).get("configurable") is False and "sans shell" in gm(servies[nom]).get("raison", ""),
                     str(gm(servies[nom])))
        verifier("gmail cochable et marqué réservé sur « direct-sans »",
                 gm(servies["direct-sans"]).get("configurable") is True
                 and gm(servies["direct-sans"]).get("reserve_sans_shell") is True, str(gm(servies["direct-sans"])))
        acp = servies["acp"]
        verifier("la version ACP qui portait gmail ne le porte plus",
                 "gmail" not in acp.get("mcp", []), str(acp.get("mcp")))
        verifier("et le dit, avec la raison",
                 any(d.get("nom") == "gmail" and "sans shell" in d.get("raison", "") for d in acp.get("mcp_disparus", [])),
                 str(acp.get("mcp_disparus")))

        # -- 5. le formulaire avant enregistrement ----------------------------
        st, r = requete("GET", f"{base}/versions/mcp?agent=assistant&outil=acp:opencode&catalogue=agent", "j")
        verifier("formulaire, outil ACP : gmail grisé", st == 200 and gm(r).get("configurable") is False, f"{st} {r}")
        st, r = requete("GET", f"{base}/versions/mcp?agent=assistant&outil=openai_compat&catalogue=agent", "j")
        verifier("formulaire, outil direct : gmail cochable, marqué réservé",
                 st == 200 and gm(r).get("configurable") is True and gm(r).get("reserve_sans_shell") is True, f"{st} {r}")

        # -- 6. à régler, dit à l'écran Agents --------------------------------
        regle = servies["direct-shell"].get("mcp_a_regler", [])
        verifier("un MCP coché mais à régler se dit dans mcp_a_regler",
                 any(d.get("nom") == "searxng" for d in regle), str(regle))

        # -- 7. le formulaire à l'écran ---------------------------------------
        import shutil
        import subprocess
        node = shutil.which("node")
        verifier("node est là (requis pour l'épreuve de page)", bool(node))
        if node:
            sortie = subprocess.run([node, os.path.join(RACINE, "tests", "gmail_sans_shell.mjs"), f"{base}/?token=j"],
                                    capture_output=True, text=True, timeout=240)
            m = {x["scenario"]: x for x in (json.loads(l) for l in sortie.stdout.splitlines() if l.startswith("{"))}
            verifier("le navigateur a rendu ses mesures", sortie.returncode == 0 and bool(m), sortie.stderr.strip()[-300:])
            d = m.get("depart", {})
            verifier("au départ, gmail et la case sont libres",
                     d.get("gmail") == {"coche": False, "grise": False} and d.get("harnais", {}).get("grise") is False, str(d))
            h = m.get("harnais-coche", {})
            verifier("cocher « outils du harnais » grise gmail", (h.get("gmail") or {}).get("grise") is True, str(h))
            h = m.get("harnais-decoche", {})
            verifier("la décocher libère gmail", (h.get("gmail") or {}).get("grise") is False, str(h))
            g = m.get("gmail-coche", {})
            verifier("cocher gmail grise « outils du harnais »",
                     (g.get("gmail") or {}).get("coche") is True and g.get("harnais", {}).get("grise") is True, str(g))
            a = m.get("acp", {})
            verifier("sur un outil ACP, gmail est grisé", (a.get("gmail") or {}).get("grise") is True, str(a))
    finally:
        srv.shutdown()

    print(f"\n{len(ECHECS)} échec(s)")
    sys.exit(1 if ECHECS else 0)


if __name__ == "__main__":
    issue = main()
    sys.exit(1 if ECHECS else (issue or 0))
