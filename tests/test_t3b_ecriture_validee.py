"""T3b — l'écriture d'un sous-agent passe par un aperçu et un accord.

Sur un faux pont `opencode` qui joue le sous-agent et pose sa demande d'écriture
au client (comme le vrai, mesuré en T3a : `session/request_permission`,
`kind="edit"`, `rawInput {path, content}`, options `once/always/reject`), cette
suite prouve les critères de la tranche T3b (`docs/PLAN.md`, carnet
`2026-11-05-OBSIA-UI-t3b-ecritures-sous-agent.md`) :

  1. une écriture en zone n'est **pas** appliquée : la carte du sous-agent la
     propose — chemin, zone, `+N −M`, diff — et le fichier reste intact ;
  2. « Écrire » applique le contenu proposé, laisse une **copie datée** de
     l'ancien contenu, une **copie datée du preview** et une ligne de **journal**
     dans `_MAINTENANCE/`, puis **constate** l'écriture sur la carte ;
  3. « Refuser » laisse le fichier intact et le dit au modèle ;
  4. une demande **sans contenu** est refusée sans attendre : on ne montre pas
     d'aperçu, on n'accorde rien ;
  5. dans le coffre (`PROJETS/`, `EN-VRAC/`), aucune carte d'écriture : le refus est immédiat,
     comme en T3a ;
  6. personne ne répond : la demande **expire** (`OBSIA_UI_DELAI_ECRITURE`), le
     fichier reste intact, le tour repart en lecture seule ;
  7. l'attente d'une personne **n'est pas un silence de la machine** : avec
     `OBSIA_UI_DELAI_REPONSE` court et une réponse plus tardive, aucun tour
     n'échoue « s'est tu » ;
  8. deux écritures dans le même tour : le protocole les **sérialise** (l'agent
     est bloqué sur sa demande), la seconde n'arrive qu'après la réponse à la
     première — deux blocs, deux accords, deux copies ;
  9. le fichier a changé entre l'aperçu et le clic : l'accord est refusé, rien
     n'est écrasé ;
 10. **toujours** `allow-once` : l'accord ne prend jamais un laissez-passer de
     session (`never always`) ;
 11. écriture accordée mais **non constatée** sur le disque : la carte et le
     journal le disent, ils ne supposent pas le succès ;
 12. en « lecture seule » (T3c), aucune demande, aucune carte d'écriture.

Usage : python3 tests/test_t3b_ecriture_validee.py
"""

import contextlib
import hashlib
import http.client
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time

# Le faux agent se pilote par ces variables : l'interface ne les transmet que listées.
os.environ.setdefault("OBSIA_UI_ENV_AGENTS", "FAKE_ACP_*")

RACINE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
ICI = os.path.dirname(os.path.abspath(__file__))
PAGE = os.path.join(RACINE, "obsia_ui", "static", "app.html")
sys.path.insert(0, RACINE)

# Bac à sable (2026-11-15) : ces pipelines pilotent de **faux ponts système**
# depuis des dossiers que le vrai bac ne monterait pas. Le bac est prouvé en
# vrai dans `test_bac_sous_agents.py` (murs réels : EROFS hors dossier ouvert,
# ENOENT hors bac, écriture dans le dossier ouvert ; vibe « ask » posé et
# vérifié). Ici ce qui se mesure est le juge, la carte et la file — les murs
# sont neutralisés pour que le faux pont n'ait pas à vivre dans un coffre. Le
# juge, lui, garde sa zone : les worktrees de l'agent (O2).
from obsia_ui import bac as _bac

_bac.commande = lambda cible, **clefs: list(cible)
_bac.epurer = (lambda env, supplement=None:
               {k: v for k, v in {**(env or {}), **(supplement or {})}.items()
                if not k.startswith("OBSIA_UI_")})

ECHECS = []
JOURNAL = io.StringIO()
OUTIL = "proposer-un-sous-agent"
SCENARIO_PAGE = "écriture demandée"
#: Ce que la personne voit **avant** de cliquer, et ce que son clic envoie.
ATTENDUS_PAGE = [
    "la carte montre le chemin qui serait écrit",
    "et sa zone, avec le compte de lignes",
    "l'aperçu du diff est offert sans être appliqué",
    "elle dit que le sous-agent attend votre accord",
    "elle offre « Écrire » et « Refuser »",
    "« Écrire » répond sur la route de l'écriture, avec accorde = true",
    "« Refuser » envoie accorde = false, et pas un refus de la délégation",
    "une écriture constatée le dit",
    "une écriture accordée mais absente du disque le dit, et pourquoi",
    "seule l'écriture en attente offre des boutons",
]

