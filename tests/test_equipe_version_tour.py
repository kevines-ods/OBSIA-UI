"""Tranche 4b-c (équipe par tickets) : la version appliquée au tour délégué.

Un tour délégué (`tour.agent != session.agent`, membre d'équipe OU agent hors
équipe — comportement choisi, pas un effet de bord) charge réellement les MCP
et l'effort de SA version, résolue par `_version_pour_agent(tour.agent)` ;
avant, il avait `version = None` → `serveurs_mcp = []`, effort « normal ».

  1. Équipe de 2 membres, le 2e membre n'a pas la version de la session :
     son tour délégué charge quand même les MCP/effort de SA version.
  2. Délégation hors équipe vers un agent dont la version par défaut porte
     un MCP : le tour le charge.
  3. Un tour délégué ne reçoit jamais l'outil de délégation
     (proposer-un-sous-agent), même si la version de son agent le coche —
     un tour délégué ne délègue pas.
  4. Même en déléguant à l'agent de la session lui-même (inclusion nommée),
     le tour délégué ne reçoit pas l'outil de délégation.
  5. Défaut par agent (2026-12-10) : la version étoilée d'un agent passe
     devant sa première version pour un tour délégué.

« version » est une propriété du TOUR (résolue dynamiquement), jamais une
clé du bloc ```delegation``` — le bloc n'est pas touché ici.

Usage : python3 tests/test_equipe_version_tour.py
"""

import contextlib
import io
import json
import os
import sys
import tempfile
import threading
import time
import urllib.request
import urllib.error

