"""Passerelle MCP des ponts ACP (PR n°3a, 2026-11-25) — à travers le vrai serveur.

Un pont de `passerelle_mcp.PONTS` (vibe) ne lance plus ses MCP : l'interface
les ouvre, chacun dans son bac, et les lui sert en http. Ce que la suite prouve,
sur un faux pont vibe qui appelle l'outil par HTTP comme un vrai :

  1. vibe reçoit une entrée **http** par MCP coché, vers la passerelle — plus
     la commande du serveur ; opencode, hors de la liste, garde l'entrée stdio ;
  2. un outil classé `lecture`, au niveau Confiance : accordé, le résultat
     revient à l'agent, et la liste des outils est celle du serveur ;
  3. le serveur tourne **dans son bac** (l'environnement du relais y est posé) ;
  4. un outil **non déclaré**, même en Dangereux : la carte se pose ; refusée,
     le serveur n'est pas appelé, l'agent lit un refus ;
  5. hors d'un tour, aucun juge : l'appel est refusé ;
  6. une clé inconnue, un serveur que la conversation n'a pas : erreur ;
  7. deux tours, un seul pont : la passerelle ne casse pas la session gardée ;
  8. la conversation supprimée, sa clé ne sert plus ;
  9. rien n'est écrit dans le coffre ;
 10. la marque `{relais}` d'une entrée devient, dans le bac, l'adresse du relais
     — la configuration n'écrit pas le port interne ;
 11. un serveur du bac joint une appli **du poste** (`127.0.0.1:<port>`) par le
     relais si sa liste la déclare — la page d'accueil `/` comprise (le relais
     réécrivait mal un chemin vide) — et pas un port hors liste (chrome-devtools
     vers l'appli en cours de construction, décision du 2026-11-26) ;
 12. le relais réécrit toute requête absolue en forme origine, et ferme la
     connexion après elle (la suivante serait passée brute) ;
 13. l'agent ne reçoit **jamais le jeton de l'interface** : celui de ses
     entrées MCP n'ouvre que les routes des agents (relecture de #289 —
     avec le jeton maître, il accepterait ses propres cartes) ;
 14. le relais ne joint jamais l'interface elle-même, même déclarée ;
 15. la passerelle seule, sans serveur : hors d'un tour rien ne démarre,
     `tools/list` compris ; une ouverture qui finit après la fermeture, ou
     sur une entrée changée, est refermée ; une ouverture trop longue rend
     une erreur au lieu de bloquer ; un serveur retiré en vol : erreur JSON-RPC.

Usage : python3 tests/test_passerelle_mcp.py
"""
from __future__ import annotations

import hashlib
import json
import os
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request

RACINE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
ICI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, RACINE)
FAUX = os.path.join(ICI, "faux_serveur_mcp.py")

echecs = 0


def verifier(libelle: str, condition: bool, detail="") -> None:
    global echecs
    if condition:
        print(f"OK    {libelle}")
    else:
        echecs += 1
        print(f"ÉCHEC {libelle} — {detail}")


def lanceur(dossier, nom, journal):
    chemin = os.path.join(dossier, nom)
    with open(chemin, "w", encoding="utf-8") as f:
        f.write(f"#!{sys.executable}\nimport os, sys\n"
                f"os.environ['FAKE_ACP_JOURNAL'] = {journal!r}\n"
                f"sys.path.insert(0, {ICI!r})\nimport fake_agent_acp\nfake_agent_acp.main()\n")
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


temp = tempfile.mkdtemp(prefix="obsia-passerelle-")
coffre = os.path.join(temp, "coffre")
donnees = os.path.join(temp, "donnees")
binaires = os.path.join(temp, "bin")
fiches = os.path.join(coffre, "OBSIA", "IA", "MCP")
for d in (os.path.join(coffre, "OBSIA", "IA", "agents"), fiches, donnees, binaires):
    os.makedirs(d, exist_ok=True)
with open(os.path.join(coffre, "OBSIA", "IA", "agents", "assistant.md"), "w", encoding="utf-8") as f:
    f.write("---\nschema: 1\nkind: agent\nname: assistant\ndescription: test\nskills: []\n"
            "mcp:\n  - faux\n  - temoin\n  - arguments\n  - navigateur\nread_only: false\n---\n\nAgent.\n")
