"""Phase 21, tranche A — les MCP par version (US-56, US-57, US-59).

Une version d'agent porte **ses** MCP, choisis parmi ceux que son agent
déclare dans le coffre ; le module MCP ne fait plus que contrôler ; un fil
neuf s'ouvre sur la version par défaut. Ce que cette suite prouve, sur de faux
ponts ACP qui consignent ce qu'ils reçoivent :

  1. Une version propose une case par MCP **que son agent déclare**, aucune
     cochée au départ ; un agent qui n'en déclare aucun n'en propose aucun ;
     une version à fournisseur direct a ses cases **grisées avec leur raison**.
  2. Le refus a lieu **à la coche** : un MCP sans configuration (en nommant le
     fichier qui manque), un MCP non déclaré par l'agent, un MCP sur un
     fournisseur direct.
  3. Une session ouverte sur une version transmet **exactement** les MCP
     cochés ; une session sans version, une liste vide — même avec un ancien
     `mcp.json` qui en activait (il n'est plus lu).
  4. Un MCP coché qui **disparaît** — de son gabarit, de sa fiche, de la
     déclaration de l'agent — est dit sur la version, sa coche effacée, et ne
     revient pas quand il réapparaît ; la conversation ne casse pas.
  5. Le module MCP ne dit plus « actif » et n'active plus rien (410) ; il dit
     qu'un agent sans version n'a aucun MCP.
  6. La version par défaut ouvre un fil neuf, survit à un redémarrage ; sans
     elle, le fil neuf part sur `assistant`, sans version.
  7. Les MCP propres d'opencode, lus dans ses fichiers de configuration
     documentés, sont **coupés** au lancement (`OPENCODE_CONFIG_CONTENT`,
     entrée complète `enabled: false` — mesuré sur opencode 2.0.32, carnet de
     la phase) ; la version avertit des sources qu'on ne lit pas.
     Un serveur coché reste visible quand le réglage `tools` d'opencode le
     cache ; un refus posé par `permission` n'est jamais rouvert.
  8. Rien de tout cela n'écrit dans le coffre (critère 16).
  9. La page, dans un vrai Chromium (`phase21a.mjs`) : cases cochées et
     inactives, refus à la coche venu à l'écran, version par défaut, version
     dite dans l'invite du fil, module MCP sans bouton d'activation.

Usage : python3 tests/test_mcp_par_version.py
"""

import contextlib
import hashlib
import http.client
import io
import json
import os
import shutil
import sys
import tempfile
import threading
import time

# Le faux agent se pilote par ces variables : l'interface ne les transmet que listées.
os.environ.setdefault("OBSIA_UI_ENV_AGENTS", "FAKE_ACP_*")

RACINE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
ICI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, RACINE)

from obsia_ui import mcp_propres  # noqa: E402

DE_L_INTERFACE = "lancer-et-reveiller"  # servi par l'interface, joint d'office à chaque tour
ECHECS = []
JOURNAL = io.StringIO()


def verifier(nom, condition, detail=""):
    marque = "OK " if condition else "ÉCHEC"
    print(f"[{marque}] {nom}" + (f" — {detail}" if detail and not condition else ""))
    if not condition:
        ECHECS.append(nom)
    return condition


def lanceur(dossier, nom, journal):
    """Un faux pont ACP nommé `nom` qui consigne `session/new` et
    l'environnement `OPENCODE_CONFIG_CONTENT` qu'il a reçu."""
    chemin = os.path.join(dossier, nom)
    with open(chemin, "w", encoding="utf-8") as f:
        f.write(
            f"#!{sys.executable}\n"
            "import os, sys\n"
            f"os.environ['FAKE_ACP_JOURNAL'] = {journal!r}\n"
            "os.environ['FAKE_ACP_JOURNAL_ENV'] = '1'\n"
            f"sys.path.insert(0, {ICI!r})\n"
            "import fake_agent_acp\n"
            "fake_agent_acp.main()\n"
        )
    os.chmod(chemin, 0o755)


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