RACINE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
ICI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, RACINE)
sys.path.insert(0, ICI)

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
        with urllib.request.urlopen(req, timeout=10) as rep:
            return rep.status, json.loads(rep.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        return exc.code, json.loads(exc.read().decode("utf-8"))


EQUIPE = """---
nom: duo
chantier: ""
agents:
  - assistant | openai_compat | test-model | premier
  - visionnaire | openai_compat | test-model | relecteur
---

Une équipe de test.
"""

FICHE_MCP = """---
schema: 1
kind: mcp
name: alpha
description: Le serveur alpha.
transport: stdio
permission: normal
---

# alpha
"""

GABARIT = {"mcpServers": {
    "alpha": {"type": "stdio", "command": "python3", "args": ["-m", "alpha"]},
    "proposer-un-sous-agent": {"type": "http", "url": "http://127.0.0.1:1/mcp"},
}}

FICHE_SOUS_AGENT = """---
schema: 1
kind: mcp
name: proposer-un-sous-agent
description: L'outil de délégation de l'interface.
transport: http
permission: normal
---

# proposer-un-sous-agent
"""


def agent_fiche(nom, mcp):
    lignes = "".join(f"  - {m}\n" for m in mcp)
    return (f"---\nschema: 1\nkind: agent\nname: {nom}\ndescription: agent de test\n"
            f"read_only: false\nmcp:\n{lignes}---\n\n# {nom} de test\n")


def attendre_tours(magasin, id_session, nombre, delai=10.0):
    fin = time.time() + delai
    while time.time() < fin:
        session = magasin.obtenir(id_session)
        if len(session.tours) >= nombre and all(t.termine for t in session.tours):
            return session
        time.sleep(0.05)
    return magasin.obtenir(id_session)


def main():
    import fake_openai
    from obsia_ui import config, server
    from obsia_ui.gestionnaire import commun
    from obsia_ui.gestionnaire.sessions import SessionsMixin
    from obsia_ui.gestionnaire.versions import VersionsMixin
    from obsia_ui.gestionnaire.mcp import McpMixin
    from obsia_ui.providers.base import Morceau

    class FauxFournisseur:
        def fermer(self):
            pass

        def nouveau_tour(self):
            pass

        def annuler(self):
            pass

        def repondre(self, prompt_systeme, instruction, historique=None):
            yield Morceau(type="reponse", texte="fait")

    racine = tempfile.mkdtemp(prefix="obsia-equipe-4bc-")
    coffre = os.path.join(racine, "coffre")
    donnees = os.path.join(racine, "donnees")
    binaires = os.path.join(racine, "bin")
    fiches = os.path.join(coffre, "OBSIA", "IA", "MCP")
    os.makedirs(os.path.join(coffre, "OBSIA", "IA", "agents"))
    os.makedirs(os.path.join(coffre, "PROJETS", "OBSIA-UI", "documents", "équipes"))
    os.makedirs(fiches)
    os.makedirs(donnees)
    os.makedirs(binaires)
    with open(os.path.join(coffre, "OBSIA", "IA", "agents", "assistant.md"), "w") as f:
        f.write(agent_fiche("assistant", ["alpha", "proposer-un-sous-agent"]))
    with open(os.path.join(coffre, "OBSIA", "IA", "agents", "visionnaire.md"), "w") as f:
        f.write(agent_fiche("visionnaire", ["alpha"]))
    # l'agent hors équipe déclare aussi l'outil de délégation
    with open(os.path.join(coffre, "OBSIA", "IA", "agents", "etranger.md"), "w") as f:
        f.write(agent_fiche("etranger", ["alpha", "proposer-un-sous-agent"]))
    with open(os.path.join(coffre, "PROJETS", "OBSIA-UI", "documents", "équipes", "duo.md"), "w") as f:
        f.write(EQUIPE)
    with open(os.path.join(fiches, "alpha.md"), "w") as f:
        f.write(FICHE_MCP)
    with open(os.path.join(fiches, "proposer-un-sous-agent.md"), "w") as f:
        f.write(FICHE_SOUS_AGENT)
    with open(os.path.join(fiches, "mcp.example.json"), "w") as f:
        json.dump(GABARIT, f)
    # un faux pont ACP pilotable, pour que l'outil « acp:opencode » soit valide
    with open(os.path.join(binaires, "opencode"), "w") as f:
        f.write(f"#!{sys.executable}\nimport sys\nsys.exit(0)\n")
    os.chmod(os.path.join(binaires, "opencode"), 0o755)

    serveur_openai, port = fake_openai.demarrer()
    avant = dict(os.environ)
    os.environ.update({
        "OBSIA_UI_TOKEN": "j", "OBSIA_VAULT_PATH": coffre, "OBSIA_UI_HOST": "127.0.0.1",
        "OBSIA_UI_PORT": "0", "OBSIA_UI_DATA": donnees, "HOME": racine,
        "PATH": binaires + os.pathsep + os.environ.get("PATH", ""),
        "OBSIA_UI_OPENAI_BASE_URL": f"http://127.0.0.1:{port}/v1",
        "OBSIA_UI_OPENAI_API_KEY": "bonne-cle",
    })
    with contextlib.redirect_stderr(io.StringIO()):
        srv = server.construire_serveur(config.charger())
    fil = threading.Thread(target=srv.serve_forever, daemon=True)
    fil.start()
    base = f"http://127.0.0.1:{srv.server_address[1]}"

    # versions : visionnaire a SA version (mcp alpha, effort élevé), qui
    # n'est PAS la version de la session ; etranger n'a que sa version par
    # défaut ; la version de la session (assistant) coche aussi l'outil de
    # délégation
    registre = srv.dependances.registre_versions
    v_visio = registre.creer("v-visio", "visionnaire", "acp:opencode", "test-model")
    registre.regler_mcp(v_visio["id"], ["alpha"])
    registre.regler_effort(v_visio["id"], "eleve")
    v_etr = registre.creer("v-etranger", "etranger", "acp:opencode", "test-model")
    registre.regler_mcp(v_etr["id"], ["alpha", "proposer-un-sous-agent"])
    registre.regler_effort(v_etr["id"], "eleve")
    v_sess = registre.creer("v-session", "assistant", "acp:opencode", "test-model")
    registre.regler_mcp(v_sess["id"], ["alpha", "proposer-un-sous-agent"])

    class G(SessionsMixin, VersionsMixin, McpMixin):
        def __init__(self, deps):
            self.deps = deps

    g = G(srv.dependances)
    magasin = srv.dependances.magasin
    captures = []
    origine = commun._construire_fournisseur

    def faux_construire(cfg, fournisseur, modele, **kw):
        captures.append({"fournisseur": fournisseur, "modele": modele,
                         "serveurs_mcp": kw.get("serveurs_mcp"),
                         "effort": kw.get("effort")})
        return FauxFournisseur()

    commun._construire_fournisseur = faux_construire
    try:
        st, s = requete("POST", f"{base}/sessions", "j", {"equipe": "duo"})
        verifier("session d'équipe créée", st == 201, f"HTTP {st} {s}")
        session = magasin.obtenir(s["id"])
        verifier("la session n'a pas la version du 2e membre",
                 session.version_id != v_visio["id"],
                 f"session.version_id={session.version_id}")

        # 1. délégation vers le 2e membre, qui n'a pas la version de la session
        t1 = magasin.demarrer_tour(session, "délègue au relecteur", agent="assistant")
        g._traiter_delegation(session, t1, {
            "agent": "visionnaire", "fournisseur": "acp", "modele": "opencode",
            "instruction": "relit"})
        session = attendre_tours(magasin, s["id"], 2)
        cap_visio = next((c for c in captures if c["modele"] == "opencode"), None)
        mcp_alpha = (cap_visio is not None
                     and any("alpha" in json.dumps(e, ensure_ascii=False)
                             for e in (cap_visio["serveurs_mcp"] or [])))
        verifier("le tour du 2e membre charge les MCP de SA version",
                 mcp_alpha, f"captures={captures}")
        verifier("le tour du 2e membre applique l'effort de SA version",
                 cap_visio is not None and cap_visio["effort"] == "eleve",
                 f"effort={cap_visio and cap_visio['effort']}")

        # 2. délégation hors équipe vers un agent dont la version par défaut
        #    porte un MCP : le tour le charge (comportement choisi)
        t2 = magasin.demarrer_tour(session, "délègue hors équipe", agent="assistant")
        g._traiter_delegation(session, t2, {
            "agent": "etranger", "fournisseur": "acp", "modele": "opencode",
            "instruction": "hors équipe"})
        session = attendre_tours(magasin, s["id"], 3)
        tours_etr = [t for t in session.tours if t.agent == "etranger"]
        verifier("le tour hors équipe a bien tourné", len(tours_etr) == 1 and tours_etr[0].termine,
                 f"tours={[t.agent for t in session.tours]}")
        verifier("la délégation hors équipe charge aussi les MCP de la version de l'agent",
                 len(captures) >= 2 and any(
                     "alpha" in json.dumps(e, ensure_ascii=False)
                     for e in (captures[-1]["serveurs_mcp"] or [])),
                 f"dernier capture={captures[-1] if captures else None}")
        # 3. l'outil de délégation est exclu pour un tour délégué, même coché
        #    sur la version de l'agent
        verifier("un tour délégué ne reçoit pas proposer-un-sous-agent",
                 len(captures) >= 2 and not any(
                     "proposer-un-sous-agent" in json.dumps(e, ensure_ascii=False)
                     for e in (captures[-1]["serveurs_mcp"] or [])),
                 f"serveurs_mcp={captures[-1]['serveurs_mcp'] if captures else None}")

        # 4. délégation nommée sur l'agent de la session lui-même : le tour
        #    est délégué (autoriser_delegation=False), il ne reçoit pas
        #    l'outil de délégation non plus
        session = magasin.obtenir(s["id"])
        session.version_id = v_sess["id"]
        t3 = magasin.demarrer_tour(session, "délègue au premier membre lui-même", agent="assistant")
        n_avant = len(captures)
        g._traiter_delegation(session, t3, {
            "agent": "assistant", "fournisseur": "acp", "modele": "opencode",
            "instruction": "se relit"})
        session = attendre_tours(magasin, s["id"], 6)
        tours_self = session.tours[session.tours.index(t3) + 1:]
        verifier("la délégation nommée sur l'agent de session a tourné",
                 len(tours_self) == 1 and tours_self[0].termine,
                 f"tours_self={len(tours_self)} terminés={[t.termine for t in tours_self]}")
        verifier("un tour délégué à l'agent de la session ne reçoit pas proposer-un-sous-agent non plus",
                 len(captures) == n_avant + 1 and not any(
                     "proposer-un-sous-agent" in json.dumps(e, ensure_ascii=False)
                     for e in (captures[n_avant]["serveurs_mcp"] or [])),
                 f"captures={len(captures)} attendu={n_avant + 1}")

        # 5. Défaut par agent (2026-12-10) : l'étoile du panneau Agents est la
        #    version de SON agent quand rien d'autre ne la nomme — un tour
        #    délégué hors équipe part donc sur elle (comportement choisi).
        v_etr2 = registre.creer("v-etranger-sobre", "etranger", "acp:opencode", "test-model")
        registre.regler_effort(v_etr2["id"], "faible")
        registre.fixer_defaut_agent("etranger", v_etr2["id"])
        t4 = magasin.demarrer_tour(session, "délègue hors équipe, étoile posée", agent="assistant")
        n_avant = len(captures)
        g._traiter_delegation(session, t4, {
            "agent": "etranger", "fournisseur": "acp", "modele": "opencode",
            "instruction": "hors équipe, version étoilée"})
        attendre_tours(magasin, s["id"], 8)
        cap = captures[n_avant] if len(captures) > n_avant else None
        verifier("un tour délégué part sur la version étoilée de son agent (effort, pas de MCP)",
                 cap is not None and cap["effort"] == "faible" and not any(
                     "alpha" in json.dumps(e, ensure_ascii=False) for e in (cap["serveurs_mcp"] or [])),
                 f"capture={cap}")
    finally:
        commun._construire_fournisseur = origine
        srv.shutdown()
        srv.server_close()
        fil.join(timeout=5)
        serveur_openai.shutdown()
        serveur_openai.server_close()
        os.environ.clear()
        os.environ.update(avant)

    print()
    if ECHECS:
        print(f"{len(ECHECS)} vérification(s) en échec :")
        for nom in ECHECS:
            print(f"  - {nom}")
        return 1
    print("Toutes les vérifications passent.")
    return 0


if __name__ == "__main__":
    main()
    sys.exit(1 if ECHECS else 0)