for nom in ("faux", "temoin", "arguments", "navigateur"):
    with open(os.path.join(fiches, f"{nom}.md"), "w", encoding="utf-8") as f:
        f.write(f"---\nschema: 1\nkind: mcp\nname: {nom}\ndescription: {nom}.\ntype: tool\n"
                "transport: stdio\npermission: normal\noutils_lecture:\n  - lire_note\n---\n\nCorps.\n")
bac = {"lecture": [ICI]}


class _Page(__import__("http.server").server.BaseHTTPRequestHandler):
    def do_GET(self):
        corps = f"page {self.path}".encode()
        self.send_response(200 if self.path.startswith("/") else 404)
        self.send_header("Content-Length", str(len(corps)))
        self.end_headers()
        self.wfile.write(corps)

    def log_message(self, *args):
        pass


import http.server  # noqa: E402
appli = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _Page)
hors_liste = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _Page)
for s in (appli, hors_liste):
    threading.Thread(target=s.serve_forever, daemon=True).start()
PORT_APPLI, PORT_HORS = appli.server_address[1], hors_liste.server_address[1]
# Le port de l'interface, choisi d'avance pour que la fiche du faux
# navigateur le déclare : le relais doit le refuser quand même (contrôle 14).
import socket as _socket  # noqa: E402
with _socket.socket() as _s:
    _s.bind(("127.0.0.1", 0))
    PORT_UI = _s.getsockname()[1]
with open(os.path.join(fiches, "mcp.example.json"), "w", encoding="utf-8") as f:
    json.dump({"mcpServers": {
        "faux": {"type": "stdio", "command": sys.executable, "args": [FAUX], "bac": bac},
        "temoin": {"type": "stdio", "command": sys.executable, "args": [FAUX, "env"], "bac": bac},
        "arguments": {"type": "stdio", "command": sys.executable,
                      "args": [FAUX, "argv", "--proxy-server={relais}"], "bac": bac},
        "navigateur": {"type": "stdio", "command": sys.executable, "args": [FAUX, "http", "{relais}"],
                       "bac": {**bac, "reseau": [f"127.0.0.1:{PORT_APPLI}", f"127.0.0.1:{PORT_UI}"]}}}}, f)

j_vb = os.path.join(binaires, "journal-vibe")
j_oc = os.path.join(binaires, "journal-opencode")
lanceur(binaires, "vibe-acp", j_vb)
lanceur(binaires, "opencode", j_oc)

os.environ.update(OBSIA_UI_TOKEN="jeton-de-test", OBSIA_VAULT_PATH=coffre, OBSIA_UI_HOST="127.0.0.1",
                  OBSIA_UI_PORT=str(PORT_UI), OBSIA_UI_DATA=donnees,
                  PATH=binaires + os.pathsep + os.environ.get("PATH", "/usr/bin:/bin"))
from obsia_ui import config, server, versions  # noqa: E402

registre = versions.Registre(donnees)
v_conf = registre.creer("vibe confiance", "assistant", "acp:vibe", "", niveau="confiance")
registre.regler_mcp(v_conf["id"], ["faux", "temoin", "arguments", "navigateur"])
v_dang = registre.creer("vibe dangereux", "assistant", "acp:vibe", "", niveau="dangereux",
                        confirmation="dangereux")
registre.regler_mcp(v_dang["id"], ["faux"])
v_oc = registre.creer("opencode", "assistant", "acp:opencode", "", niveau="confiance")
registre.regler_mcp(v_oc["id"], ["faux"])

srv = server.construire_serveur(config.charger())
base = f"http://127.0.0.1:{srv.server_address[1]}"
threading.Thread(target=srv.serve_forever, daemon=True).start()
time.sleep(0.2)
avant = empreinte(coffre)


