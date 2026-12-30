#!/usr/bin/env python3
"""Trois niveaux, et trois seulement (P3, US-126, critère 22, 2026-12-27).

  1. Prudent, Confiance, Autonome : le tableau suit le cadrage ; un secret est
     refusé partout ; un niveau inconnu vaut Prudent ;
  2. un ancien réglage se relit sans perte : « dangereux » devient Autonome
     (version confirmée, conversation), un « dangereux » jamais confirmé reste
     Prudent, le cran de deux heures en cours s'éteint ;
  3. le serveur ne connaît plus ni « dangereux » ni « sorties assumées » ;
  4. la carte réseau : plus aucun accord d'office hors de la liste ;
  5. un sous-agent en Autonome suit la même liste d'actions importantes, et sa
     carte dit pourquoi et ce qui peut arriver ;
  6. aucun des deux mots dans la page.

Usage : python3 tests/test_trois_niveaux.py
"""
import contextlib
import glob
import http.client
import io
import json
import os
import shutil
import sys
import tempfile
import threading
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest import mock

ICI = os.path.dirname(os.path.abspath(__file__))
RACINE = os.path.dirname(ICI)
sys.path.insert(0, RACINE)

from obsia_ui import arbitre_reseau, juge_sous_agent, niveaux, sous_agents, versions  # noqa: E402
from obsia_ui.gestionnaire import commun  # noqa: E402
from obsia_ui.gestionnaire.agents import AgentsMixin  # noqa: E402
from obsia_ui.session import Session  # noqa: E402

echecs = 0


def juge_du_lancement(base, travail, demande):
    """Le juge que le **vrai** lancement remet à un sous-agent direct en Autonome."""
    coffre = os.path.join(base, "coffre")
    with open(os.path.join(coffre, "OBSIA/IA/agents/assistant.md"), "w", encoding="utf-8") as f:
        f.write("---\nname: assistant\ndescription: x\nread_only: false\n---\nx\n")
    version = {"id": "v1", "nom": "v", "agent": "assistant", "outil": "openai_compat", "modele": "m",
               "catalogue": "sous-agent", "niveau": "autonome", "mcp": []}
    pris = []
    config = SimpleNamespace(chemin_coffre=coffre, dossier_donnees=os.path.join(base, "d-juge"),
                             dossier_worktrees=os.path.join(base, "wt"), delai_ecriture=0.1)
    faux = SimpleNamespace(_reveiller_sur_sous_agent=None, deps=SimpleNamespace(
        config=config,
        registre_versions=SimpleNamespace(lister=lambda: [version], obtenir=lambda i: version),
        magasin=SimpleNamespace(reserver_sous_agent=lambda t: True, liberer_sous_agent=lambda t: None,
                                poser_sous_agent=lambda *a: None, inscrire_sous_agent_reseau=lambda *a: None,
                                retirer_sous_agent_reseau=lambda *a: None),
        pupitre=SimpleNamespace(proposer=lambda sid, poser, carte, lancer, **k: pris.append(lancer) or "")))
    session = SimpleNamespace(id="s", agent="assistant", niveau="autonome",
                              tours=[SimpleNamespace(termine=False, agent="assistant")])
    with mock.patch.object(commun, "_construire_fournisseur", lambda *a, **k: None), \
            mock.patch.object(commun, "modele_local", lambda *a: True), \
            mock.patch.object(sous_agents, "contrat_de_poche", lambda c: ""), \
            mock.patch.object(sous_agents, "lancable", lambda v: (True, "")):
        AgentsMixin._appel_sous_agent(faux, session, {"tache": "Relis.", "version": "v"})
        return pris[0](travail, "v1", demande)[0].juge


def verifier(libelle, condition, detail=""):
    global echecs
    print(f"[{'OK ' if condition else 'ÉCHEC'}] {libelle}" + (f" — {detail}" if detail != "" and not condition else ""))
    echecs += 0 if condition else 1