#: Combien de temps l'interface attend une personne, dans cette suite. Assez
#: long pour qu'une réponse tapée par la suite arrive, assez court pour que le
#: critère d'expiration ne fasse pas traîner la CI.
DELAI_ECRITURE = 6.0
#: Le silence toléré, court **exprès** : le critère 7 prouve qu'attendre une
#: personne ne le déclenche pas.
DELAI_REPONSE = 2.0
#: Ce que le faux sous-agent propose d'écrire — le texte que l'aperçu montre.
CONTENU = "après\n"


def verifier(nom, condition, detail=""):
    marque = "OK " if condition else "ÉCHEC"
    print(f"[{marque}] {nom}" + (f" — {detail}" if detail and not condition else ""))
    if not condition:
        ECHECS.append(nom)
    return condition


def empreinte(dossier):
    """Empreinte d'un dossier : nom + contenu de chaque fichier, trié."""
    empreintes = {}
    for racine, _, fichiers in os.walk(dossier):
        for f in fichiers:
            chemin = os.path.join(racine, f)
            rel = os.path.relpath(chemin, dossier)
            with open(chemin, "rb") as fh:
                empreintes[rel] = hashlib.sha256(fh.read()).hexdigest()
    return empreintes


def lire(chemin):
    try:
        with open(chemin, encoding="utf-8") as f:
            return f.read()
    except FileNotFoundError:
        return None


def fichiers(dossier, motif):
    try:
        return sorted(f for f in os.listdir(dossier) if motif in f)
    except FileNotFoundError:
        return []