def requete(methode, url, corps=None):
    req = urllib.request.Request(url, data=json.dumps(corps).encode() if corps is not None else None,
                                 method=methode, headers={"Authorization": "Bearer jeton-de-test",
                                                          "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=60) as rep:
            brut = rep.read()
            return rep.status, (json.loads(brut) if brut else {})
    except urllib.error.HTTPError as exc:
        return exc.code, json.loads(exc.read() or b"{}")


def tour(id_session, instruction, pendant=None):
    _, etat = requete("GET", f"{base}/sessions/{id_session}")
    n = len(etat.get("tours") or [])
    requete("POST", f"{base}/sessions/{id_session}/tours", {"instruction": instruction})
    if pendant:
        pendant(id_session)
    fin = time.time() + 60
    while time.time() < fin:
        _, etat = requete("GET", f"{base}/sessions/{id_session}")
        tours = etat.get("tours") or []
        if len(tours) > n and tours[-1]["termine"]:
            return tours[-1]
        time.sleep(0.1)
    raise TimeoutError("le tour ne finit pas")


def lignes(journal):
    try:
        with open(journal, encoding="utf-8") as f:
            return [json.loads(l) for l in f if l.strip()]
    except FileNotFoundError:
        return []


def ouvertures(journal):
    return [l for l in lignes(journal) if "mcpServers" in l]


vue = {}


def refuser(id_session):
    fin = time.time() + 30
    while time.time() < fin:
        _, etat = requete("GET", f"{base}/sessions/{id_session}")
        dernier = (etat.get("tours") or [{}])[-1]
        p = dernier.get("permission") or {}
        if p.get("statut") == "en_attente":
            vue.update(p)
            requete("POST", f"{base}/sessions/{id_session}/permission", {"id": p["id"], "accepte": False})
            return
        time.sleep(0.1)


try:
    # -- 1. ce que vibe reçoit ------------------------------------------------
    _, s = requete("POST", f"{base}/sessions", {"version": v_conf["id"]})
    t = tour(s["id"], 'MCP faux lire_note {"nom": "n"}')
    entrees = {e["name"]: e for e in (ouvertures(j_vb)[-1]["mcpServers"] if ouvertures(j_vb) else [])}
    verifier("vibe reçoit une entrée http par MCP coché, vers la passerelle",
             sorted(entrees) == ["arguments", "faux", "navigateur", "temoin"]
             and all(e.get("type") == "http" and "/mcp-passerelle/" in e.get("url", "") for e in entrees.values()),
             f"{entrees}")
    verifier("… et plus la commande du serveur", all("command" not in e for e in entrees.values()), f"{entrees}")

    # -- 13. le jeton reçu par l'agent -------------------------------------------
    recus = [h["value"] for e in entrees.values() for h in e.get("headers", [])]
    recus += [h["value"] for e in (ouvertures(j_vb)[-1]["mcpServers"] if ouvertures(j_vb) else [])
              for h in e.get("headers", [])]
    verifier("l'agent ne reçoit jamais le jeton de l'interface",
             recus and not any("jeton-de-test" in v for v in recus), recus)
    jeton_agent = entrees["faux"]["headers"][0]["value"].removeprefix("Bearer ")

    def avec_jeton_agent(methode, url, corps=None):
        req = urllib.request.Request(url, data=json.dumps(corps).encode() if corps is not None else None,
                                     method=methode, headers={"Authorization": f"Bearer {jeton_agent}",
                                                              "Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=30) as rep:
                return rep.status, json.loads(rep.read() or b"{}")
        except urllib.error.HTTPError as exc:
            return exc.code, {}
    st, _ = avec_jeton_agent("GET", f"{base}/sessions/{s['id']}")
    verifier("le jeton de l'agent n'ouvre pas les routes de l'interface (lecture)", st == 401, st)
    st, _ = avec_jeton_agent("POST", f"{base}/sessions/{s['id']}/permission", {"id": "x", "accepte": True})
    verifier("… ni la décision d'une carte", st == 401, st)
    st, r = avec_jeton_agent("POST", entrees["faux"]["url"], {"jsonrpc": "2.0", "id": 1, "method": "ping"})
    verifier("… mais ouvre sa passerelle", st == 200 and "result" in r, (st, r))
    # 2e relecture de #289 : un client MCP http peut ouvrir un flux en GET sur
    # son entrée. Il recevait 404 avec le jeton maître ; un 401 lui dirait
    # « jeton refusé » et certains abandonneraient.
    st, _ = avec_jeton_agent("GET", entrees["faux"]["url"])
    verifier("un GET du jeton de l'agent sur sa passerelle : 404, pas 401", st == 404, st)
    st_maitre, _ = requete("GET", entrees["faux"]["url"])
    verifier("… comme avec le jeton de l'interface", st_maitre == 404, st_maitre)
    pupitre = srv.dependances.pupitre
    verifier("l'outil proposer-un-sous-agent a son propre jeton, pas celui de l'interface",
             len(pupitre.jeton) >= 32 and pupitre.jeton != "jeton-de-test"
             and "jeton-de-test" not in json.dumps(pupitre.entree_mcp(s["id"])), pupitre.jeton)
    req = urllib.request.Request(pupitre.entree_mcp(s["id"])["url"], method="POST",
                                 data=json.dumps({"jsonrpc": "2.0", "id": 1, "method": "ping"}).encode(),
                                 headers={"Authorization": f"Bearer {pupitre.jeton}", "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=30) as rep:
        verifier("… et ce jeton ouvre sa route", rep.status in (200, 202), rep.status)
    req = urllib.request.Request(f"{base}/sessions/{s['id']}", headers={"Authorization": f"Bearer {pupitre.jeton}"})
    try:
        urllib.request.urlopen(req, timeout=30)
        st = 200
    except urllib.error.HTTPError as exc:
        st = exc.code
    verifier("… et rien d'autre", st == 401, st)
    req = urllib.request.Request(pupitre.entree_mcp(s["id"])["url"],
                                 headers={"Authorization": f"Bearer {pupitre.jeton}"})
    try:
        urllib.request.urlopen(req, timeout=30)
        st = 200
    except urllib.error.HTTPError as exc:
        st = exc.code
    verifier("un GET du jeton de l'outil sur sa route : 404, pas 401", st == 404, st)
    entree_outil = next((e for e in ouvertures(j_vb)[-1]["mcpServers"] if e["name"] == "proposer-un-sous-agent"), None) \
        if ouvertures(j_vb) else None
    if entree_outil:
        verifier("l'outil de l'interface non plus ne porte pas le jeton maître",
                 "jeton-de-test" not in json.dumps(entree_outil), entree_outil)

    # -- 2. un outil de lecture, en Confiance ---------------------------------
    reponse = t.get("reponse") or ""
    verifier("le tour finit sans erreur", t.get("erreur") is None, t.get("erreur"))
    verifier("la liste des outils est celle du serveur", "outils=lire_note,envoyer" in reponse, reponse)
    verifier("lecture déclarée, Confiance : accordée, le résultat revient à l'agent",
             'lire_note {"nom": "n"}' in reponse and "isError" not in reponse, reponse)

    # -- 3. le serveur tourne dans son bac -------------------------------------
    t = tour(s["id"], "MCP temoin lire_note {}")
    reponse = t.get("reponse") or ""
    verifier("le serveur tourne dans son bac (environnement du relais posé)",
             "HTTPS_PROXY" in reponse and "NODE_USE_ENV_PROXY" in reponse, reponse[:300])
    verifier("… sans les jetons de l'interface", "OBSIA_UI_TOKEN" not in reponse, reponse[:300])

    # -- 10. la marque {relais} ------------------------------------------------
    reponse = tour(s["id"], "MCP arguments lire_note {}").get("reponse") or ""
    verifier("la marque {relais} devient l'adresse du relais dans le bac",
             "--proxy-server=http://127.0.0.1:3128" in reponse and "{relais}" not in reponse, reponse)

    # -- 11. une appli du poste, par le relais ---------------------------------
    for chemin, attendu in (("/", "200 page /"), ("/index.html", "200 page /index.html")):
        reponse = tour(s["id"], f'MCP navigateur lire_note {{"nom": "http://127.0.0.1:{PORT_APPLI}{chemin}"}}').get("reponse") or ""
        verifier(f"l'appli du poste, déclarée, se joint par le relais ({chemin})", attendu in reponse, reponse)
    reponse = tour(s["id"], f'MCP navigateur lire_note {{"nom": "http://127.0.0.1:{PORT_HORS}/"}}').get("reponse") or ""
    # Refus de liste blanche : 403 qui se nomme depuis #290 ; l'interface garde le 503 muet.
    verifier("un port du poste hors liste est refusé par le relais", "403 refusé" in reponse, reponse)
    # Le port de l'interface, déclaré dans la fiche : refusé quand même (14).
    reponse = tour(s["id"], f'MCP navigateur lire_note {{"nom": "http://127.0.0.1:{PORT_UI}/"}}').get("reponse") or ""
    verifier("le relais réel refuse l'interface, même déclarée", "503 refusé" in reponse, reponse)

    # -- 7. deux tours, un seul pont -------------------------------------------
    verifier("plusieurs tours, une seule ouverture de session du pont", len(ouvertures(j_vb)) == 1,
             f"{len(ouvertures(j_vb))}")

    # -- 5. hors d'un tour ------------------------------------------------------
    url = entrees["faux"]["url"]
    _, r = requete("POST", url, {"jsonrpc": "2.0", "id": 9, "method": "tools/call",
                                 "params": {"name": "lire_note", "arguments": {"nom": "n"}}})
    resultat = r.get("result") or {}
    texte = "".join(b.get("text", "") for b in resultat.get("content", []))
    verifier("hors d'un tour, l'appel est refusé sans appeler le serveur",
             resultat.get("isError") is True and "aucun tour en cours" in texte, f"{r}")

    # -- 6. clé inconnue, serveur absent ---------------------------------------
    cle = url.split("/mcp-passerelle/")[1].split("/")[0]
    _, r = requete("POST", f"{base}/mcp-passerelle/inconnue/faux", {"jsonrpc": "2.0", "id": 1, "method": "tools/list"})
    verifier("une clé inconnue : erreur", "error" in r and "inconnue" in r["error"]["message"], f"{r}")
    _, r = requete("POST", f"{base}/mcp-passerelle/{cle}/autre", {"jsonrpc": "2.0", "id": 1, "method": "tools/list"})
    verifier("un serveur que la conversation n'a pas : erreur", "error" in r, f"{r}")
    req = urllib.request.Request(f"{base}/mcp-passerelle/{cle}/faux", method="POST",
                                 data=json.dumps({"jsonrpc": "2.0", "id": 1, "method": "tools/list"}).encode(),
                                 headers={"Content-Type": "application/json"})
    try:
        urllib.request.urlopen(req, timeout=10)
        statut = 200
    except urllib.error.HTTPError as exc:
        statut = exc.code
    verifier("sans le jeton de l'interface : 401", statut == 401, f"{statut}")

    # -- 4. non déclaré, en Dangereux -------------------------------------------
    _, s2 = requete("POST", f"{base}/sessions", {"version": v_dang["id"]})
    t = tour(s2["id"], 'MCP faux envoyer {"texte": "x"}', pendant=refuser)
    reponse = t.get("reponse") or ""
    verifier("non déclaré, Dangereux : la carte se pose quand même", vue.get("statut") == "en_attente", f"{vue}")
    verifier("refusé : le serveur n'est pas appelé, l'agent lit un refus",
             "isError Refusé" in reponse and "envoyer {" not in reponse, reponse)

    # -- 1 bis. opencode garde l'entrée stdio -----------------------------------
    _, s3 = requete("POST", f"{base}/sessions", {"version": v_oc["id"]})
    tour(s3["id"], "Bonjour")
    entrees_oc = ouvertures(j_oc)[-1]["mcpServers"] if ouvertures(j_oc) else []
    verifier("opencode, hors de la liste, garde l'entrée stdio",
             len(entrees_oc) == 1 and entrees_oc[0].get("command") == sys.executable, f"{entrees_oc}")

    # -- 8. conversation supprimée ----------------------------------------------
    requete("POST", f"{base}/sessions/{s['id']}/suppression", {})
    _, r = requete("POST", url, {"jsonrpc": "2.0", "id": 1, "method": "tools/list"})
    verifier("la conversation supprimée, sa clé ne sert plus", "error" in r, f"{r}")

    # -- 12. la forme origine --------------------------------------------------
    from obsia_ui import relais as module_relais
    for brute, premiere in (("GET http://h:81/ HTTP/1.1", "GET / HTTP/1.1"),
                            ("GET http://h:81 HTTP/1.1", "GET / HTTP/1.1"),
                            ("GET http://h:81/a?b=1 HTTP/1.1", "GET /a?b=1 HTTP/1.1")):
        _, _, tete = module_relais.Relais._decortiquer(brute, [brute, "Host: h:81"])
        verifier(f"le relais réécrit « {brute} » en forme origine",
                 (tete or b"").decode().startswith(premiere + "\r\n"), tete)
    # Une requête par connexion : sans quoi la suivante (Chromium garde sa
    # connexion au proxy) passerait brute, en forme absolue.
    brute = "GET http://h:81/a HTTP/1.1"
    _, _, tete = module_relais.Relais._decortiquer(
        brute, [brute, "Host: h:81", "Proxy-Connection: keep-alive", "Connection: keep-alive", "Keep-Alive: 300"])
    lignes_tete = (tete or b"").decode().split("\r\n")
    verifier("HTTP simple : une seule requête par connexion (Connection: close)",
             "Connection: close" in lignes_tete
             and not any(l.lower().startswith(("proxy-connection:", "keep-alive:", "connection: keep"))
                         for l in lignes_tete), lignes_tete)

    # -- 14. le relais ne joint pas l'interface ----------------------------------
    port_ui = srv.server_address[1]
    # 2e relecture de #289 : le bouclage se juge à la résolution, pas à la
    # chaîne — décimal, hexadécimal, IPv4 dans IPv6 et « 0 » y mènent aussi.
    for hote in ("127.0.0.1", "localhost", "127.0.1.1", "[::1]", "0.0.0.0",
                 "2130706433", "0x7f.0.0.1", "[::ffff:127.0.0.1]", "0"):
        verifier(f"le relais refuse l'interface elle-même ({hote}:{port_ui})",
                 module_relais.vise_l_interface(hote, port_ui, {port_ui}), hote)
    verifier("… pas une autre appli du poste", not module_relais.vise_l_interface("127.0.0.1", PORT_APPLI, {port_ui}))
    verifier("le port choisi d'avance est bien celui de l'interface", port_ui == PORT_UI, (port_ui, PORT_UI))
    # 2e relecture de #289 : des ports vides par défaut ouvraient le contrôle
    # à tout relais construit hors de `construire_serveur`. Les dire est obligatoire.
    try:
        module_relais.Relais(donnees)
        sans_ports = "construit"
    except TypeError:
        sans_ports = "refusé"
    verifier("un relais sans les ports de l'interface ne se construit pas", sans_ports == "refusé", sans_ports)
    verifier("… ni le même port sur une autre machine",
             not module_relais.vise_l_interface("192.168.1.9", port_ui, {port_ui}))
    _, _, tete = module_relais.Relais._decortiquer("GET http://h:81?x=1 HTTP/1.1", ["GET http://h:81?x=1 HTTP/1.1"])
    verifier("le relais réécrit une requête sans chemin mais avec paramètres",
             (tete or b"").decode().startswith("GET /?x=1 HTTP/1.1\r\n"), tete)

    # -- 9. le coffre -----------------------------------------------------------
    verifier("rien n'est écrit dans le coffre", empreinte(coffre) == avant)
finally:
    srv.shutdown()
    srv.server_close()
    appli.shutdown()
    hors_liste.shutdown()

# -- 15. la passerelle seule ---------------------------------------------------
from obsia_ui import passerelle_mcp  # noqa: E402


class _Faux:
    def __init__(self, nom):
        self.nom, self.ferme = nom, False

    def outils(self):
        return [{"name": "lire_note"}]

    def appeler(self, outil, valeurs):
        return "appelé"

    def fermer(self):
        self.ferme = True


class _Serveur:
    def __init__(self, nom, args=("a",)):
        self.nom, self.lancement, self.classes = nom, {"args": list(args)}, {}


ouverts, barriere = [], threading.Event()


def ouvrir_lent(serveur):
    barriere.wait(10)
    c = _Faux(serveur.nom)
    ouverts.append(c)
    return c


def appel(p, cle, nom, methode, params=None, ident=1):
    return p.traiter(cle, nom, {"jsonrpc": "2.0", "id": ident, "method": methode, "params": params or {}})


p = passerelle_mcp.Passerelle()
verifier("la passerelle a son propre jeton, jamais vide", len(p.jeton) >= 32, p.jeton)
p.inscrire("s1", [_Serveur("x")], ouvrir_lent)
cle = p.entrees("s1")[0]["url"].split("/")[-2]
barriere.set()
r = appel(p, cle, "x", "tools/list")
verifier("hors d'un tour, tools/list ne démarre rien", "error" in r and not ouverts, (r, ouverts))
jeton_tour = p.armer("s1", lambda d, c: True)
r = appel(p, cle, "x", "tools/list")
verifier("pendant un tour, tools/list ouvre le serveur", "result" in r and len(ouverts) == 1, r)
p.desarmer("s1", jeton_tour)
r = appel(p, cle, "x", "tools/list")
verifier("après le tour, un serveur déjà ouvert répond encore à tools/list",
         "result" in r and len(ouverts) == 1, r)

# Une ouverture qui finit après `fermer` est refermée, pas rangée.
p.fermer("s1")
barriere.clear()
p.armer("s1", lambda d, c: True)
fil = threading.Thread(target=lambda: appel(p, cle, "x", "tools/list"))
fil.start()
time.sleep(0.3)
p.fermer("s1")
barriere.set()
fil.join(10)
time.sleep(0.2)
verifier("une ouverture finie après la fermeture du pont est refermée", ouverts[-1].ferme, len(ouverts))

# Sur une entrée changée en vol : refermée, pas rangée sous le nom.
barriere.clear()
issue = {}
fil = threading.Thread(target=lambda: issue.update(r=appel(p, cle, "x", "tools/list")))
fil.start()
time.sleep(0.3)
p.inscrire("s1", [_Serveur("x", args=("b",))], ouvrir_lent)
barriere.set()
fil.join(10)
time.sleep(0.2)
verifier("une ouverture sur une entrée changée est refermée",
         ouverts[-1].ferme and "error" in issue.get("r", {}), issue)

# Une ouverture trop longue : erreur, pas d'attente sans fin.
barriere.clear()
p.delai_ouverture = 0.5
debut = time.time()
r = appel(p, cle, "x", "tools/list")
verifier("une ouverture trop longue rend une erreur au lieu de bloquer",
         "error" in r and time.time() - debut < 5, (r, time.time() - debut))
barriere.set()
time.sleep(0.3)
verifier("… et le serveur ouvert trop tard est refermé", ouverts[-1].ferme)

# Un serveur retiré entre le contrôle et l'appel : erreur JSON-RPC.
p.delai_ouverture = 30
appel(p, cle, "x", "tools/list")


def juge_qui_retire(demande, categorie):
    p.inscrire("s1", [], ouvrir_lent)
    return True


p.armer("s1", juge_qui_retire)
try:
    r = appel(p, cle, "x", "tools/call", {"name": "lire_note", "arguments": {}})
    verifier("un serveur retiré en vol : réponse JSON-RPC, pas d'exception", isinstance(r, dict), r)
except Exception as exc:  # noqa: BLE001
    verifier("un serveur retiré en vol : réponse JSON-RPC, pas d'exception", False, repr(exc))
p.oublier("s1")

# 2e relecture de #289 : une ouverture qui ne rend rien est une erreur dite,
# pas un KeyError.
p.inscrire("s2", [_Serveur("y")], lambda serveur: None)
cle2 = p.entrees("s2")[0]["url"].split("/")[-2]
p.armer("s2", lambda d, c: True)
try:
    r = appel(p, cle2, "y", "tools/list")
    verifier("une ouverture qui ne rend rien : erreur JSON-RPC, pas d'exception", "error" in r, r)
except Exception as exc:  # noqa: BLE001
    verifier("une ouverture qui ne rend rien : erreur JSON-RPC, pas d'exception", False, repr(exc))
p.oublier("s2")
verifier("la conversation oubliée, tout est refermé", all(c.ferme for c in ouverts), [c.ferme for c in ouverts])

print(f"\n{'Passerelle MCP : tout passe' if not echecs else f'{echecs} échec(s).'}")
sys.exit(1 if echecs else 0)