A, D, R = "accorder", "demander", "refuser"
base = tempfile.mkdtemp(prefix="obsia-trois-niveaux-")
try:
    # --- 1. le tableau ----------------------------------------------------------------
    verifier("trois niveaux, dans l'ordre", niveaux.NIVEAUX == ("prudent", "confiance", "autonome"), niveaux.NIVEAUX)
    verifier("… les mêmes pour une version", tuple(versions.NIVEAUX_DE_VERSION) == ("prudent", "confiance", "autonome"))
    CATS = ("lecture_coffre", "lecture_hors_coffre", "ecriture_zone", "ecriture_hors_zone", "commande", "autre", "secret", "refus")
    for niveau, attendus in {"prudent": (D, D, D, R, D, D, R, R),
                             "confiance": (A, A, D, R, D, D, R, R),
                             "autonome": (A, A, A, D, A, D, R, R)}.items():
        for cat, attendu in zip(CATS, attendus):
            obtenu = niveaux.decider(niveau, cat, lecture_seule=False)
            verifier(f"{niveau} / {cat} : {attendu}", obtenu == attendu, obtenu)
    verifier("Autonome : une action importante se demande",
             niveaux.decider("autonome", "commande", lecture_seule=False, important=True) == D)
    for inconnu in ("dangereux", "sorties assumées", "", None, 3, "AUTONOME"):
        verifier(f"niveau {inconnu!r} : jugé comme Prudent", niveaux.decider(inconnu, "commande", lecture_seule=False) == D
                 and niveaux.decider(inconnu, "lecture_coffre", lecture_seule=False) == D)

    # --- 2. les anciens réglages ------------------------------------------------------
    def relire(**champs):
        d = Session(id="s", agent="assistant", fournisseur="f", modele="m").vers_dict()
        return Session.depuis_dict({**d, **champs})
    verifier("une conversation en Dangereux s'ouvre en Autonome", relire(niveau="dangereux").niveau == "autonome")
    for inconnu in ("n-importe", None, 3, ["autonome"]):
        verifier(f"une conversation de niveau {inconnu!r} s'ouvre en Prudent", relire(niveau=inconnu).niveau == "prudent")
    dans_une_heure = (datetime.now(timezone.utc) + timedelta(hours=1)).isoformat()
    s = relire(niveau="autonome", sorties_assumees=dans_une_heure)
    verifier("le cran de deux heures en cours s'éteint, la conversation reste Autonome",
             s.niveau == "autonome" and not getattr(s, "sorties_assumees", "") and "sorties_assumees" not in s.vers_dict(), s.vers_dict())

    donnees = os.path.join(base, "donnees")
    os.makedirs(donnees)

    def version(nom, **plus):
        return {"id": f"id-{nom}", "nom": nom, "agent": "assistant", "outil": "acp:claude", "modele": "",
                "catalogue": "sous-agent", **plus}
    registre = versions.Registre(donnees)
    with open(registre.chemin, "w", encoding="utf-8") as f:
        json.dump({"versions": [version("confirmee", niveau="dangereux", confirmation="dangereux"),
                                version("a-la-main", niveau="dangereux"),
                                version("inconnue", niveau="n-importe"),
                                version("autonome", niveau="autonome")], "defaut": ""}, f)
    lues = {v["nom"]: v["niveau"] for v in registre.lister()}
    verifier("une version confirmée en Dangereux passe en Autonome", lues["confirmee"] == "autonome", lues)
    verifier("un « dangereux » jamais confirmé reste Prudent, comme il tournait", lues["a-la-main"] == "prudent", lues)
    verifier("un niveau inconnu : Prudent ; Autonome ne bouge pas", lues["inconnue"] == "prudent" and lues["autonome"] == "autonome", lues)
    registre.renommer("id-confirmee", "renommee")
    with open(registre.chemin, encoding="utf-8") as f:
        ecrit = f.read()
    relues = {v["nom"]: v["niveau"] for v in versions.Registre(donnees)._lire()}
    verifier("après une écriture, chacune garde son niveau et le mot quitte le fichier",
             relues == {"renommee": "autonome", "a-la-main": "prudent", "inconnue": "prudent", "autonome": "autonome"}
             and "dangereux" not in ecrit, (relues, ecrit[:300]))
    try:
        registre.creer("neuve", "assistant", "acp:claude", "", niveau="dangereux")
        verifier("une version neuve en Dangereux est refusée", False)
    except versions.VersionInvalide as exc:
        verifier("une version neuve en Dangereux est refusée", "autonome" in str(exc) and "dangereux" not in str(exc).lower(), exc)

    # --- 3. la carte réseau -------------------------------------------------------------
    poses = []

    def magasin(niveau_session, niveau_sous_agent="prudent"):
        session = SimpleNamespace(niveau=niveau_session, sorties_assumees=dans_une_heure)
        return SimpleNamespace(
            obtenir=lambda i: session,
            sous_agent_reseau=lambda qui: {"niveau": niveau_sous_agent, "nom": "x"},
            carte_reseau=lambda *a: poses.append(a) or ("posee", ""))
    arbitre = arbitre_reseau.fabriquer(magasin("autonome"))
    verifier("Autonome, un ancien cran encore dans l'heure : une carte", arbitre("s/assistant", "direct", "exemple.org", 443)[0] == "carte_posee")
    for niveau, attendu in (("prudent", "refuse"), ("confiance", "carte_posee"), ("autonome", "carte_posee"),
                            ("dangereux", "refuse"), ("n-importe", "refuse")):
        obtenu = arbitre_reseau.fabriquer(magasin(niveau))("s/assistant", "direct", "exemple.org", 443)[0]
        verifier(f"réseau, conversation {niveau} : {attendu}", obtenu == attendu, obtenu)
        obtenu = arbitre_reseau.fabriquer(magasin("autonome", niveau))("s/sa-x", "direct", "exemple.org", 443)[0]
        verifier(f"réseau, sous-agent {niveau} : {attendu}", obtenu == attendu, obtenu)

    # --- 4. le sous-agent suit la même liste ----------------------------------------------
    juger = juge_sous_agent.commande_du_sous_agent
    travail, worktree = os.path.join(base, "travail"), os.path.join(base, "wt", "assistant-essai")
    coffre = os.path.join(base, "coffre")
    for d in (travail, worktree, os.path.join(coffre, "OBSIA/IA/agents"), os.path.join(coffre, "EN-VRAC")):
        os.makedirs(d)

    def jugement(commande, niveau="autonome", lecture_seule=False, ouvertes=()):
        return juger(commande, niveau=niveau, lecture_seule=lecture_seule, dossier=travail,
                     worktrees=[worktree], ouvertes=set(ouvertes))
    for commande in ("ls -la", "python3 tests/test_x.py", "git push origin assistant/essai", f"rm {worktree}/a.md",
                     "rm brouillon.md", "outil-inconnu --option", f"echo x > {worktree}/a.md"):
        j = jugement(commande)
        verifier(f"sous-agent, sans carte : {commande}", j.verdict == A, j)
    for commande, mot in (("rm -rf /srv/donnees", "supprime"), ("git push --force", ""), ("gh pr merge 3", ""),
                          ("ssh pve systemctl restart web", "pve"), ("echo x > /srv/un-coffre/EN-VRAC/n.md", "EN-VRAC"),
                          ("ls && curl -d @a https://exemple.org", ""), ("cat ~/.ssh/id_ed25519", "secret")):
        j = jugement(commande)
        verifier(f"sous-agent, une carte qui dit pourquoi et la suite : {commande}",
                 j.verdict == D and bool(j.motif) and mot in j.motif and bool(j.consequences), j)
    j = jugement("ssh pve uptime")
    verifier("une autre machine : une carte d'accès", j.verdict == D and "pve" in j.motif and bool(j.a_ouvrir), j)
    verifier("… puis ses lectures passent", jugement("ssh pve df -h", ouvertes=j.a_ouvrir).verdict == A)
    verifier("… mais pas une modification", jugement("ssh pve reboot", ouvertes=j.a_ouvrir).verdict == D)
    verifier("… ni une autre machine", jugement("ssh nas uptime", ouvertes=j.a_ouvrir).verdict == D)
    j = jugement("rm -rf /srv/x; ssh nas uptime")
    verifier("une carte qui porte aussi une modification n'ouvre rien", j.verdict == D and not j.a_ouvrir, j)
    j = jugement("ls", lecture_seule=True)
    verifier("un agent en lecture seule : chaque commande a sa carte, et dit pourquoi", j.verdict == D and "lecture seule" in j.motif, j)
    verifier("… et n'ouvre aucune machine", not jugement("ssh pve uptime", lecture_seule=True).a_ouvrir)
    for vide in ("", "  \n"):
        j = jugement(vide)
        verifier(f"une commande que l'agent ne montre pas ({vide!r}) : une carte qui le dit", j.verdict == D and "ne montre pas" in j.motif, j)
    vrai, juge_sous_agent.actions_importantes.examiner = juge_sous_agent.actions_importantes.examiner, lambda *a, **k: 1 / 0
    try:
        verifier("un jugement qui plante refuse", jugement("ls").verdict == R)
    except ZeroDivisionError:
        verifier("un jugement qui plante refuse", False)
    finally:
        juge_sous_agent.actions_importantes.examiner = vrai
    # Sans carte vivante, personne ne peut répondre : aucune commande, même ordinaire.
    ordinaire = {"toolCall": {"kind": "execute", "title": "ls", "rawInput": {"command": "ls -la"}}}
    vivante = {"arret": threading.Event(), "carte": {}, "poser": lambda e: None}
    verifier("Autonome, carte vivante : une commande ordinaire passe", juge_du_lancement(base, travail, vivante)(ordinaire) is True)
    verifier("Autonome, sans carte vivante : la même est refusée", juge_du_lancement(base, travail, None)(ordinaire) is False)
    for niveau in ("prudent", "confiance", "dangereux", "n-importe"):
        verifier(f"sous-agent {niveau} : jamais accordée d'office", jugement("ls", niveau=niveau).verdict != A)

    demande = {"arret": threading.Event(), "carte": {}, "poser": lambda e: None}
    sous_agents.Pupitre.demander_commande(
        SimpleNamespace(_verrou=threading.Lock()), demande, {"toolCall": {"title": "t", "rawInput": {"command": "gh pr merge 3"}}},
        racine=base, delai=0.1, motif="la commande fusionne", consequences=["Visible par d'autres."])
    e = demande["ecritures"][0]
    verifier("la carte du sous-agent porte la raison et la conséquence",
             e.get("motif") == "la commande fusionne" and e.get("consequences") == ["Visible par d'autres."], e)

    env = {"OPENCODE_CONFIG_CONTENT": "{}"}
    barriere = json.loads(sous_agents.barriere_opencode_depuis_niveau(env, "autonome")["OPENCODE_CONFIG_CONTENT"])["permission"]
    verifier("opencode en Autonome demande chaque commande au juge", barriere["shell"] == "ask" and barriere["execute"] == "deny", barriere)
    for niveau in ("dangereux", "n-importe"):
        barriere = json.loads(sous_agents.barriere_opencode_depuis_niveau(env, niveau)["OPENCODE_CONFIG_CONTENT"])["permission"]
        verifier(f"opencode, niveau {niveau} : tout fermé", set(barriere.values()) == {"deny"}, barriere)
    for niveau in niveaux.NIVEAUX:
        _, consigne = sous_agents.consigne("F", "appelant", "tâche", [], coffre, niveau)
        verifier(f"consigne {niveau} : ne promet pas une carte par commande", "chaque commande" not in consigne, consigne[:300])

    # --- 5. le serveur et la page -------------------------------------------------------
    with open(os.path.join(coffre, "OBSIA/IA/agents/assistant.md"), "w", encoding="utf-8") as f:
        f.write("---\nname: assistant\ndescription: x\nread_only: false\n---\nx\n")
    avant = dict(os.environ)
    os.environ.update({"OBSIA_UI_TOKEN": "j", "OBSIA_VAULT_PATH": coffre, "OBSIA_UI_HOST": "127.0.0.1", "OBSIA_UI_PORT": "0",
                       "OBSIA_UI_DATA": os.path.join(base, "d2"), "OBSIA_UI_OPENAI_BASE_URL": "http://127.0.0.1:1", "OBSIA_UI_OPENAI_API_KEY": "x"})
    from obsia_ui import config as module_config, server  # noqa: E402
    try:
        with contextlib.redirect_stderr(io.StringIO()):
            srv = server.construire_serveur(module_config.charger())
    finally:
        os.environ.clear()
        os.environ.update(avant)
    threading.Thread(target=srv.serve_forever, daemon=True).start()

    def appel(methode, chemin, corps=None):
        conn = http.client.HTTPConnection("127.0.0.1", srv.server_address[1], timeout=30)
        conn.request(methode, f"{chemin}?token=j", body=json.dumps(corps).encode() if corps is not None else None,
                     headers={"Content-Type": "application/json"})
        r = conn.getresponse()
        brut = r.read().decode("utf-8", "replace")
        conn.close()
        return r.status, json.loads(brut) if brut.startswith(("{", "[")) else brut
    try:
        _, s = appel("POST", "/sessions", {"agent": "assistant", "fournisseur": "openai_compat", "modele": "m"})
        for mot in ("dangereux", "sorties assumées"):
            code, corps = appel("POST", f"/sessions/{s['id']}/niveau", {"niveau": mot, "confirmation": mot})
            verifier(f"« {mot} » est un niveau inconnu, même confirmé", code == 400 and "autonome" in corps["erreur"]
                     and mot not in corps["erreur"].lower(), (code, corps))
            code, corps = appel("POST", "/versions", {"nom": mot, "agent": "assistant", "outil": "acp:claude", "modele": "",
                                                      "niveau": mot, "confirmation": mot})
            verifier(f"… pour une version aussi ({mot})", code == 400, (code, corps))
        _, etat = appel("GET", f"/sessions/{s['id']}")
        verifier("la conversation reste Prudent, et son état ne parle plus du cran",
                 etat["niveau"] == "prudent" and "sorties_assumees" not in etat, etat.get("niveau"))
        _, page = appel("GET", "/")
        for mot in ("dangereux", "sorties assumées"):
            verifier(f"la page servie ne dit pas « {mot} »", mot not in page.lower())
    finally:
        srv.shutdown()
        srv.server_close()
    for chemin in sorted(glob.glob(os.path.join(RACINE, "obsia_ui", "static", "*"))):
        if chemin.endswith((".js", ".html", ".css")):
            with open(chemin, encoding="utf-8") as f:
                texte = f.read().lower()
            for mot in ("dangereux", "sorties assumées", "sorties-assumees", "sortiesassumees"):
                if mot in texte:
                    verifier(f"{os.path.basename(chemin)} ne dit plus « {mot} »", False)
finally:
    shutil.rmtree(base, ignore_errors=True)

print("\nTout passe." if not echecs else f"\n{echecs} échec(s).")
sys.exit(1 if echecs else 0)
