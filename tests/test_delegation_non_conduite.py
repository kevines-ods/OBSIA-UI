"""T1 — une délégation que l'interface n'a pas conduite.

Un harness (opencode) sait lancer un sous-agent **de lui-même** : la trace ACP
qui arrive à l'interface est un `tool_call` ordinaire, que rien ne distinguait
d'un `bash`. Une telle délégation n'a pas été conduite par l'interface : elle
n'a jamais passé sa porte, elle ne occupe aucune place dans « un à la fois »,
et rien à l'écran ne doit laisser croire qu'elle a été validée.

Cette suite prouve les six critères de la tranche (carnet T1) :

  1. un outil ordinaire n'est **pas** marqué ;
  2. `subagent` sur `acp:opencode` est reconnu, et l'outil d'origine est noté ;
  3. le même nom sur un harness non profilé reste un outil ordinaire ;
  4. aucun nom d'outil propre à un harness n'est écrit dans la logique — il
     vient du profil de version (`obsia_ui/profil_de_version.py`) ;
  5. une seule note par appel malgré `tool_call_update`, publiée en SSE, sans
     carte de sous-agent, sans permission et hors du compte ;
  6. la page montre la phrase, et aucune carte de sous-agent ni bouton de
     décision (harnais de page).

Usage : python3 tests/test_delegation_non_conduite.py
"""

import ast
import contextlib
import http.client
import io
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time

# Le faux agent se pilote par ces variables : l'interface ne les transmet que listées.
os.environ.setdefault("OBSIA_UI_ENV_AGENTS", "FAKE_ACP_*")

RACINE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
ICI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, RACINE)

ECHECS = []
JOURNAL = io.StringIO()
JETON = "jeton-t1"


def verifier(nom, condition, detail=""):
    marque = "OK " if condition else "ÉCHEC"
    print(f"[{marque}] {nom}" + (f" — {detail}" if detail and not condition else ""))
    if not condition:
        ECHECS.append(nom)
    return condition


# ============================================================================
# 1 à 3 — le profil de version et le marquage du morceau
# ============================================================================
def verifier_le_profil():
    from obsia_ui import profil_de_version

    opencode = profil_de_version.delegations_natives("acp:opencode")
    verifier("le profil d'opencode nomme `subagent`", "subagent" in opencode, f"{sorted(opencode)}")
    verifier("le profil d'opencode garde l'ancien nom `task`", "task" in opencode, f"{sorted(opencode)}")
    verifier("un harness non profilé ne nomme rien",
             profil_de_version.delegations_natives("acp:claude") == frozenset(),
             f"{sorted(profil_de_version.delegations_natives('acp:claude'))}")
    verifier("sans outil connu, rien n'est nommé",
             profil_de_version.delegations_natives("") == frozenset(), "un profil a été trouvé sans outil")


def morceau_de(genre, **champs):
    return {"method": "session/update", "params": {"update": dict(sessionUpdate=genre, **champs)}}


def verifier_le_marquage():
    from obsia_ui import profil_de_version
    from obsia_ui.providers.acp import AcpProvider

    ordinaire = morceau_de("tool_call", toolCallId="c1", kind="edit", status="pending",
                           title="Écrire une note", name="write")
    morceau = AcpProvider._morceau(ordinaire, profil_de_version.delegations_natives("acp:opencode"))
    verifier("un outil ordinaire n'est pas marqué",
             morceau is not None and morceau.type == "outil"
             and not morceau.donnees.get("delegation_native"),
             f"{morceau}")

    natif = morceau_de("tool_call", toolCallId="c2", kind="task", status="pending",
                       title="Lancer un sous-agent", name="subagent")
    morceau = AcpProvider._morceau(natif, profil_de_version.delegations_natives("acp:opencode"))
    verifier("`subagent` sur opencode est reconnu et marqué",
             morceau is not None and morceau.donnees.get("delegation_native") is True,
             f"{morceau}")
    verifier("et l'outil d'origine reste noté tel quel",
             morceau is not None and morceau.donnees.get("name") == "subagent",
             f"{morceau.donnees.get('name') if morceau else None}")
    verifier("le genre du morceau ne change pas (`outil`)",
             morceau is not None and morceau.type == "outil",
             f"{morceau.type if morceau else None}")

    # Même nom, harness non profilé : c'est un outil ordinaire, et il le reste.
    morceau = AcpProvider._morceau(natif, profil_de_version.delegations_natives("acp:claude"))
    verifier("le même nom sur un harness non profilé reste un outil ordinaire",
             morceau is not None and not morceau.donnees.get("delegation_native"),
             f"{morceau}")


