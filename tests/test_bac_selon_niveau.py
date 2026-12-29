#!/usr/bin/env python3
"""2026-11-16 — le bac à sable selon le niveau (correction de cap).

La décision du 2026-11-14 était « un coffre en lecture seule pour les
sous-agents en lecture seule » ; la consigne de la tranche T-bac l'avait
élargie à « tout sous-agent dans bwrap ». Règle désormais :

  - niveau **prudent** → bac (coffre en lecture seule, seul le dossier de
    travail jetable en écriture, réseau par le relais) ;
  - **vibe** → toujours dans le bac, quel que soit son niveau (il contourne
    un refus de lecture par le shell) ;
  - claude et opencode en confiance / autonome → **hors bac** :
    écriture jugée par `classer` dans les worktrees de l'agent, jamais dans
    le coffre (`ecrit_dans_le_coffre`, O2), réseau direct.

Cette suite prouve :

  1. la matrice `declenche_le_bac` : outil × niveau ;
  2. le fail-closed borné aux versions dans le bac : sans bwrap ni
     `$XDG_RUNTIME_DIR`, un sous-agent **hors bac** de claude ou opencode
     part toujours — un prudent ou un vibe, non ;
  3. en pipeline (faux pont opencode) : un hors bac de niveau confiance
     écrit dans une zone hors de son dossier ouvert (accordée par le juge
     des zones), sans proxy de relais dans son environnement ; un prudent
     reçoit, lui, le relais ;
  4. en pipeline (faux pont vibe) : dans le bac, l'écriture reste bornée au
     dossier ouvert de la version — ailleurs, refus même en zone ;
  5. la carte porte « par version » : dans le bac ou hors bac, et le réseau
     qui va avec.

Usage : python3 tests/test_bac_selon_niveau.py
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

# Mêmes neutralisations que les autres pipelines de sous-agent : les murs du
# bac sont prouvés en vrai dans `test_bac_sous_agents.py` ; ici ce qui se
# mesure est le juge, l'environnement et la carte.
from obsia_ui import bac as _bac

_bac.commande = lambda cible, **clefs: list(cible)
_bac.epurer = (lambda env, supplement=None:
               {k: v for k, v in {**(env or {}), **(supplement or {})}.items()
                if not k.startswith("OBSIA_UI_")})

from obsia_ui import sous_agents  # noqa: E402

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
    # ------------------------------------------------ 1. la matrice du bac
    for outil, attendu in (("acp:claude", False), ("acp:opencode", False)):
        for niveau_ in ("confiance", "autonome"):
            verifier(f"{outil} {niveau_} : hors bac",
                     sous_agents.declenche_le_bac(
                         {"outil": outil, "niveau": niveau_}) is False)
    for outil in ("acp:claude", "acp:opencode"):
        verifier(f"{outil} prudent : dans le bac",
                 sous_agents.declenche_le_bac({"outil": outil, "niveau": "prudent"}) is True)
        verifier(f"{outil} sans niveau : dans le bac (prudent par défaut)",
                 sous_agents.declenche_le_bac({"outil": outil}) is True)
    for niveau_ in ("prudent", "confiance", "autonome"):
        verifier(f"vibe {niveau_} : toujours dans le bac",
                 sous_agents.declenche_le_bac(
                     {"outil": "acp:vibe", "niveau": niveau_}) is True)

    # ------------------------------------ 2. fail-closed borné aux versions
    # Sans bwrap : un sous-agent HORS bac part, un prudent ou un vibe non.
    garde_disponible = sous_agents.bac.disponible
    garde_xdg = os.environ.get("XDG_RUNTIME_DIR")
    try:
        sous_agents.bac.disponible = lambda: False
        ok, raison = sous_agents.lancable({"outil": "acp:claude", "niveau": "confiance"})
        verifier("sans bwrap, claude confiance (hors bac) reste lançable",
                 ok is True, raison)
        ok, raison = sous_agents.lancable({"outil": "acp:opencode", "niveau": "autonome"})
        verifier("sans bwrap, opencode autonome (hors bac) reste lançable",
                 ok is True, raison)
        ok, raison = sous_agents.lancable({"outil": "acp:claude", "niveau": "prudent"})
        verifier("sans bwrap, claude prudent est refusé (le bac est son sol)",
                 ok is False and "bwrap" in raison, raison)
        ok, raison = sous_agents.lancable({"outil": "acp:opencode", "niveau": "prudent"})
        verifier("sans bwrap, opencode prudent est refusé", ok is False, raison)
        ok, raison = sous_agents.lancable({"outil": "acp:vibe", "niveau": "autonome"})
        verifier("sans bwrap, vibe est refusé (toujours dans le bac)", ok is False, raison)
        sous_agents.bac.disponible = garde_disponible
        # Sans emplacement sûr de chantier : même partition.
        if garde_xdg:
            os.environ.pop("XDG_RUNTIME_DIR")
        else:
            os.environ["XDG_RUNTIME_DIR"] = tempfile.mkdtemp(prefix="xdg-bidon-")
        ok = sous_agents.lancable({"outil": "acp:claude", "niveau": "confiance"})[0] is True
        verifier("sans XDG_RUNTIME_DIR, claude confiance (hors bac) reste lançable", ok)
        for outil, niveau_ in (("acp:claude", "prudent"), ("acp:opencode", "prudent"),
                             ("acp:vibe", "confiance")):
            ok, raison = sous_agents.lancable({"outil": outil, "niveau": niveau_})
            verifier(f"sans XDG_RUNTIME_DIR, {outil} {niveau_} est refusé (dans le bac)",
                     ok is False and "XDG_RUNTIME_DIR" in raison, raison)
    finally:
        sous_agents.bac.disponible = garde_disponible
        if garde_xdg:
            os.environ["XDG_RUNTIME_DIR"] = garde_xdg

    # ------------------------------------------ 3-5. la pipeline du serveur
    return pipeline()


def pipeline():
    racine = tempfile.mkdtemp(prefix="obsia-bac-niveau-")
    coffre = os.path.join(racine, "coffre")
    donnees = os.path.join(racine, "donnees")
    binaires = os.path.join(racine, "bin")
    journal = os.path.join(racine, "journal.jsonl")
    agents = os.path.join(coffre, "OBSIA", "IA", "agents")
    fiches = os.path.join(coffre, "OBSIA", "IA", "MCP")
    # La clé d'abonnement de vibe (2026-11-18) : le service la lit dans le
    # `~/.vibe/.env` du HOME — factice ici, valeur inventée, jamais la vraie.
    # Sans elle, un vibe en bac est refusé avec le message qui dit où la
    # ranger : c'est le comportement, pas un accident du test.
    os.makedirs(os.path.join(racine, ".vibe"), exist_ok=True)
    with open(os.path.join(racine, ".vibe", ".env"), "w", encoding="utf-8") as f:
        f.write("MISTRAL_API_KEY=factice-du-test-jamais-vraie\n")
    for d in (agents, fiches, donnees, binaires, os.path.join(coffre, "OBSIA", "scripts"),
              os.path.join(coffre, "OBSIA", "IA", "system"),
              os.path.join(coffre, "EN-VRAC")):
        os.makedirs(d, exist_ok=True)
    with open(os.path.join(coffre, "AGENTS.md"), "w", encoding="utf-8") as f:
        f.write("CONTRAT-AGENTS\n")
    with open(os.path.join(coffre, "OBSIA", "IA", "system", "VAULT-CONTRACT.md"), "w",
              encoding="utf-8") as f:
        f.write("noyau de test\n")
    with open(os.path.join(coffre, "OBSIA", "scripts", "generer_prompt.py"), "w",
              encoding="utf-8") as f:
        f.write("import sys, os\nargs = sys.argv\n"
                "ok = '--poche' in args and '--racine' in args and os.path.isfile("
                "os.path.join(args[args.index('--racine') + 1], 'IA', 'system', "
                "'VAULT-CONTRACT.md'))\n"
                "print('CONTRAT-POCHE-77') if ok else sys.exit(1)\n")
    with open(os.path.join(agents, "assistant.md"), "w", encoding="utf-8") as f:
        f.write(f"---\nname: assistant\ndescription: assistant\nread_only: false\n"
                f"mcp:\n  - {OUTIL}\n---\n\nFICHE-ASSISTANT.\n")
    with open(os.path.join(agents, "visionnaire.md"), "w", encoding="utf-8") as f:
        f.write(f"---\nname: visionnaire\ndescription: visionnaire\nread_only: false\nmcp: []\n"
                f"---\n\nFICHE-VISIONNAIRE.\n")
    with open(os.path.join(fiches, f"{OUTIL}.md"), "w", encoding="utf-8") as f:
        f.write(f"---\nkind: mcp\nname: {OUTIL}\ndescription: sous-agent\n"
                f"transport: http\npermission: elevated\n---\n")
    with open(os.path.join(fiches, "mcp.example.json"), "w", encoding="utf-8") as f:
        json.dump({"mcpServers": {
            OUTIL: {"type": "http", "url": "http://127.0.0.1:8081/mcp",
                    "headers": {"Authorization": "Bearer ${OBSIA_UI_TOKEN}"}},
        }}, f)
    # Les faux ponts : opencode (hors bac en confiance) et vibe (toujours bac)
    # — pour vibe, le pont est `vibe-acp`, un autre binaire (mesuré).
    for nom in ("opencode", "vibe", "vibe-acp"):
        lignes = ["os.environ['FAKE_ACP_JOURNAL'] = %r\n" % journal,
                  "os.environ['FAKE_ACP_EVENEMENTS'] = %r\n" % (journal + ".evenements"),
                  "os.environ['FAKE_ACP_JOURNAL_ENV'] = '1'\n",
                  "sys.path.insert(0, %r)\n" % ICI,
                  "import fake_agent_acp\nfake_agent_acp.main()\n"]
        if nom.startswith("vibe"):
            lignes.insert(0, "os.environ['FAKE_ACP_MODES'] = 'ask,accept-edits'\n")
        with open(os.path.join(binaires, nom), "w", encoding="utf-8") as f:
            f.write(f"#!{sys.executable}\nimport os, sys\n" + "".join(lignes))
        os.chmod(os.path.join(binaires, nom), 0o755)

    os.environ.update({
        "OBSIA_UI_TOKEN": "jeton-bn", "OBSIA_VAULT_PATH": coffre,
        "OBSIA_UI_HOST": "127.0.0.1", "OBSIA_UI_PORT": "0",
        "OBSIA_UI_DATA": donnees, "HOME": racine,
        "OBSIA_UI_WORKTREES": os.path.join(racine, "worktrees"),
        # Les faux ponts gardent la tête du PATH ; le reste suit l'ambiant :
        # le runner de la CI garde node et chromium hors de /usr/bin
        # (setup-node les met dans /opt/hostedtoolcache), et l'épreuve de
        # page en a besoin.
        "PATH": binaires + os.pathsep + os.environ.get("PATH", "/usr/bin:/bin"),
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
        conn.request(methode, f"{chemin}?token=jeton-bn", body=data,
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
        st = None
        for _ in range(200):
            st, _ = appel("POST", f"/sessions/{sid}/tours", {"instruction": texte})
            if st != 409:
                return st
            time.sleep(0.05)
        return st

    def carte(t):
        return t.get("sous_agent") or {}

    def decider(sid, t, corps):
        return appel("POST", f"/sessions/{sid}/sous-agent/{carte(t).get('id')}", corps)

    def accorder(sid, essais=900):
        """Une écriture ou commande en attente reçoit la réponse de la personne."""
        vues = set()
        for _ in range(essais):
            t = dernier_tour(sid)
            for e in carte(t).get("ecritures") or []:
                if e.get("etat") == "attente" and e.get("id") not in vues:
                    vues.add(e.get("id"))
                    appel("POST",
                          f"/sessions/{sid}/sous-agent/{carte(t).get('id')}"
                          f"/ecritures/{e.get('id')}", {"accorde": True})
            if carte(t).get("statut") == "termine":
                return t
            time.sleep(0.05)
        return dernier_tour(sid)

    def lus():
        try:
            with open(journal, encoding="utf-8") as f:
                return [json.loads(l) for l in f if l.strip()]
        except FileNotFoundError:
            return []

    def cible(sid, etiquette_marque, nom_version, temoin):
        """Un tour : l'agent appelle l'outil, la carte est validée, le faux
        sous-agent demande à écrire `temoin`. Rend la carte terminée."""
        os.environ["FAKE_ACP_SOUS_ECRIT"] = temoin
        os.environ["FAKE_ACP_APPEL"] = json.dumps(
            {"tache": "Écris le témoin.", "chemins": [], "version": nom_version},
            ensure_ascii=False)
        lancer_tour(sid)
        t = attendre(sid, lambda t: carte(t).get("statut") == "proposee")
        decider(sid, t, {"decision": "valider"})
        t = accorder(sid)
        os.environ.pop("FAKE_ACP_SOUS_ECRIT", None)
        os.environ.pop("FAKE_ACP_APPEL", None)
        return t

    def journal_du_sous_agent():
        """La dernière session/new d'un sous-agent : son environnement et son
        dossier de travail — pas ceux de l'agent appelant (même binaire)."""
        sous = [j for j in lus() if "mcpServers" in j and j.get("_cwd") != coffre]
        return sous[-1] if sous else {}

    vraie_commande = _bac.commande
    try:
        demarrer()
        # L'agent appelant (opencode, conversation normale).
        _, v_app = appel("POST", "/versions",
                         {"nom": "assistant (oc)", "agent": "assistant",
                          "outil": "acp:opencode", "modele": ""})
        appel("POST", f"/versions/{v_app['id']}/mcp", {"mcp": [OUTIL]})
        # Les sous-agents : confiance (hors bac), prudent (dans le bac),
        # vibe confiance (dans le bac — il n'en sort jamais).
        st_e, v_editeur = appel("POST", "/versions",
                             {"nom": "éditeur", "agent": "visionnaire",
                              "outil": "acp:opencode", "modele": "",
                              "niveau": "confiance", "catalogue": "sous-agent"})
        st_p, v_prudent = appel("POST", "/versions",
                             {"nom": "prudent", "agent": "visionnaire",
                              "outil": "acp:opencode", "modele": "",
                              "niveau": "prudent", "catalogue": "sous-agent"})
        st_v, v_veille = appel("POST", "/versions",
                            {"nom": "veille", "agent": "visionnaire",
                             "outil": "acp:vibe", "modele": "",
                             "niveau": "confiance", "catalogue": "sous-agent"})
        verifier("création des versions (éditeur, prudent, veille)",
                 st_e == 201 and st_p == 201 and st_v == 201,
                 f"statuses {st_e} {st_p} {st_v} ; {v_editeur} {v_prudent} {v_veille}")
        # GET /versions publie le bac de chaque version du catalogue.
        _, corps = appel("GET", "/versions")
        par_nom = {v["nom"]: v for v in corps.get("versions", [])}
        verifier("GET /versions dit « au_bac: false » pour un sous-agent de confiance",
                 par_nom.get("éditeur", {}).get("au_bac") is False,
                 json.dumps(par_nom.get("éditeur", {}), ensure_ascii=False)[:200])
        verifier("GET /versions dit « au_bac: true » pour un sous-agent prudent",
                 par_nom.get("prudent", {}).get("au_bac") is True,
                 json.dumps(par_nom.get("prudent", {}), ensure_ascii=False)[:200])
        verifier("GET /versions dit « au_bac: true » pour vibe, même de confiance",
                 par_nom.get("veille", {}).get("au_bac") is True,
                 json.dumps(par_nom.get("veille", {}), ensure_ascii=False)[:200])

        _, s = appel("POST", "/sessions", {"version": v_app["id"]})
        etiquettes = []

        def commande_notee(cible, **clefs):
            etiquettes.append(clefs.get("etiquete", ""))
            return vraie_commande(cible, **clefs)
        _bac.commande = commande_notee

        # La carte dit le bac **par version**, avant même la validation.
        os.environ["FAKE_ACP_APPEL"] = json.dumps(
            {"tache": "Fais-le.", "chemins": [], "version": "éditeur"},
            ensure_ascii=False)
        lancer_tour(s["id"])
        t = attendre(s["id"], lambda t: carte(t).get("statut") == "proposee")
        sur_carte = {v["id"]: v for v in carte(t).get("versions", [])}
        verifier("la carte dit « bac: false » pour un sous-agent de confiance",
                 sur_carte.get(v_editeur["id"], {}).get("bac") is False,
                 json.dumps(sur_carte.get(v_editeur["id"], {}), ensure_ascii=False)[:200])
        verifier("la carte dit « bac: true » pour un sous-agent prudent",
                 sur_carte.get(v_prudent["id"], {}).get("bac") is True,
                 json.dumps(sur_carte.get(v_prudent["id"], {}), ensure_ascii=False)[:200])
        verifier("la carte dit « reseau: direct » hors bac et « relais » dans le bac",
                 sur_carte.get(v_editeur["id"], {}).get("reseau") == "direct"
                 and sur_carte.get(v_prudent["id"], {}).get("reseau") == "relais",
                 json.dumps({k: v.get("reseau") for k, v in sur_carte.items()}))
        decider(s["id"], t, {"decision": "refuser"})
        attendre(s["id"], lambda tour: carte(tour).get("statut") in ("refusee",), essais=100)
        os.environ.pop("FAKE_ACP_APPEL", None)

        # ========================= un hors bac de confiance écrit dans un
        # worktree de son agent, et nulle part dans le coffre (O2).
        _, s1 = appel("POST", "/sessions", {"version": v_app["id"]})
        temoin_vrac = os.path.join(coffre, "EN-VRAC", "temoin.md")
        t = cible(s1["id"], "-", "éditeur", temoin_vrac)
        verifier("un sous-agent de confiance hors bac n'écrit pas dans EN-VRAC/, et rien n'est proposé",
                 not os.path.exists(temoin_vrac) and carte(t).get("statut") == "termine"
                 and not carte(t).get("ecritures"),
                 f"carte={carte(t)}"[:300])
        _, s1 = appel("POST", "/sessions", {"version": v_app["id"]})
        temoin_zone = os.path.join(racine, "worktrees", "visionnaire-essai", "temoin.md")
        os.makedirs(os.path.dirname(temoin_zone), exist_ok=True)
        t = cible(s1["id"], "-", "éditeur", temoin_zone)
        verifier("un sous-agent de confiance hors bac écrit dans un worktree de son agent",
                 os.path.exists(temoin_zone),
                 f"{temoin_zone} absent ; carte={carte(t).get('statut')}")
        j = journal_du_sous_agent()
        with open(journal + ".evenements", encoding="utf-8") as f:
            recus = [e["texte"] for e in map(json.loads, f)
                     if e["nature"] == "session/prompt" and e["pid"] == j.get("_pid")]
        verifier("hors bac : la consigne reçue nomme ce worktree",
                 any(f"- {os.path.realpath(os.path.dirname(temoin_zone))}\n" in r for r in recus), str(recus)[:600])
        verifier("hors bac : aucun proxy de relais dans l'environnement du sous-agent",
                 not any(k in (j.get("_env") or {}) for k in ("HTTP_PROXY", "HTTPS_PROXY",
                                                              "http_proxy", "https_proxy")),
                 json.dumps(j.get("_env"), ensure_ascii=False)[:300])
        permission = json.loads((j.get("_env_opencode") or "{}")).get("permission") or {}
        verifier("hors bac, la barrière du niveau reste : write à ask",
                 permission.get("write") == "ask", json.dumps(permission))

        # ========================= un prudent garde le bac (et donc le relais)
        _, s2 = appel("POST", "/sessions", {"version": v_app["id"]})
        os.environ["FAKE_ACP_APPEL"] = json.dumps(
            {"tache": "Rapporte.", "chemins": [], "version": "prudent"},
            ensure_ascii=False)
        lancer_tour(s2["id"])
        t = attendre(s2["id"], lambda tour: carte(tour).get("statut") == "proposee")
        decider(s2["id"], t, {"decision": "valider"})
        attendre(s2["id"], lambda tour: carte(tour).get("statut") == "termine")
        os.environ.pop("FAKE_ACP_APPEL", None)
        j = journal_du_sous_agent()
        verifier("un sous-agent prudent reçoit le relais (proxy) : il est dans le bac",
                 (j.get("_env") or {}).get("HTTPS_PROXY", "").startswith("http://"),
                 json.dumps(j.get("_env"), ensure_ascii=False)[:300])

        # ============== vibe, même de confiance : aucun fichier écrit
        _, s3 = appel("POST", "/sessions", {"version": v_app["id"]})
        # (a) dans un worktree de l'agent : refusée, il n'est pas inscriptible
        # depuis le bac.
        temoin_dehors = os.path.join(racine, "worktrees", "visionnaire-essai", "hors-veille.md")
        t = cible(s3["id"], "-", "veille", temoin_dehors)
        verifier("vibe de confiance dans le bac : une écriture dans un worktree est refusée",
                 not os.path.exists(temoin_dehors),
                 f"{temoin_dehors} existe ! carte={carte(t).get('statut')}")
        # (b) dans l'ancien dossier ouvert de la version : refusée (O2).
        openness_x = os.path.join(coffre, "EN-VRAC", "veille", "dedans.md")
        t = cible(s3["id"], "-", "veille", openness_x)
        verifier("vibe de confiance dans le bac : une écriture dans EN-VRAC/ est refusée",
                 not os.path.exists(openness_x),
                 f"{openness_x} existe ! ; carte={carte(t).get('statut')} "
                 f"ecritures={[e.get('etat') for e in carte(t).get('ecritures', [])]}")
        j = journal_du_sous_agent()
        verifier("vibe dans le bac reçoit le relais (proxy)",
                 (j.get("_env") or {}).get("HTTPS_PROXY", "").startswith("http://"),
                 json.dumps(j.get("_env"), ensure_ascii=False)[:300])
        verifier("vibe dans le bac reçoit la clé d'abonnement (présence seule, jamais la valeur)",
                 j.get("_cle_vibe") is True, j.get("_cle_vibe"))

        # ============== sans la clé : refus dit sur la carte, jamais un
        # plantage (décision du 2026-11-18). Fichier retiré du HOME factice —
        # la carte doit dire où la ranger, pas « Missing API key » de vibe.
        os.remove(os.path.join(racine, ".vibe", ".env"))
        temoin_sans = os.path.join(coffre, "EN-VRAC", "veille", "sans-cle.md")
        os.environ["FAKE_ACP_APPEL"] = json.dumps(
            {"tache": "Écris le témoin.", "chemins": [], "version": "veille"},
            ensure_ascii=False)
        lancer_tour(s3["id"])
        t = attendre(s3["id"], lambda t: carte(t).get("statut") == "proposee")
        decider(s3["id"], t, {"decision": "valider"})
        t = attendre(s3["id"], lambda tour: carte(tour).get("statut") == "erreur", essais=60)
        derniere = carte(t)
        os.environ.pop("FAKE_ACP_APPEL", None)
        verifier("vibe en bac sans la clé : refus clair sur la carte, pas de plante",
                 "vibe --setup" in str(derniere.get("compte_rendu"))
                 and "MISTRAL_API_KEY" in str(derniere.get("compte_rendu")),
                 (derniere.get("statut"), str(derniere.get("compte_rendu"))[:150]))
        verifier("vibe en bac sans la clé : rien n'a été écrit",
                 not os.path.exists(temoin_sans))
        from obsia_ui import relais
        verifier("chaque départ au bac a son étiquette au relais : sa version, et un lancement à lui",
                 len(etiquettes) >= 2 and len(set(etiquettes)) == len(etiquettes)
                 and all(relais.LANCEMENT.search(e) and relais.LANCEMENT.sub("", e) in ("prudent", "veille") for e in etiquettes),
                 str(etiquettes))
    finally:
        _bac.commande = vraie_commande
        arreter()
        for cle in ("FAKE_ACP_SOUS_ECRIT", "FAKE_ACP_APPEL", "FAKE_ACP_MODES"):
            os.environ.pop(cle, None)

    # -------------------------------------------- 6. la carte le dit à l'écran
    # Le harnais de page (node) rejoue le scénario « bac selon le niveau » :
    # la mention du bac sur la carte est **par version**.
    import shutil as _shutil
    import subprocess
    node = _shutil.which("node")
    verifier("node est là (requis pour l'épreuve de page)", bool(node))
    if node:
        sortie = subprocess.run(
            [node, os.path.join(ICI, "harnais_page.mjs"),
             os.path.join(RACINE, "obsia_ui", "static", "app.html")],
            capture_output=True, text=True, timeout=180, cwd=RACINE)
        brut = sortie.stdout
        debut = brut.find("{")
        rapport = json.loads(brut[debut:]) if debut >= 0 else {}
        du_scenario = [v for v in rapport.get("verifications", [])
                       if v.get("scenario") == "bac selon le niveau"]
        tombees = [v["nom"] for v in du_scenario if not v.get("ok")]
        reussies = {v["nom"] for v in du_scenario if v.get("ok")}
        for nom in ("la version prudente dit « Dans le bac (coffre en lecture, "
                    "aucun fichier écrit, réseau par le relais) »",
                    "la version de confiance dit « Hors bac (écrit dans les "
                    "worktrees de son agent, jamais dans le coffre, réseau direct) »"):
            verifier(nom, nom in reussies, " ; ".join(tombees), )

    print()
    if ECHECS:
        print(f"{len(ECHECS)} échec(s) : {', '.join(ECHECS)}")
        return 1
    print("Toutes les vérifications passent.")
    return 0


if __name__ == "__main__":
    issue = main()
    sys.exit(1 if ECHECS else (issue or 0))