def ecrire_agent(coffre, nom, mcp):
    lignes = "".join(f"  - {m}\n" for m in mcp)
    bloc = f"mcp:\n{lignes}" if mcp else "mcp: []\n"
    with open(os.path.join(coffre, "OBSIA", "IA", "agents", f"{nom}.md"), "w", encoding="utf-8") as f:
        f.write(f"---\nname: {nom}\ndescription: l'agent {nom}\nread_only: true\n{bloc}---\n\nBonjour.\n")


def ecrire_fiche(dossier, nom):
    with open(os.path.join(dossier, f"{nom}.md"), "w", encoding="utf-8") as f:
        f.write(f"---\nkind: mcp\nname: {nom}\ndescription: Le serveur {nom}.\ntransport: stdio\npermission: normal\n---\n\n# {nom}\n")


def epreuve_tools():
    """Ce que `coupure` rouvre, selon les fichiers d'opencode (compte, puis coffre)."""
    avant = {c: os.environ.get(c) for c in ("XDG_CONFIG_HOME", "OPENCODE_CONFIG", "OPENCODE_CONFIG_CONTENT")}

    def rouvert(projet, *noms, compte=None, shell=None):
        with tempfile.TemporaryDirectory(prefix="obsia-tools-") as d:
            os.makedirs(os.path.join(d, "cfg", "opencode"))
            os.environ["XDG_CONFIG_HOME"] = os.path.join(d, "cfg")
            os.environ.pop("OPENCODE_CONFIG", None)
            os.environ.pop("OPENCODE_CONFIG_CONTENT", None)
            if shell is not None:
                os.environ["OPENCODE_CONFIG_CONTENT"] = shell if isinstance(shell, str) else json.dumps(shell)
            for chemin, contenu in ((os.path.join(d, "opencode.json"), projet),
                                    (os.path.join(d, "cfg", "opencode", "opencode.json"), compte)):
                if contenu is not None:
                    with open(chemin, "w", encoding="utf-8") as f:
                        json.dump(contenu, f)
            env = mcp_propres.coupure("opencode", d, [{"name": n} for n in noms])
            return json.loads(env.get("OPENCODE_CONFIG_CONTENT", "{}")).get("tools")

    cache = {"tools": {"alpha*": False}}
    try:
        for nom, obtenu, attendu in (
            ("sans MCP propre, un serveur caché est rouvert", rouvert(cache, "alpha"), {"alpha_*": True}),
            ("deux serveurs cachés, un seul transmis : l'autre reste caché",
             rouvert({"tools": {"alpha*": False, "beta*": False}}, "beta"), {"beta_*": True}),
            ("un serveur que rien ne cache n'est pas touché", rouvert(cache, "beta"), None),
            ("`*` à faux cache tout : le serveur transmis est rouvert",
             rouvert({"tools": {"*": False}}, "alpha"), {"alpha_*": True}),
            ("la dernière règle gagne : déjà rouvert, rien à faire",
             rouvert({"tools": {"*": False, "alpha*": True}}, "alpha"), None),
            ("le nom est écrit comme opencode l'écrit",
             rouvert({"tools": {"mon_outil*": False}}, "mon.outil"), {"mon_outil_*": True}),
            # Un réglage qui vise un outil du serveur : la personne a choisi
            # dans le détail, rien n'est rouvert (relecture de la PR #434).
            ("un outil exclu seul le reste",
             rouvert({"tools": {"alpha*": False, "alpha_lire": False}}, "alpha"), None),
            ("un outil gardé seul n'ouvre pas les autres",
             rouvert({"tools": {"alpha*": False, "alpha_lire": True}}, "alpha"), None),
            ("une demande posée sur un seul outil reste",
             rouvert({**cache, "permission": {"alpha_lire": "ask"}}, "alpha"), None),
            ("un outil permis seul n'ouvre pas les autres",
             rouvert({**cache, "permission": {"alpha_lire": "allow"}}, "alpha"), None),
            ("une règle fine commençant par un joker compte aussi",
             rouvert({**cache, "permission": {"*_lire": "ask"}}, "alpha"), None),
            ("un motif en `?` ne cache pas tout : rien n'est rouvert",
             rouvert({"tools": {"alpha_?": False}}, "alpha"), None),
            ("un motif sans joker final non plus", rouvert({"tools": {"*_": False}}, "alpha"), None),
            # L'autre écriture qu'opencode accepte (mesuré, v2.0.32).
            ("une demande posée dans la liste `permissions` reste",
             rouvert({**cache, "permissions": [{"action": "alpha_lire", "resource": "*", "effect": "ask"}]},
                     "alpha"), None),
            ("un refus en bloc dans la liste `permissions` reste",
             rouvert({**cache, "permissions": [{"action": "alpha*", "resource": "*", "effect": "deny"}]},
                     "alpha"), None),
            ("une liste `permissions` mal formée n'arrête rien",
             rouvert({**cache, "permissions": ["x", {"action": 3}, {}]}, "alpha"), {"alpha_*": True}),
            ("un outil exclu par la configuration du shell le reste",
             rouvert(cache, "alpha", shell={"tools": {"alpha_lire": False}}), None),
            ("une demande posée par la configuration du shell reste",
             rouvert(cache, "alpha", shell={"permission": {"alpha_*": "ask"}}), None),
            ("une configuration du shell illisible n'arrête rien",
             rouvert(cache, "alpha", shell="pas du json"), {"alpha_*": True}),
            ("un refus par `permission` n'est pas rouvert",
             rouvert({**cache, "permission": {"alpha_*": "deny"}}, "alpha"), None),
            ("même posé dans le fichier du compte",
             rouvert(cache, "alpha", compte={"permission": {"alpha_*": "deny"}}), None),
            ("ni une demande imposée à tout", rouvert({**cache, "permission": "ask"}, "alpha"), None),
            ("ni une règle par ressource",
             rouvert({**cache, "permission": {"alpha*": {"x": "ask"}}}, "alpha"), None),
            ("une permission d'un autre outil ne gêne pas",
             rouvert({**cache, "permission": {"gmail_*": "deny", "bash": {"x": "deny"}}}, "alpha"),
             {"alpha_*": True}),
            ("un réglage mal formé n'arrête rien", rouvert({"tools": ["alpha*"]}, "alpha"), None),
        ):
            verifier(nom, obtenu == attendu, f"{obtenu!r}")
        verifier("un autre agent ne reçoit rien", mcp_propres.coupure("vibe", "/", [{"name": "alpha"}]) == {})
    finally:
        for cle, valeur in avant.items():
            os.environ.pop(cle, None) if valeur is None else os.environ.__setitem__(cle, valeur)