def sources_python(dossier):
    for racine, _, fichiers in os.walk(dossier):
        for nom in sorted(fichiers):
            if nom.endswith(".py"):
                yield os.path.join(racine, nom)


def nom_appele(noeud):
    if isinstance(noeud, ast.Name):
        return noeud.id
    if isinstance(noeud, ast.Attribute):
        return noeud.attr
    return ""


def verifier_les_ponts():
    """Tout `AcpProvider(...)` construit dans l'interface reçoit `outil=`.

    Sans lui, le pont retombe sur le profil vide : les délégations natives qu'il
    voit ne sont pas marquées, et l'interface se tait. Le pont du sous-agent
    (`gestionnaire/agents.py`) l'avait oublié — une délégation native lancée par
    un sous-agent restait muette (relecture adverse, PR #129, point 1).
    """
    muets = []
    for chemin in sources_python(os.path.join(RACINE, "obsia_ui")):
        with open(chemin, encoding="utf-8") as f:
            arbre = ast.parse(f.read(), chemin)
        for noeud in ast.walk(arbre):
            if not isinstance(noeud, ast.Call) or nom_appele(noeud.func) != "AcpProvider":
                continue
            mots = {mot.arg for mot in noeud.keywords if mot.arg}
            if "outil" not in mots:
                muets.append(f"{os.path.relpath(chemin, RACINE)}:{noeud.lineno}")
    verifier("chaque pont ACP construit reçoit `outil=` (sinon il ne voit rien)",
             not muets, "sans profil : " + ", ".join(muets))


# ============================================================================
# 4 — aucun nom de harness dans la logique
# ============================================================================
def chaines(chemin):
    with open(chemin, encoding="utf-8") as f:
        arbre = ast.parse(f.read(), chemin)
    return {noeud.value for noeud in ast.walk(arbre)
            if isinstance(noeud, ast.Constant) and isinstance(noeud.value, str)}


def verifier_la_structure():
    from obsia_ui import profil_de_version

    noms = set()
    for table in profil_de_version.DELEGATIONS_NATIVES.values():
        noms.update(table)
    for chemin in ("obsia_ui/providers/acp.py",
                   "obsia_ui/gestionnaire/sessions.py",
                   "obsia_ui/gestionnaire/commun.py",
                   "obsia_ui/session.py"):
        trouvees = {v for v in chaines(os.path.join(RACINE, chemin))
                    if v.strip().lower() in noms}
        verifier(f"aucun nom d'outil natif n'est écrit dans {chemin}", not trouvees, f"{sorted(trouvees)}")


# ============================================================================
# 5 — de bout en bout, sur un faux pont `opencode`
# ============================================================================
# ============================================================================
# 5 — la note : une par appel, et dans le tour, hors du compte
# ============================================================================
def verifier_la_note():
    from obsia_ui.session import MagasinDeSessions, Session, Tour

    magasin = MagasinDeSessions(tempfile.mkdtemp(prefix="obsia-t1-notes-"))
    session = Session(id="s-note", agent="assistant", fournisseur="acp", modele="opencode")
    tour = Tour(instruction="Résume.")
    appel = {"id": "del-1", "name": "subagent", "title": "Lancer un sous-agent"}

    verifier("la première note est consignée",
             magasin.ajouter_delegation_non_conduite(session, tour, appel) is True)
    verifier("la répétition du même appel n'ajoute rien",
             magasin.ajouter_delegation_non_conduite(session, tour, appel) is False,
             f"{tour.delegations_non_conduites}")
    verifier("un seul enregistrement pour un appel",
             len(tour.delegations_non_conduites) == 1, f"{tour.delegations_non_conduites}")
    autre = dict(appel, id="del-2")
    verifier("deux appels distincts font deux notes",
             magasin.ajouter_delegation_non_conduite(session, tour, autre) is True
             and len(tour.delegations_non_conduites) == 2,
             f"{tour.delegations_non_conduites}")
    sans_id = {"title": "Lancer un sous-agent", "name": "subagent"}
    magasin.ajouter_delegation_non_conduite(session, tour, sans_id)
    magasin.ajouter_delegation_non_conduite(session, tour, sans_id)
    verifier("sans identifiant, deux notes identiques n'en font qu'une",
             len(tour.delegations_non_conduites) == 3, f"{tour.delegations_non_conduites}")
    verifier("la note ne touche ni au sous-agent ni à la délégation conduite",
             tour.sous_agent is None and tour.delegation is None and tour.permission is None,
             f"sous_agent={tour.sous_agent} delegation={tour.delegation} permission={tour.permission}")