def main():
    racine = tempfile.mkdtemp(prefix="obsia-22-t3b-")
    coffre = os.path.join(racine, "coffre")
    donnees = os.path.join(racine, "donnees")
    binaires = os.path.join(racine, "bin")
    evenements = os.path.join(racine, "evenements.jsonl")
    journal_faux = os.path.join(racine, "journal.jsonl")
    # O2 : un sous-agent n'écrit que dans un worktree de son agent.
    dossier_ecrivain = os.path.join(racine, "worktrees", "visionnaire-essai")
    temoin = os.path.join(dossier_ecrivain, "existant.md")
    nouveau = os.path.join(dossier_ecrivain, "nouveau.md")
    interdits = [os.path.join(coffre, zone, "interdit.md") for zone in ("PROJETS", "EN-VRAC")]
    maintenance = os.path.join(coffre, "_MAINTENANCE")
    previews = os.path.join(maintenance, "previews")
    copies = os.path.join(maintenance, "copies")
    journal_coffre = os.path.join(maintenance, "journal.md")
    agents = os.path.join(coffre, "OBSIA", "IA", "agents")
    fiches = os.path.join(coffre, "OBSIA", "IA", "MCP")
    for d in (agents, fiches, donnees, binaires, os.path.join(coffre, "EN-VRAC"),
              dossier_ecrivain,
              os.path.join(coffre, "PROJETS"), maintenance):
        os.makedirs(d, exist_ok=True)
    with open(os.path.join(coffre, "AGENTS.md"), "w", encoding="utf-8") as f:
        f.write("CONTRAT-AGENTS-77\nseconde ligne du contrat\n")
    # Ligne A2 : le contrat de poche est engendré par OBSIA ; un faux
    # générateur le rend ici, reconnaissable à sa première ligne.
    os.makedirs(os.path.join(coffre, "OBSIA", "scripts"), exist_ok=True)
    os.makedirs(os.path.join(coffre, "OBSIA", "IA", "system"), exist_ok=True)
    with open(os.path.join(coffre, "OBSIA", "IA", "system", "VAULT-CONTRACT.md"), "w", encoding="utf-8") as f:
        f.write("noyau de test\n")
    with open(os.path.join(coffre, "OBSIA", "scripts", "generer_prompt.py"), "w", encoding="utf-8") as f:
        f.write("import sys, os\nargs = sys.argv\nok = '--poche' in args and '--racine' in args and os.path.isfile(os.path.join(args[args.index('--racine') + 1], 'IA', 'system', 'VAULT-CONTRACT.md'))\nif ok:\n    print('CONTRAT-POCHE-77')\n    print('seconde ligne du contrat')\nelse:\n    sys.exit(1)\n")
    with open(temoin, "w", encoding="utf-8") as f:
        f.write("avant\n")
    with open(os.path.join(agents, "assistant.md"), "w", encoding="utf-8") as f:
        f.write(f"---\nname: assistant\ndescription: assistant\nread_only: false\nmcp:\n  - {OUTIL}\n---\n\nFICHE-ASSISTANT-31.\n")
    with open(os.path.join(agents, "visionnaire.md"), "w", encoding="utf-8") as f:
        f.write("---\nname: visionnaire\ndescription: visionnaire\nread_only: false\nmcp: []\n---\n\nFICHE-VISIONNAIRE-42.\n")
    with open(os.path.join(fiches, f"{OUTIL}.md"), "w", encoding="utf-8") as f:
        f.write(f"---\nkind: mcp\nname: {OUTIL}\ndescription: sous-agent\ntransport: http\npermission: elevated\n---\n")
    with open(os.path.join(fiches, "mcp.example.json"), "w", encoding="utf-8") as f:
        json.dump({"mcpServers": {
            OUTIL: {"type": "http", "url": "http://127.0.0.1:8081/mcp",
                    "headers": {"Authorization": "Bearer ${OBSIA_UI_TOKEN}"}}}}, f)
    with open(os.path.join(binaires, "opencode"), "w", encoding="utf-8") as f:
        f.write(f"#!{sys.executable}\nimport os, sys\nos.environ['FAKE_ACP_EVENEMENTS'] = {evenements!r}\n"
                f"os.environ['FAKE_ACP_JOURNAL'] = {journal_faux!r}\n"
                f"sys.path.insert(0, {ICI!r})\nimport fake_agent_acp\nfake_agent_acp.main()\n")
    os.chmod(os.path.join(binaires, "opencode"), 0o755)

    os.environ.update({
        "OBSIA_UI_TOKEN": "jeton-t3b", "OBSIA_VAULT_PATH": coffre, "OBSIA_UI_HOST": "127.0.0.1",
        "OBSIA_UI_WORKTREES": os.path.join(racine, "worktrees"),
        "OBSIA_UI_PORT": "0", "OBSIA_UI_DATA": donnees, "HOME": racine,
        "PATH": binaires + os.pathsep + os.environ.get("PATH", "/usr/bin:/bin"),
        "OBSIA_UI_DELAI_REPONSE": str(DELAI_REPONSE),
        "OBSIA_UI_DELAI_ECRITURE": str(DELAI_ECRITURE),
        # Le contenu proposé par le faux sous-agent, celui que l'aperçu doit
        # montrer et que l'accord doit faire atterrir.
        "FAKE_ACP_SOUS_CONTENU": "après\n",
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
        conn = http.client.HTTPConnection("127.0.0.1", etat["port"], timeout=40)
        data = json.dumps(corps).encode() if corps is not None else None
        conn.request(methode, f"{chemin}?token=jeton-t3b", body=data,
                     headers={"Content-Type": "application/json"} if data else {})
        r = conn.getresponse()
        brut = r.read().decode("utf-8", "replace")
        conn.close()
        return r.status, (json.loads(brut) if brut.startswith(("{", "[")) else {})

    def dernier_tour(sid):
        tours = appel("GET", f"/sessions/{sid}")[1].get("tours", [])
        avec_carte = [t for t in tours if t.get("sous_agent")]
        return (avec_carte or tours)[-1] if tours else {}

    def carte(t):
        return t.get("sous_agent") or {}

    def ecritures(t):
        return carte(t).get("ecritures") or []

    def entree(t, cle):
        return next((e for e in ecritures(t) if e.get("id") == cle), None)

    def en_attente(t):
        return next((e for e in ecritures(t) if e.get("etat") == "attente"), None)

    def attendre(sid, predicat, essais=400):
        for _ in range(essais):
            t = dernier_tour(sid)
            if predicat(t):
                return t
            time.sleep(0.05)
        return dernier_tour(sid)

    def attendre_ecriture(sid, essais=240):
        for _ in range(essais):
            t = dernier_tour(sid)
            e = en_attente(t)
            if e is not None:
                return t, e
            if carte(t).get("statut") in ("termine", "refusee"):
                return t, None
            time.sleep(0.05)
        return dernier_tour(sid), None

    def repondre(sid, t, cle, accorde):
        return appel("POST", f"/sessions/{sid}/sous-agent/{carte(t).get('id')}/ecritures/{cle}",
                     {"accorde": accorde})

    def lancer_tour(sid):
        for _ in range(200):
            st, _ = appel("POST", f"/sessions/{sid}/tours", {"instruction": "Fais appel à un sous-agent."})
            if st != 409:
                return st
            time.sleep(0.05)
        return st

    def session(**reglages):
        """Une session neuve : le processus d'une conversation garde son
        environnement du premier tour, donc chaque scénario repart d'ici."""
        for cle in list(os.environ):
            if cle.startswith("FAKE_ACP_SOUS_") and cle != "FAKE_ACP_SOUS_CONTENU":
                os.environ.pop(cle, None)
        os.environ["FAKE_ACP_SOUS_CONTENU"] = CONTENU
        os.environ.update({k: str(v) for k, v in reglages.items()})
        os.environ["FAKE_ACP_APPEL"] = json.dumps(
            {"tache": "Écris.", "chemins": [], "version": "écrivain"},
            ensure_ascii=False)
        _, rep = appel("POST", "/sessions", {"version": v_app["id"]})
        return rep["id"]

    def proposer(sid, niveau="confiance", version=None):
        """Décision 2026-11-14 : plus de choix « peut écrire » sur la carte —
        c'est le **niveau de la version** qui dit (confiance : écritures
        validées ici ; prudent : lecture seule)."""
        lancer_tour(sid)
        t = attendre(sid, lambda t: carte(t).get("statut") == "proposee"
                     and bool(carte(t).get("id")), essais=300)
        return appel("POST", f"/sessions/{sid}/sous-agent/{carte(t).get('id')}",
                     {"decision": "valider",
                      "version": (version or v_ecrivain)["id"]})

    def lus(chemin):
        try:
            with open(chemin, encoding="utf-8") as f:
                return [json.loads(l) for l in f if l.strip()]
        except FileNotFoundError:
            return []

    def vider():
        for c in (evenements, journal_faux):
            with contextlib.suppress(FileNotFoundError):
                os.unlink(c)

    try:
        demarrer()
        _, v_app = appel("POST", "/versions", {"nom": "assistant (oc)", "agent": "assistant",
                                               "outil": "acp:opencode", "modele": ""})
        appel("POST", f"/versions/{v_app['id']}/mcp", {"mcp": [OUTIL]})
        _, v_ecrivain = appel("POST", "/versions", {"nom": "écrivain", "agent": "visionnaire",
                                                    "outil": "acp:opencode", "modele": "",
                                                    "niveau": "confiance", "catalogue": "sous-agent"})
        _, v_lecteur = appel("POST", "/versions", {"nom": "lecteur", "agent": "visionnaire",
                                                  "outil": "acp:opencode", "modele": "",
                                                  "niveau": "prudent", "catalogue": "sous-agent"})

        # ================================================================
        # Critères 1, 2, 10 — l'accord applique, garde et constate
        # ================================================================
        vider()
        s = session(FAKE_ACP_SOUS_ECRIT=temoin)
        proposer(s)
        t, e = attendre_ecriture(s)
        verifier("une écriture en zone est proposée, pas appliquée", e is not None,
                 f"carte {carte(t).get('statut')!r} — écritures {ecritures(t)!r}")
        verifier("l'aperçu dit le chemin", bool(e) and e.get("chemin") == os.path.realpath(temoin),
                 f"{e and e.get('chemin')!r}")
        verifier("l'aperçu dit la zone", bool(e) and e.get("zone") == "hors coffre",
                 f"{e and e.get('zone')!r}")
        diff = (e or {}).get("diff") or ""
        verifier("l'aperçu porte le diff proposé", "avant" in diff and "après" in diff, repr(diff))
        verifier("l'aperçu compte les lignes", bool(e) and e.get("plus") == 1 and e.get("moins") == 1,
                 f"{e and (e.get('plus'), e.get('moins'))!r}")
        verifier("le témoin reste intact avant l'accord", lire(temoin) == "avant\n", repr(lire(temoin)))
        verifier("la carte attend la personne", bool(e) and e.get("etat") == "attente")
        st, _ = repondre(s, t, (e or {}).get("id"), True)
        verifier("l'accord est accepté", st == 200, f"{st}")
        t = attendre(s, lambda t: carte(t).get("statut") == "termine")
        verifier("le fichier porte le contenu proposé", lire(temoin) == "après\n", repr(lire(temoin)))
        ecrite = entree(t, (e or {}).get("id"))
        verifier("l'écriture est constatée sur la carte",
                 bool(ecrite) and ecrite.get("etat") == "constatee", f"{ecrite!r}")
        gardees = fichiers(copies, "copie")
        verifier("l'ancien contenu est gardé dans une copie datée",
                 bool(gardees) and lire(os.path.join(copies, gardees[-1])) == "avant\n",
                 f"{gardees!r}")
        apercus = fichiers(previews, "preview-ecriture")
        verifier("l'aperçu accordé est conservé dans _MAINTENANCE/",
                 bool(apercus) and "après" in (lire(os.path.join(previews, apercus[-1])) or ""),
                 f"{apercus!r}")
        verifier("la preview porte un nom de note, pas « .md.md »",
                 bool(apercus) and apercus[-1].endswith(".md")
                 and not apercus[-1].endswith(".md.md"), f"{apercus!r}")
        journal_t3b = lire(journal_coffre) or ""
        verifier("le journal nomme l'écriture", os.path.realpath(temoin) in journal_t3b,
                 journal_t3b[-300:])
        options = [j for j in lus(journal_faux) if j.get("ecriture_option")]
        verifier("l'accord n'est jamais un laissez-passer de session",
                 bool(options) and all(o["ecriture_option"] == "allow-once" for o in options),
                 f"{options!r}")

        # ================================================================
        # Critère 3 — le refus laisse tout intact
        # ================================================================
        with open(temoin, "w", encoding="utf-8") as f:
            f.write("avant\n")
        vider()
        s = session(FAKE_ACP_SOUS_ECRIT=temoin)
        proposer(s)
        t, e = attendre_ecriture(s)
        st, _ = repondre(s, t, (e or {}).get("id"), False)
        verifier("le refus est accepté", st == 200, f"{st}")
        t = attendre(s, lambda t: carte(t).get("statut") == "termine")
        verifier("le fichier reste intact après un refus", lire(temoin) == "avant\n", repr(lire(temoin)))
        refusee = entree(t, (e or {}).get("id"))
        verifier("la carte dit le refus", bool(refusee) and refusee.get("etat") == "refusee",
                 f"{refusee!r}")

        # ================================================================
        # Critère 4 — sans contenu, pas d'aperçu, pas d'accord
        # ================================================================
        vider()
        s = session(FAKE_ACP_SOUS_ECRIT=temoin, FAKE_ACP_SOUS_SANS_CONTENU="1")
        debut = time.monotonic()
        proposer(s)
        t = attendre(s, lambda t: carte(t).get("statut") == "termine", essais=300)
        duree = time.monotonic() - debut
        sans_contenu = [x for x in ecritures(t) if x.get("etat") == "refusee"]
        verifier("une demande sans contenu est refusée, pas accordée",
                 bool(sans_contenu), f"{ecritures(t)!r}")
        verifier("le refus dit qu'on ne peut pas montrer d'aperçu",
                 bool(sans_contenu) and "contenu" in (sans_contenu[0].get("raison") or "").lower(),
                 f"{sans_contenu!r}")
        verifier("ce refus n'attend pas la personne", duree < DELAI_ECRITURE, f"{duree:.1f}s")
        verifier("le témoin reste intact", lire(temoin) == "avant\n", repr(lire(temoin)))

        # ================================================================
        # Critère 5 — hors zone, pas de carte d'écriture
        # ================================================================
        for interdit in interdits:
            zone = os.path.basename(os.path.dirname(interdit))
            vider()
            s = session(FAKE_ACP_SOUS_ECRIT=interdit)
            proposer(s)
            t = attendre(s, lambda t: carte(t).get("statut") == "termine", essais=300)
            verifier(f"{zone}/ : aucune écriture n'est proposée", ecritures(t) == [], f"{ecritures(t)!r}")
            verifier(f"{zone}/ : le fichier n'existe pas", lire(interdit) is None)

        # ================================================================
        # Critère 6 — personne ne répond : expiration
        # ================================================================
        vider()
        s = session(FAKE_ACP_SOUS_ECRIT=temoin)
        debut = time.monotonic()
        proposer(s)
        t, e = attendre_ecriture(s)
        verifier("la demande attend bien la personne", e is not None)
        t = attendre(s, lambda t: carte(t).get("statut") == "termine", essais=500)
        duree = time.monotonic() - debut
        expiree = entree(t, (e or {}).get("id"))
        verifier("sans réponse, la demande expire",
                 bool(expiree) and expiree.get("etat") == "expiree", f"{expiree!r}")
        verifier("l'expiration a bien attendu le délai", duree >= DELAI_ECRITURE * 0.8, f"{duree:.1f}s")
        verifier("le fichier reste intact après expiration", lire(temoin) == "avant\n",
                 repr(lire(temoin)))

        # ================================================================
        # Critère 7 — l'attente d'une personne n'est pas un silence
        # ================================================================
        vider()
        s = session(FAKE_ACP_SOUS_ECRIT=temoin)
        debut = time.monotonic()
        proposer(s)
        t, e = attendre_ecriture(s)
        # On laisse passer plus que le silence toléré, puis on répond.
        time.sleep(DELAI_REPONSE + 1.0)
        repondre(s, t, (e or {}).get("id"), True)
        t = attendre(s, lambda t: carte(t).get("statut") == "termine")
        duree = time.monotonic() - debut
        verifier("répondre après le silence toléré n'échoue pas le tour",
                 bool(e) and carte(t).get("statut") == "termine" and duree < DELAI_ECRITURE + 4,
                 f"statut {carte(t).get('statut')!r} — {duree:.1f}s — {carte(t).get('erreur')!r}")
        verifier("l'écriture de ce tour est constatée",
                 bool(entree(t, (e or {}).get("id")))
                 and entree(t, (e or {}).get("id")).get("etat") == "constatee",
                 f"{entree(t, (e or {}).get('id'))!r}")

        # ================================================================
        # Critère 8 — deux écritures : le protocole les sérialise
        # ================================================================
        with open(nouveau, "w", encoding="utf-8") as f:
            f.write("avant\n")
        vider()
        s = session(FAKE_ACP_SOUS_ECRITS=json.dumps([temoin, nouveau]))
        proposer(s)
        accords = 0
        chemins = []
        vues = set()
        while accords < 2:
            t, e = attendre_ecriture(s)
            if e is None:
                break
            if e.get("id") in vues:
                # L'entrée reste « attente » le temps que le témoin s'écrive
                # (copie, preview, journal) : on ne la tranche pas deux fois.
                time.sleep(0.05)
                continue
            vues.add(e.get("id"))
            st, _ = repondre(s, t, e.get("id"), True)
            if st == 200:
                chemins.append(e.get("chemin"))
                accords += 1
        verifier("les deux demandes ont été proposées l'une après l'autre",
                 accords == 2 and chemins == [os.path.realpath(temoin), os.path.realpath(nouveau)],
                 f"{chemins!r}")
        t = attendre(s, lambda t: carte(t).get("statut") == "termine")
        verifier("les deux fichiers portent le contenu proposé",
                 lire(temoin) == "après\n" and lire(nouveau) == "après\n",
                 f"{lire(temoin)!r} {lire(nouveau)!r}")
        # Le protocole, côté agent : la seconde demande ne peut partir qu'une
        # fois la première réponse reçue (le sous-agent est bloqué sur sa
        # question). C'est ce que la trace du faux pont montre.
        trace = []
        for ligne in lus(journal_faux):
            if "ecriture_demande" in ligne:
                trace.append(("demande", os.path.basename(ligne["ecriture_demande"])))
            elif "ecriture_option" in ligne:
                trace.append(("réponse", os.path.basename(ligne.get("ecriture") or "")))
        verifier("la seconde demande n'arrive qu'après la réponse à la première",
                 trace == [("demande", "existant.md"), ("réponse", "existant.md"),
                           ("demande", "nouveau.md"), ("réponse", "nouveau.md")],
                 f"{trace!r}")

        # ================================================================
        # Critère 9 — fichier changé entre l'aperçu et le clic
        # ================================================================
        with open(temoin, "w", encoding="utf-8") as f:
            f.write("avant\n")
        vider()
        s = session(FAKE_ACP_SOUS_ECRIT=temoin)
        proposer(s)
        t, e = attendre_ecriture(s)
        with open(temoin, "w", encoding="utf-8") as f:
            f.write("changé entre-temps\n")
        st, _ = repondre(s, t, (e or {}).get("id"), True)
        t = attendre(s, lambda t: carte(t).get("statut") == "termine")
        perimee = entree(t, (e or {}).get("id"))
        verifier("un aperçu périmé est refusé",
                 st == 200 and bool(perimee) and perimee.get("etat") == "refusee"
                 and "changé" in (perimee.get("raison") or ""),
                 f"{perimee!r}")
        verifier("l'écriture concurrente n'est pas écrasée",
                 lire(temoin) == "changé entre-temps\n", repr(lire(temoin)))

        # ================================================================
        # Critère 11 — accordée mais non constatée
        # ================================================================
        with open(temoin, "w", encoding="utf-8") as f:
            f.write("avant\n")
        vider()
        s = session(FAKE_ACP_SOUS_ECRIT=temoin, FAKE_ACP_SOUS_N_ECRIT_PAS="1")
        proposer(s)
        t, e = attendre_ecriture(s)
        repondre(s, t, (e or {}).get("id"), True)
        t = attendre(s, lambda t: carte(t).get("statut") == "termine")
        absente = entree(t, (e or {}).get("id"))
        verifier("une écriture annoncée mais absente est dite non constatée",
                 bool(absente) and absente.get("etat") == "non_constatee", f"{absente!r}")
        verifier("le journal dit aussi la non-constatation",
                 "non constatée" in (lire(journal_coffre) or ""),
                 (lire(journal_coffre) or "")[-300:])

        # ================================================================
        # Critère 12 — lecture seule : rien n'est proposé
        # ================================================================
        with open(temoin, "w", encoding="utf-8") as f:
            f.write("avant\n")
        vider()
        s = session(FAKE_ACP_SOUS_ECRIT=temoin)
        proposer(s, version=v_lecteur)
        t = attendre(s, lambda t: carte(t).get("statut") == "termine", essais=300)
        verifier("au niveau prudent, aucune écriture n'est proposée", ecritures(t) == [],
                 f"{ecritures(t)!r}")
        verifier("au niveau prudent, le témoin reste intact", lire(temoin) == "avant\n",
                 repr(lire(temoin)))

        # ================================================================
        # Critère 15 — une réponse ne vaut que pour **sa** carte, **sa**
        # session, et **une** fois. Une clé voisine ne doit accorder aucune
        # autre écriture, et un rejeu ne doit pas défaire une décision.
        # ================================================================
        sid = session(FAKE_ACP_SOUS_ECRIT=temoin)
        vider()
        with open(temoin, "w", encoding="utf-8") as f:
            f.write("avant\n")
        proposer(sid)
        t, e = attendre_ecriture(sid)
        verifier("la demande est posée, prête à recevoir les mauvaises clés",
                 e is not None, f"{ecritures(t)!r}")
        if e is not None:
            cle = e["id"]
            carte_id = carte(t).get("id")
            avant = empreinte(coffre)
            mauvais = appel("POST", f"/sessions/{sid}/sous-agent/{carte_id}/ecritures/ecr-99",
                            {"accorde": True})
            verifier("une clé absente de la carte n'accorde rien et le dit",
                     mauvais[0] == 409, f"{mauvais!r}")
            autre = appel("POST", f"/sessions/une-autre-session/sous-agent/{carte_id}/ecritures/{cle}",
                          {"accorde": True})
            verifier("une réponse sous une autre session n'accorde rien",
                     autre[0] == 409, f"{autre!r}")
            verifier("après ces refus, la demande attend toujours",
                     en_attente(dernier_tour(sid)) is not None, f"{ecritures(dernier_tour(sid))!r}")
            verifier("et le coffre n'a pas bougé", empreinte(coffre) == avant,
                     f"{sorted(set(empreinte(coffre)) - set(avant))!r}")
            bon = repondre(sid, t, cle, True)
            verifier("la bonne clé, elle, accorde", bon[0] == 200, f"{bon!r}")
            rejoue = repondre(sid, t, cle, False)
            verifier("une réponse rejouée après la décision est refusée (409)",
                     rejoue[0] == 409, f"{rejoue!r}")
            fini = attendre(sid, lambda t: (entree(t, cle) or {}).get("etat")
                            in ("constatee", "non_constatee"))
            verifier("le rejeu n'a pas changé la décision",
                     (entree(fini, cle) or {}).get("etat") == "constatee"
                     and lire(temoin) == CONTENU,
                     f"{entree(fini, cle)!r} · {lire(temoin)!r}")

        # ================================================================
        # Critère 16 — ce que la tranche ne garde pas, et ce qu'elle exige :
        # plafond de 10 écritures par tour, contenu proposé jeté dès la
        # décision, et constat contre l'empreinte du contenu **montré**.
        # ================================================================
        from obsia_ui import ecritures as module_ecritures
        from obsia_ui.sous_agents import PLAFOND_ECRITURES, Pupitre

        essai = os.path.join(racine, "essai-memoire")
        os.makedirs(os.path.join(essai, "EN-VRAC"), exist_ok=True)
        cible = os.path.join(essai, "EN-VRAC", "memoire.md")
        with open(cible, "w", encoding="utf-8") as f:
            f.write("avant\n")
        p = Pupitre()
        demande = p.ouvrir("s-essai")

        def demande_de(contenu):
            return {"toolCall": {"rawInput": {"file_path": "EN-VRAC/memoire.md",
                                              "content": contenu}}}

        def repondre_cle(cle, accorde=True):
            """Répond depuis un fil : `demander_ecriture` bloque le sien."""
            def fil():
                for _ in range(500):
                    e = next((e for e in demande["ecritures"]
                              if e.get("id") == cle and e.get("etat") == "attente"), None)
                    if e is not None:
                        p.repondre_ecriture("s-essai", demande["id"], cle, accorde)
                        return
                    time.sleep(0.01)
            threading.Thread(target=fil, daemon=True).start()

        repondre_cle("ecr-1")
        accorde = p.demander_ecriture(demande, demande_de(CONTENU), lambda d: True, essai,
                                      agent="écrivain", delai=5.0)
        e1 = demande["ecritures"][0]
        verifier("une écriture complète est accordée", accorde is True, repr(accorde))
        verifier("une fois tranchée, elle ne garde plus le contenu proposé",
                 "contenu" not in e1 and "extrait" not in e1, str(sorted(e1)))
        verifier("mais l'empreinte de ce contenu et le diff restent",
                 bool(e1.get("attendu")) and "après" in (e1.get("diff") or ""),
                 f"{e1.get('attendu')!r} · {e1.get('diff')!r}")

        with open(cible, "w", encoding="utf-8") as f:
            f.write(CONTENU)
        p.constater_ecritures(demande)
        verifier("le constat accepte l'écriture telle qu'elle a été montrée",
                 e1["etat"] == "constatee",
                 f"{e1['etat']} · {e1.get('raison')!r} · lu {lire(cible)!r} "
                 f"· chemin {e1.get('chemin_absolu')!r} · attendu {e1.get('attendu')!r} "
                 f"· disque {module_ecritures.empreinte(cible)!r}")

        repondre_cle("ecr-2")
        p.demander_ecriture(demande, demande_de("autre\n"), lambda d: True, essai,
                            agent="écrivain", delai=5.0)
        e2 = demande["ecritures"][1]
        with open(cible, "w", encoding="utf-8") as f:
            f.write("pas ce qui était montré\n")
        p.constater_ecritures(demande)
        verifier("un fichier qui ne porte pas le contenu montré n'est pas « constatée »",
                 e2["etat"] == "non_constatee"
                 and "ne porte pas le contenu montré" in (e2.get("raison") or ""),
                 f"{e2['etat']!r} · {e2.get('raison')!r}")

        p2 = Pupitre()
        d2 = p2.ouvrir("s-plafond")
        for _ in range(PLAFOND_ECRITURES + 1):
            p2.demander_ecriture(d2, demande_de(CONTENU), lambda d: True, essai,
                                 agent="écrivain", delai=0.05)
        verifier(f"au-delà de {PLAFOND_ECRITURES} écritures, le tour n'en accepte plus",
                 len(d2["ecritures"]) == PLAFOND_ECRITURES, str(len(d2["ecritures"])))
        verifier("et ce refus reste une ligne au journal, pas un silence",
                 "plafond de" in (lire(os.path.join(essai, "_MAINTENANCE", "journal.md")) or ""),
                 (lire(os.path.join(essai, "_MAINTENANCE", "journal.md")) or "")[-300:])

        # L'aperçu ne montre que 60 lignes : au-delà, il annonce ce qu'il coupe.
        long_diff = module_ecritures.diff_de(
            "EN-VRAC/long.md", "".join(f"ligne {i}\n" for i in range(90)), None)
        verifier("l'aperçu s'arrête à 60 lignes et dit combien il en coupe",
                 "lignes de plus" in long_diff and len(long_diff.splitlines()) <= 70,
                 f"{len(long_diff.splitlines())} ligne(s)")

        # ================================================================
        # Critère 13 — la carte, dans le harnais de page : ce que la personne
        # voit avant de cliquer, et ce que son clic envoie. Sans cet essai, la
        # tranche pourrait être juste côté serveur et muette côté écran.
        # ================================================================
        node = shutil.which("node")
        verifier("node est là (requis pour l'épreuve de page)", bool(node))
        if node:
            sortie = subprocess.run([node, os.path.join(ICI, "harnais_page.mjs"), PAGE],
                                    capture_output=True, text=True, timeout=180, cwd=RACINE)
            debut = sortie.stdout.find("{")
            rapport = json.loads(sortie.stdout[debut:]) if debut >= 0 else {}
            du_scenario = [v for v in rapport.get("verifications", [])
                           if v.get("scenario") == SCENARIO_PAGE]
            verifier(f"le harnais rejoue le scénario « {SCENARIO_PAGE} »",
                     len(du_scenario) >= len(ATTENDUS_PAGE),
                     f"{len(du_scenario)} vérification(s) : {sortie.stderr.strip()[-300:]}")
            tombees = [v["nom"] for v in du_scenario if not v.get("ok")]
            reussies = {v["nom"] for v in du_scenario if v.get("ok")}
            for nom in ATTENDUS_PAGE:
                verifier(nom, nom in reussies, " ; ".join(tombees))

        # ================================================================
        # Critère 14 — l'horloge du silence se règle, et refuse de se taire :
        # 600 s sans réglage, et une valeur nulle ou illisible arrête le
        # démarrage au lieu de laisser une attente sans fin.
        # ================================================================
        def delai(valeur):
            env = {**os.environ}
            if valeur is None:
                env.pop("OBSIA_UI_DELAI_ECRITURE", None)
            else:
                env["OBSIA_UI_DELAI_ECRITURE"] = valeur
            p = subprocess.run(
                [sys.executable, "-c",
                 "from obsia_ui.config import charger; print(charger().delai_ecriture)"],
                capture_output=True, text=True, env=env, cwd=RACINE, timeout=120)
            return p.returncode, p.stdout.strip(), p.stderr.strip()

        code, sortie, err = delai(None)
        verifier("sans réglage, le silence vaut 600 s", code == 0 and sortie == "600.0",
                 f"code {code} · {sortie!r} · {err[-200:]}")
        for valeur in ("0", "-5", "abc"):
            code, sortie, err = delai(valeur)
            verifier(f"un silence réglé à {valeur!r} est refusé, avec la règle écrite",
                     code == 1 and "plus grand que zéro" in err,
                     f"code {code} · {sortie!r} · {err[-200:]}")
        code, sortie, err = delai("3600")
        verifier("une heure reste une valeur acceptée", code == 0 and sortie == "3600.0",
                 f"code {code} · {sortie!r} · {err[-200:]}")
        code, sortie, err = delai("3601")
        verifier("au-delà d'une heure, le silence est refusé au démarrage",
                 code == 1 and "dépasser" in err, f"code {code} · {sortie!r} · {err[-200:]}")
    finally:
        arreter()

    print()
    if ECHECS:
        print(f"[ÉCHEC] {len(ECHECS)} critère(s) en échec :")
        for nom in ECHECS:
            print(f"  - {nom}")
        print("Suite en échec (test_t3b_ecriture_validee.py)")
        return 1
    print("Tous les critères T3b sont au vert.")
    return 0


if __name__ == "__main__":
    try:
        issue = main()
    except Exception as e:  # une suite interrompue doit être rouge, pas un traceback nu
        import traceback
        traceback.print_exc()
        print(f"[ÉCHEC] la suite s'est arrêtée sur une erreur inattendue — {type(e).__name__} : {e}")
        ECHECS.append("suite interrompue par une erreur inattendue")
        issue = 1
    sys.exit(1 if ECHECS else (issue or 0))