GABARIT = {"mcpServers": {
    "alpha": {"type": "stdio", "command": "python3", "args": ["-m", "alpha"]},
    "beta": {"type": "stdio", "command": "python3", "args": ["-m", "beta"]},
    "delta": {"type": "stdio", "command": "python3", "args": ["-m", "delta"]},
}}


def main():
    epreuve_tools()
    racine = tempfile.mkdtemp(prefix="obsia-21a-")
    coffre = os.path.join(racine, "coffre")
    donnees = os.path.join(racine, "donnees")
    binaires = os.path.join(racine, "bin")
    maison = os.path.join(racine, "maison")
    fiches = os.path.join(coffre, "OBSIA", "IA", "MCP")
    for d in (os.path.join(coffre, "OBSIA", "IA", "agents"), fiches, donnees, binaires,
              os.path.join(maison, ".config", "opencode")):
        os.makedirs(d, exist_ok=True)
    ecrire_agent(coffre, "assistant", ["alpha", "beta", "gamma", "delta"])
    ecrire_agent(coffre, "contradicteur", [])
    for nom in ("alpha", "beta", "gamma", "delta"):
        ecrire_fiche(fiches, nom)

    def ecrire_gabarit(contenu):
        with open(os.path.join(fiches, "mcp.example.json"), "w", encoding="utf-8") as f:
            json.dump(contenu, f)

    # gamma est déclaré par la fiche et par l'agent, jamais configuré.
    ecrire_gabarit(GABARIT)

    # Un ancien réglage global d'avant la phase : il activait alpha pour tous.
    with open(os.path.join(donnees, "mcp.json"), "w", encoding="utf-8") as f:
        json.dump({"actifs": ["alpha"]}, f)

    # La configuration propre d'opencode, en JSONC, avec un MCP à elle.
    with open(os.path.join(maison, ".config", "opencode", "opencode.jsonc"), "w", encoding="utf-8") as f:
        f.write('{\n  // un commentaire, comme le permet JSONC\n'
                '  "$schema": "https://opencode.ai/config.json",\n'
                '  "mcp": {\n    "propre-x": {"type": "local", "command": ["serveur-secret", "--cle=TEMOIN-9931"], "enabled": true},\n  },\n'
                '  "tools": {"alpha*": false, "beta*": false},\n}\n')

    j_oc = os.path.join(binaires, "journal-opencode")
    j_vb = os.path.join(binaires, "journal-vibe")
    lanceur(binaires, "opencode", j_oc)
    lanceur(binaires, "vibe-acp", j_vb)
    with open(os.path.join(binaires, "vibe"), "w", encoding="utf-8") as f:
        f.write(f"#!{sys.executable}\nimport sys\nsys.exit(7)\n")
    os.chmod(os.path.join(binaires, "vibe"), 0o755)

    os.environ.update({
        "OBSIA_UI_TOKEN": "j", "OBSIA_VAULT_PATH": coffre, "OBSIA_UI_HOST": "127.0.0.1",
        "OBSIA_UI_PORT": "0", "OBSIA_UI_DATA": donnees, "PATH": binaires + os.pathsep + "/usr/bin:/bin",
        "HOME": maison,
    })
    os.environ.pop("XDG_CONFIG_HOME", None)
    os.environ.pop("OPENCODE_CONFIG", None)
    from obsia_ui import config, mcp, server

    etat = {"port": 0, "srv": None}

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
        sep = "&" if "?" in chemin else "?"
        conn.request(methode, f"{chemin}{sep}token=j", body=data,
                     headers={"Content-Type": "application/json"} if data else {})
        r = conn.getresponse()
        brut = r.read().decode("utf-8", "replace")
        conn.close()
        return r.status, (json.loads(brut) if brut.startswith(("{", "[")) else {})

    def tour(sid, texte="Bonjour."):
        # Un journal vidé avant chaque tour : ce qu'on y lit vient de ce tour-ci.
        for j in (j_oc, j_vb):
            with contextlib.suppress(FileNotFoundError):
                os.unlink(j)
        avant = len(appel("GET", f"/sessions/{sid}")[1].get("tours", []))
        appel("POST", f"/sessions/{sid}/tours", {"instruction": texte})
        for _ in range(400):
            tours = appel("GET", f"/sessions/{sid}")[1].get("tours", [])
            if len(tours) > avant and tours[-1].get("termine"):
                return tours[-1]
            time.sleep(0.05)
        return {}

    def dernier(chemin):
        try:
            with open(chemin, encoding="utf-8") as f:
                lignes = [json.loads(l) for l in f if l.strip()]
        except FileNotFoundError:
            return {}
        return lignes[-1] if lignes else {}

    def version(vid):
        return next((v for v in appel("GET", "/versions")[1].get("versions", []) if v["id"] == vid), {})

    def noms_recus(chemin):
        """Les MCP cochés reçus. L'outil de l'interface part toujours : son absence se voit."""
        noms = sorted(s.get("name") for s in (dernier(chemin).get("mcpServers") or []))
        if noms.count(DE_L_INTERFACE) != 1:
            return [*noms, "l'outil de l'interface devait partir une fois"]
        return [n for n in noms if n != DE_L_INTERFACE]

    try:
        demarrer()
        empreinte_avant = empreinte(coffre)

        _, v_oc = appel("POST", "/versions", {"nom": "assistant (opencode)", "agent": "assistant",
                                              "outil": "acp:opencode", "modele": ""})
        _, v_vb = appel("POST", "/versions", {"nom": "assistant (vibe)", "agent": "assistant",
                                              "outil": "acp:vibe", "modele": ""})
        _, v_ct = appel("POST", "/versions", {"nom": "contradicteur (opencode)", "agent": "contradicteur",
                                              "outil": "acp:opencode", "modele": ""})
        _, v_dir = appel("POST", "/versions", {"nom": "assistant (local)", "agent": "assistant",
                                               "outil": "openai_compat", "modele": "m"})

        # -- 1. ce qu'une version propose -------------------------------------
        oc = version(v_oc["id"])
        proposes = {p["nom"]: p for p in oc.get("mcp_proposes", [])}
        verifier("une version neuve n'a aucun MCP coché", oc.get("mcp") == [], f"{oc.get('mcp')}")
        verifier("elle propose exactement les MCP que son agent déclare",
                 sorted(proposes) == ["alpha", "beta", "delta", "gamma"], f"{sorted(proposes)}")
        verifier("un MCP déclaré sans configuration est proposé, mais dit non configurable",
                 proposes.get("gamma", {}).get("configurable") is False
                 and "mcp.example.json" in proposes.get("gamma", {}).get("raison", ""), f"{proposes.get('gamma')}")
        ct = version(v_ct["id"])
        verifier("un agent qui ne déclare aucun MCP n'en propose aucun",
                 ct.get("mcp_proposes") == [], f"{ct.get('mcp_proposes')}")
        dr = version(v_dir["id"])
        verifier("une version à fournisseur direct propose ses MCP, sans case à cocher d'abord (2026-11-17)",
                 not dr.get("mcp_grise") and len(dr.get("mcp_proposes", [])) == 4, f"{dr}")

        # -- 2. le refus à la coche --------------------------------------------
        s, r = appel("POST", f"/versions/{v_oc['id']}/mcp", {"mcp": ["gamma"]})
        verifier("cocher un MCP sans configuration est refusé, en nommant le fichier qui manque",
                 s == 400 and "mcp.example.json" in r.get("erreur", ""), f"{s} {r}")
        s, r = appel("POST", f"/versions/{v_ct['id']}/mcp", {"mcp": ["alpha"]})
        verifier("cocher un MCP que l'agent ne déclare pas est refusé",
                 s == 400 and "alpha" in r.get("erreur", ""), f"{s} {r}")
        s, r = appel("POST", f"/versions/{v_dir['id']}/mcp", {"mcp": ["alpha"]})
        verifier("cocher un MCP sur un fournisseur direct est accepté (2026-11-17)", s == 200, f"{s} {r}")
        # MCP pour modèles directs (T4) : aux outils du harnais, elle les reçoit.
        _, v_dir_h = appel("POST", "/versions", {"nom": "assistant (local, outils)", "agent": "assistant",
                                                 "outil": v_dir["outil"], "modele": v_dir.get("modele", ""),
                                                 "outils_harnais": True})
        verifier("une version directe aux outils du harnais propose ses MCP, sans griser",
                 not version(v_dir_h["id"]).get("mcp_grise")
                 and sorted(p["nom"] for p in version(v_dir_h["id"]).get("mcp_proposes", [])) == ["alpha", "beta", "delta", "gamma"],
                 f"{version(v_dir_h['id'])}")
        s, r = appel("POST", f"/versions/{v_dir_h['id']}/mcp", {"mcp": ["alpha"]})
        verifier("… et y cocher un MCP est accepté", s == 200, f"{s} {r}")
        s, r = appel("GET", f"/versions/mcp?agent=assistant&outil={v_dir['outil']}")
        verifier("le formulaire de création propose les MCP d'un direct aux outils du harnais",
                 s == 200 and not r.get("mcp_grise") and r.get("mcp_proposes"), f"{s} {r}")
        s, r = appel("POST", f"/versions/{v_oc['id']}/mcp", {"mcp": "alpha"})
        verifier("une liste mal formée est refusée", s == 400, f"{s} {r}")
        verifier("un refus ne coche rien", version(v_oc["id"]).get("mcp") == [])

        # -- 3. ce que l'agent reçoit -------------------------------------------
        s, r = appel("POST", f"/versions/{v_oc['id']}/mcp", {"mcp": ["alpha", "delta"]})
        verifier("cocher deux MCP valides répond 200", s == 200 and r.get("mcp") == ["alpha", "delta"], f"{s} {r}")
        _, s_oc = appel("POST", "/sessions", {"version": v_oc["id"]})
        t = tour(s_oc["id"])
        noms_oc = noms_recus(j_oc)
        recus = [s for s in dernier(j_oc).get("mcpServers") if s["name"] != DE_L_INTERFACE]
        attendu = [mcp.traduire(GABARIT["mcpServers"][n], n) for n in ("alpha", "delta")]
        verifier("une session sur la version transmet exactement les MCP cochés, traduits",
                 t.get("termine") and recus == attendu and noms_oc == ["alpha", "delta"], f"{recus}")
        _, s_vb = appel("POST", "/sessions", {"version": v_vb["id"]})
        tour(s_vb["id"])
        verifier("une autre version du même agent transmet ses propres MCP (aucun)",
                 noms_recus(j_vb) == [], f"{dernier(j_vb).get('mcpServers')}")
        _, s_nu = appel("POST", "/sessions", {"agent": "assistant", "fournisseur": "acp", "modele": "opencode"})
        tour(s_nu["id"])
        verifier("une session sans version ne transmet aucun MCP coché, malgré l'ancien mcp.json",
                 noms_recus(j_oc) == [], f"{dernier(j_oc).get('mcpServers')}")
        appel("POST", f"/versions/{v_oc['id']}/mcp", {"mcp": ["alpha"]})
        tour(s_oc["id"])
        verifier("décocher agit au tour suivant d'une session déjà ouverte",
                 noms_recus(j_oc) == ["alpha"], f"{noms_recus(j_oc)}")

        # -- 4. un MCP qui disparaît --------------------------------------------
        appel("POST", f"/versions/{v_oc['id']}/mcp", {"mcp": ["alpha", "beta", "delta"]})
        sans_alpha = {"mcpServers": {k: v for k, v in GABARIT["mcpServers"].items() if k != "alpha"}}
        ecrire_gabarit(sans_alpha)                       # alpha perd sa configuration
        os.unlink(os.path.join(fiches, "beta.md"))       # beta perd sa fiche
        ecrire_agent(coffre, "assistant", ["alpha", "beta", "gamma"])  # delta n'est plus déclaré
        t = tour(s_oc["id"])
        verifier("la conversation ne casse pas quand des MCP cochés disparaissent",
                 t.get("termine") and not t.get("erreur"), f"{t.get('erreur')}")
        verifier("seuls les MCP encore valides partent (aucun)", noms_recus(j_oc) == [], f"{noms_recus(j_oc)}")
        oc = version(v_oc["id"])
        disparus = {d["nom"]: d["raison"] for d in oc.get("mcp_disparus", [])}
        verifier("les trois disparitions sont dites sur la version, chacune avec sa raison",
                 sorted(disparus) == ["alpha", "beta", "delta"] and all(disparus.values()), f"{disparus}")
        verifier("leurs coches sont effacées", oc.get("mcp") == [], f"{oc.get('mcp')}")
        ecrire_gabarit(GABARIT)
        ecrire_fiche(fiches, "beta")
        ecrire_agent(coffre, "assistant", ["alpha", "beta", "gamma", "delta"])
        tour(s_oc["id"])
        verifier("redéclarés, ils ne reviennent pas seuls",
                 version(v_oc["id"]).get("mcp") == [] and dernier(j_oc) == {}, f"{dernier(j_oc)}")
        # Liste inchangée : le pont garde sa session, et rien ne lui est retransmis.
        appel("POST", f"/versions/{v_oc['id']}/mcp", {"mcp": ["alpha"]})
        verifier("recocher efface l'avis de disparition", version(v_oc["id"]).get("mcp_disparus") == [])

        # -- 5. le module MCP contrôle ------------------------------------------
        s, r = appel("GET", "/mcp")
        verifier("le module MCP liste toujours les serveurs du coffre",
                 s == 200 and sorted(x["nom"] for x in r.get("serveurs", [])) == ["alpha", "beta", "delta", "gamma", DE_L_INTERFACE], f"{s}")
        verifier("il ne dit plus d'état « actif »",
                 all("actif" not in x for x in r.get("serveurs", [])), f"{r.get('serveurs')}")
        verifier("il dit qu'un agent sans version n'a aucun MCP", "sans version" in r.get("note", ""), f"{r.get('note')!r}")
        s, r = appel("POST", "/mcp/alpha/activation", {})
        verifier("l'activation globale n'existe plus : 410, en disant où l'on choisit",
                 s == 410 and "version" in r.get("erreur", ""), f"{s} {r}")

        # -- 7. les MCP propres d'opencode ---------------------------------------
        tour(s_oc["id"])
        contenu = dernier(j_oc).get("_env_opencode")
        coupe = json.loads(contenu) if contenu else {}
        x = (coupe.get("mcp") or {}).get("propre-x", {})
        verifier("le MCP propre d'opencode est coupé au lancement, par une entrée complète",
                 x.get("enabled") is False and x.get("type") and x.get("command"), f"{contenu!r}")
        verifier("rien de la configuration d'origine n'est recopié (une commande peut porter un secret)",
                 "TEMOIN-9931" not in (contenu or "") and "serveur-secret" not in (contenu or ""), f"{contenu!r}")
        verifier("le serveur coché, caché par `tools`, est rouvert — et lui seul",
                 (coupe.get("tools") or {}).get("alpha_*") is True
                 and "beta_*" not in (coupe.get("tools") or {}), f"{contenu!r}")
        verifier("la liste transmise, elle, part toujours", noms_recus(j_oc) == ["alpha"], f"{noms_recus(j_oc)}")
        oc = version(v_oc["id"])
        verifier("la version d'opencode avertit des sources qu'on ne lit pas",
                 "distante" in oc.get("mcp_avertissement", ""), f"{oc.get('mcp_avertissement')!r}")
        vb = version(v_vb["id"])
        verifier("une version d'un autre agent ACP avertit que ses MCP propres ne sont pas mesurés",
                 bool(vb.get("mcp_avertissement")), f"{vb.get('mcp_avertissement')!r}")
        verifier("rien n'est coupé chez un agent qui n'est pas opencode",
                 not dernier(j_vb).get("_env_opencode"), f"{dernier(j_vb).get('_env_opencode')!r}")

        # -- 9. la page ----------------------------------------------------------
        import subprocess
        node = shutil.which("node", path="/usr/bin:/usr/local/bin")
        if verifier("node est disponible pour l'épreuve de la page", bool(node)):
            sortie = subprocess.run(
                # Tranche E2 (US-66) : la version à fournisseur direct est
                # passée en 4e argument — ses cases grisées se lisent dans son
                # formulaire d'édition, comme celles de la version ACP.
                [node, os.path.join(ICI, "phase21a.mjs"), f"http://127.0.0.1:{etat['port']}/?token=j",
                 s_oc["id"], v_oc["id"], v_dir["id"]],
                capture_output=True, text=True, timeout=180,
                env={**os.environ, "PATH": os.pathsep.join(["/usr/bin", "/usr/local/bin", binaires])},
            )
            vu = {}
            for ligne in sortie.stdout.splitlines():
                with contextlib.suppress(ValueError):
                    objet = json.loads(ligne)
                    vu[objet.get("scenario")] = objet
            verifier("la page s'est déroulée jusqu'au bout", sortie.returncode == 0 and "fin" in vu, sortie.stderr[-500:])
            verifier("le fil dit la version en cours, dans l'invite de la zone de message",
                     vu.get("fil", {}).get("version") == "Lancer une tâche — version assistant (opencode)…", f"{vu.get('fil')}")
            cases = {c["nom"]: c for c in vu.get("agents", {}).get("versions", {}).get(v_oc["id"], {}).get("cases", [])}
            verifier("la version montre une case par MCP de son agent, cochée comme enregistré",
                     sorted(cases) == ["alpha", "beta", "delta", "gamma"] and cases["alpha"]["coche"]
                     and not cases["beta"]["coche"], f"{cases}")
            verifier("un MCP sans configuration a sa case inactive", cases.get("gamma", {}).get("inactif") is True, f"{cases.get('gamma')}")
            direct = vu.get("agents", {}).get("versions", {}).get(v_dir["id"], {})
            verifier("une version à fournisseur direct montre ses cases MCP, à cocher directement (2026-11-17)",
                     [c["nom"] for c in direct.get("cases", [])] == ["alpha", "beta", "gamma", "delta"], f"{direct}")
            verifier("le choix du défaut propose les versions", v_oc["id"] in vu.get("agents", {}).get("defaut", []))
            coche = {c["nom"]: c["coche"] for c in vu.get("coche", {}).get("versions", {}).get(v_oc["id"], {}).get("cases", [])}
            verifier("cocher une case à l'écran l'enregistre",
                     coche.get("beta") is True and version(v_oc["id"]).get("mcp") == ["alpha", "beta"], f"{coche}")
            refus = vu.get("refus", {})
            gamma = {c["nom"]: c["coche"] for c in refus.get("versions", {}).get(v_oc["id"], {}).get("cases", [])}
            verifier("forcer une case inactive : le refus arrive à l'écran, la case revient décochée",
                     "mcp.example.json" in refus.get("ecran", "") and gamma.get("gamma") is False
                     and version(v_oc["id"]).get("mcp") == ["alpha", "beta"], f"{gamma}")
            verifier("choisir la version par défaut à l'écran l'enregistre",
                     vu.get("defaut", {}).get("choisi") == v_oc["id"] and appel("GET", "/versions")[1].get("defaut") == v_oc["id"])
            module = vu.get("mcp", {})
            verifier("le module MCP n'a plus aucun bouton d'activation, et dit où l'on choisit",
                     module.get("boutons") == 0 and "sans version" in module.get("texte", ""), f"{module}")
            appel("POST", "/versions/defaut", {"version": ""})
            appel("POST", f"/versions/{v_oc['id']}/mcp", {"mcp": ["alpha"]})

        # -- 6. la version par défaut -------------------------------------------
        _, r = appel("POST", "/sessions", {})
        verifier("sans version par défaut, un fil neuf part sur assistant, sans version",
                 r.get("agent") == "assistant" and r.get("version") == "", f"{r}")
        s, r = appel("POST", "/versions/defaut", {"version": "inconnue"})
        verifier("une version par défaut inconnue est refusée", s == 400, f"{s} {r}")
        s, r = appel("POST", "/versions/defaut", {"version": v_oc["id"]})
        verifier("choisir la version par défaut répond 200", s == 200, f"{s} {r}")
        verifier("la liste des versions la dit", appel("GET", "/versions")[1].get("defaut") == v_oc["id"])
        arreter()
        demarrer()
        verifier("la version par défaut survit à un redémarrage",
                 appel("GET", "/versions")[1].get("defaut") == v_oc["id"])
        _, r = appel("POST", "/sessions", {})
        verifier("un fil neuf s'ouvre sur la version par défaut",
                 r.get("version") == "assistant (opencode)" and r.get("fournisseur") == "acp", f"{r}")
        tour(r["id"])
        verifier("et emporte ses MCP", noms_recus(j_oc) == ["alpha"], f"{noms_recus(j_oc)}")
        appel("POST", f"/versions/{v_oc['id']}/suppression", {})
        verifier("supprimer la version par défaut la retire comme défaut",
                 appel("GET", "/versions")[1].get("defaut") == "")
        appel("POST", "/versions/defaut", {"version": ""})

        # -- 8. le coffre -----------------------------------------------------
        # Les fichiers réécrits au §4 ont repris leur contenu d'origine.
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
    print("Phase 21, tranche A : tout est vert.")
    return 0


if __name__ == "__main__":
    issue = main()
    sys.exit(1 if ECHECS else (issue or 0))