def ecouter_le_flux(port, sid, duree=4.0):
    """Les événements SSE d'une session, lus jusqu'au silence."""
    recus = []

    def lire():
        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=duree)
        try:
            conn.request("GET", f"/sessions/{sid}/events", headers={"Authorization": f"Bearer {JETON}"})
            reponse = conn.getresponse()
            while True:
                ligne = reponse.readline()
                if not ligne:
                    return
                ligne = ligne.decode("utf-8", "replace").strip()
                if ligne.startswith("data:"):
                    with contextlib.suppress(json.JSONDecodeError):
                        recus.append(json.loads(ligne[5:].strip()))
        except (socket.timeout, OSError):
            return
        finally:
            conn.close()

    fil = threading.Thread(target=lire, daemon=True)
    fil.start()
    return recus, fil


def verifier_de_bout_en_bout():
    racine = tempfile.mkdtemp(prefix="obsia-t1-")
    coffre = os.path.join(racine, "coffre")
    donnees = os.path.join(racine, "donnees")
    binaires = os.path.join(racine, "bin")
    evenements = os.path.join(racine, "evenements.jsonl")
    agents = os.path.join(coffre, "OBSIA", "IA", "agents")
    for d in (agents, donnees, binaires):
        os.makedirs(d, exist_ok=True)
    with open(os.path.join(coffre, "AGENTS.md"), "w", encoding="utf-8") as f:
        f.write("CONTRAT-AGENTS-T1\n")
    with open(os.path.join(agents, "assistant.md"), "w", encoding="utf-8") as f:
        f.write("---\nname: assistant\ndescription: assistant\nread_only: false\n---\n\nFICHE.\n")
    with open(os.path.join(binaires, "opencode"), "w", encoding="utf-8") as f:
        f.write(f"#!{sys.executable}\nimport os, sys\nos.environ['FAKE_ACP_EVENEMENTS'] = {evenements!r}\n"
                f"os.environ['FAKE_ACP_DELEGATION_NATIVE'] = '1'\n"
                f"sys.path.insert(0, {ICI!r})\nimport fake_agent_acp\nfake_agent_acp.main()\n")
    os.chmod(os.path.join(binaires, "opencode"), 0o755)

    os.environ.update({
        "OBSIA_UI_TOKEN": JETON, "OBSIA_VAULT_PATH": coffre, "OBSIA_UI_HOST": "127.0.0.1",
        "OBSIA_UI_PORT": "0", "OBSIA_UI_DATA": donnees, "HOME": racine,
        # Les binaires truqués passent devant ; le reste du PATH est **gardé**.
        # Le réduire à « /usr/bin:/bin » rendait `node` introuvable en CI, où il
        # vit sous /opt/hostedtoolcache : la suite échouait pour un PATH, pas pour
        # la page (relecture #132, point 2).
        "PATH": binaires + os.pathsep + os.environ.get("PATH", "/usr/bin:/bin"),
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
        conn.request(methode, f"{chemin}?token={JETON}", body=data,
                     headers={"Content-Type": "application/json"} if data else {})
        r = conn.getresponse()
        brut = r.read().decode("utf-8", "replace")
        conn.close()
        return r.status, (json.loads(brut) if brut.startswith(("{", "[")) else {})

    def dernier_tour(sid):
        tours = appel("GET", f"/sessions/{sid}")[1].get("tours", [])
        return tours[-1] if tours else {}

    def attendre(sid, condition, essais=400):
        for _ in range(essais):
            t = dernier_tour(sid)
            if condition(t):
                return t
            time.sleep(0.05)
        return dernier_tour(sid)

    try:
        demarrer()
        _, version = appel("POST", "/versions", {"nom": "assistant (oc)", "agent": "assistant",
                                                 "outil": "acp:opencode", "modele": ""})
        _, session = appel("POST", "/sessions", {"version": version["id"]})
        recus, fil = ecouter_le_flux(etat["port"], session["id"])
        st, _ = appel("POST", f"/sessions/{session['id']}/tours", {"instruction": "Résume la note."})
        verifier("le tour part", st in (200, 201, 202), f"HTTP {st}")
        tour = attendre(session["id"], lambda t: t.get("termine") or t.get("erreur"))
        fil.join(6)

        notes = tour.get("delegations_non_conduites") or []
        verifier("le tour termine", tour.get("termine") is True, f"erreur: {tour.get('erreur')!r}")
        verifier("la délégation non conduite est consignée une seule fois (malgré la mise à jour)",
                 len(notes) == 1, f"{notes}")
        note = notes[0] if notes else {}
        verifier("la note nomme l'outil d'origine", note.get("outil") == "subagent", f"{note}")
        verifier("la note garde l'identifiant de l'appel", note.get("id") == "del-1", f"{note}")
        verifier("la note garde le titre de l'appel", note.get("titre") == "Lancer un sous-agent", f"{note}")
        verifier("hors du compte : aucune carte de sous-agent", tour.get("sous_agent") is None,
                 f"{tour.get('sous_agent')}")
        verifier("hors du compte : aucune permission demandée", tour.get("permission") is None,
                 f"{tour.get('permission')}")
        verifier("hors du compte : aucune validation rétroactive dans les avis",
                 not any("sous-agent" in a.lower() for a in (tour.get("avis") or [])), f"{tour.get('avis')}")

        types = [e.get("type") for e in recus]
        verifier("la note est publiée en SSE", "delegation_non_conduite" in types, f"{types}")
        verifier("aucun événement de sous-agent n'est publié", "sous_agent" not in types, f"{types}")
        verifier("la réponse de l'agent est bien arrivée",
                 "faux agent" in (tour.get("reponse") or ""), f"{tour.get('reponse')!r}")
    finally:
        if "srv" in etat:
            etat["srv"].shutdown()
            etat["srv"].server_close()


# ============================================================================
# 6 — la page
# ============================================================================
SCENARIO_DE_LA_PAGE = "délégation non conduite"

#: Exigées nommément : retirer une de ces vérifications doit faire tomber cette
#: suite-là, pas ressembler à un silence.
VERIFICATIONS_DE_LA_PAGE = [
    "la phrase dit que l'interface ne l'a pas conduite",
    "elle nomme l'outil que le harness a lancé de lui-même",
    "aucune carte de sous-agent n'est affichée",
    "aucun bouton de décision n'est offert — pas de validation rétroactive",
    "un tour en erreur garde la phrase de la délégation",
]


def verifier_la_page():
    node = shutil.which("node")
    if not node:
        verifier("la page est vérifiée par le harnais", False,
                 "node est introuvable — le harnais de page ne peut pas tourner")
        return
    page = os.path.join(RACINE, "obsia_ui", "static", "app.html")
    sortie = subprocess.run([node, os.path.join(ICI, "harnais_page.mjs"), page],
                            capture_output=True, text=True, timeout=180, check=False)
    if sortie.returncode != 0:
        verifier("la page est vérifiée par le harnais", False, sortie.stderr.strip()[-600:])
        return
    rapport = json.loads(sortie.stdout)
    if SCENARIO_DE_LA_PAGE not in rapport.get("scenarios", []):
        verifier("le harnais de page porte le scénario de la délégation non conduite", False,
                 f"scénarios : {rapport.get('scenarios')}")
        return
    verifications = {v["nom"]: v for v in rapport["verifications"]
                     if v.get("scenario") == SCENARIO_DE_LA_PAGE}
    absentes = [n for n in VERIFICATIONS_DE_LA_PAGE if n not in verifications]
    verifier("la page rend toutes les vérifications de la délégation non conduite",
             not absentes,
             f"absentes : {' | '.join(absentes)}" if absentes else f"{len(VERIFICATIONS_DE_LA_PAGE)} vérifications")
    for nom in VERIFICATIONS_DE_LA_PAGE:
        v = verifications.get(nom)
        if v is None:
            continue
        verifier(nom, v["ok"], v.get("detail", ""))


def main():
    blocs = (
        ("le profil de version", verifier_le_profil),
        ("le marquage du morceau", verifier_le_marquage),
        ("la structure", verifier_la_structure),
        ("les ponts", verifier_les_ponts),
        ("la note", verifier_la_note),
        ("de bout en bout", verifier_de_bout_en_bout),
        ("la page", verifier_la_page),
    )
    for nom, bloc in blocs:
        try:
            bloc()
        except Exception as erreur:  # un morceau manquant doit se voir, pas planter la suite
            verifier(nom, False, f"{type(erreur).__name__}: {erreur}")
    print()
    if ECHECS:
        print(f"{len(ECHECS)} vérification(s) en échec :")
        for nom in ECHECS:
            print(f"  - {nom}")
        return 1
    print("Toutes les vérifications passent.")
    return 0


if __name__ == "__main__":
    issue = main()
    sys.exit(1 if ECHECS else (issue or 0))
