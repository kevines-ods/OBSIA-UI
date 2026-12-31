"""Harnais d'outils — tranche H1, à travers le vrai serveur (2026-11-15).

Une conversation ouverte sur une version directe **cochée** : le modèle appelle
`lire`, la demande passe par la décision de la session (niveau Confiance :
lecture du coffre accordée d'office, écrite au fil), le contenu revient au
modèle, et sa réponse finale s'affiche. Une version **décochée** n'envoie
aucun outil.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, HTTPServer

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

echecs = 0


def verifier(libelle: str, condition: bool, detail="") -> None:
    global echecs
    if condition:
        print(f"OK    {libelle}")
    else:
        echecs += 1
        print(f"ÉCHEC {libelle} — {detail}")


corps_recus = []


class FauxModele(BaseHTTPRequestHandler):
    """Appelle `lire` tant qu'il n'a pas de résultat, puis répond avec lui."""

    def do_GET(self):
        corps = json.dumps({"data": [{"id": "m"}]}).encode()
        self.send_response(200)
        self.send_header("Content-Length", str(len(corps)))
        self.end_headers()
        self.wfile.write(corps)

    def do_POST(self):
        corps = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        corps_recus.append(corps)
        resultats = [m["content"] for m in corps["messages"] if m.get("role") == "tool"]
        demande = next((m["content"] for m in corps["messages"] if m.get("role") == "user"), "")
        if corps.get("tools") and not resultats and demande.startswith("Écris"):
            cible = demande.split(" ", 1)[1]
            delta = {"tool_calls": [{"index": 0, "id": "e1", "type": "function",
                                     "function": {"name": "ecrire",
                                                  "arguments": json.dumps({"chemin": cible, "contenu": "écrit par le modèle\n"})}}]}
        elif corps.get("tools") and demande.startswith("Boucle"):
            # H5 : un modèle qui n'en finit pas de répéter le même appel.
            delta = {"tool_calls": [{"index": 0, "id": f"b{len(resultats)}", "type": "function",
                                     "function": {"name": "lire",
                                                  "arguments": json.dumps({"chemin": "PROJETS/demo/demo — résumé.md"})}}]}
        elif corps.get("tools") and demande.startswith("Vagabonde"):
            # H5 : un modèle qui enchaîne des appels tous différents — le plafond.
            delta = {"tool_calls": [{"index": 0, "id": f"v{len(resultats)}", "type": "function",
                                     "function": {"name": "lire",
                                                  "arguments": json.dumps({"chemin": f"PROJETS/demo/fichier-{len(resultats)}.md"})}}]}
        elif demande.startswith("Tais-toi") or (resultats and demande.startswith("Lis puis tais-toi")):
            # Le flux se ferme sans un mot, ou avec du blanc, ou après avoir seulement réfléchi.
            delta = {"content": "\n "} if "blanc" in demande else (
                {"reasoning_content": "Je réfléchis."} if "réfléchis" in demande else {})
        elif corps.get("tools") and not resultats and demande.startswith("Lance "):
            delta = {"tool_calls": [{"index": 0, "id": "t1", "type": "function",
                                     "function": {"name": "terminal",
                                                  "arguments": json.dumps({"commande": demande[len("Lance "):]})}}]}
        elif corps.get("tools") and not resultats:
            delta = {"tool_calls": [{"index": 0, "id": "c1", "type": "function",
                                     "function": {"name": "lire",
                                                  "arguments": json.dumps({"chemin": "PROJETS/demo/demo — résumé.md"})}}]}
        else:
            delta = {"content": "J'ai lu : " + (resultats[0] if resultats else "rien")}
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.end_headers()
        self.wfile.write(f"data: {json.dumps({'choices': [{'delta': delta}]})}\n\n".encode())
        self.wfile.write(b"data: [DONE]\n\n")

    def log_message(self, *a):
        pass


def requete(methode, url, corps=None):
    req = urllib.request.Request(url, data=json.dumps(corps).encode() if corps is not None else None, method=methode,
                                 headers={"Authorization": "Bearer jeton-de-test", "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=5) as rep:
            return rep.status, json.loads(rep.read())
    except urllib.error.HTTPError as exc:
        return exc.code, json.loads(exc.read())


def tour(base, id_version, instruction, pendant=None, **plus):
    _, s = requete("POST", f"{base}/sessions", {"version": id_version, **plus})
    requete("POST", f"{base}/sessions/{s['id']}/tours", {"instruction": instruction})
    if pendant:
        pendant(s["id"])
    fin = time.time() + 15
    while time.time() < fin:
        _, etat = requete("GET", f"{base}/sessions/{s['id']}")
        if etat["tours"] and etat["tours"][-1]["termine"]:
            return etat["tours"][-1]
        time.sleep(0.1)
    raise TimeoutError("le tour ne finit pas")


temp = tempfile.mkdtemp(prefix="obsia-harnais-session-")
os.makedirs(os.path.join(temp, "OBSIA", "IA", "agents"))
with open(os.path.join(temp, "OBSIA", "IA", "agents", "assistant.md"), "w", encoding="utf-8") as f:
    f.write("---\nschema: 1\nkind: agent\nname: assistant\ndescription: test\nskills: []\nread_only: false\n---\n\nAgent.\n")
os.makedirs(os.path.join(temp, "PROJETS", "demo"))
with open(os.path.join(temp, "PROJETS", "demo", "demo — résumé.md"), "w", encoding="utf-8") as f:
    f.write("Le fruit du jour est la banane. ghp_A1b2C3d4E5f6G7h8I9j0KlMnOpQr")

# Le projet « demo » a son dépôt, et un worktree hors du coffre.
depot = os.path.join(temp, "PROJETS", "demo", "code")
hors_coffre = tempfile.mkdtemp(prefix="obsia-harnais-wt-", dir="/var/tmp")
du_projet = os.path.join(hors_coffre, "assistant-essai")
for args in (["init", "-q", depot],
             ["-C", depot, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "--allow-empty", "-m", "d"],
             ["-C", depot, "worktree", "add", "-q", "-b", "essai", du_projet]):
    subprocess.run(["git", *args], check=True, capture_output=True)

modele = HTTPServer(("127.0.0.1", 0), FauxModele)
threading.Thread(target=modele.serve_forever, daemon=True).start()
donnees = os.path.join(temp, "data")
os.makedirs(donnees)
with open(os.path.join(donnees, "fournisseurs.json"), "w", encoding="utf-8") as f:
    json.dump({"fournisseurs": [{"id": "loc", "nom": "local", "adresse": f"http://127.0.0.1:{modele.server_address[1]}/v1"}]}, f)

os.environ.update(OBSIA_UI_TOKEN="jeton-de-test", OBSIA_VAULT_PATH=temp, OBSIA_UI_HOST="127.0.0.1",
                  OBSIA_UI_PORT="0", OBSIA_UI_DATA=donnees)
os.environ.pop("OBSIA_UI_OPENAI_API_KEY", None)
from obsia_ui import config, server, versions  # noqa: E402

registre = versions.Registre(donnees)
cochee = registre.creer("avec outils", "assistant", "enregistre:loc", "m", niveau="confiance", outils_harnais=True)
decochee = registre.creer("sans outils", "assistant", "enregistre:loc", "m", niveau="confiance")

srv = server.construire_serveur(config.charger())
base = f"http://127.0.0.1:{srv.server_address[1]}"
threading.Thread(target=srv.serve_forever, daemon=True).start()
time.sleep(0.2)

t = tour(base, cochee["id"], "Lis la note de démo.")
verifier("le tour finit sans erreur", t.get("erreur") is None, t.get("erreur"))
verifier("l'outil est offert au modèle", bool(corps_recus) and bool(corps_recus[0].get("tools")))
verifier("le contenu lu revient au modèle, sa réponse s'affiche", "banane" in (t.get("reponse") or ""), t.get("reponse"))
perm = t.get("permission") or {}
verifier("la lecture passe par la décision de la session, écrite au fil",
         perm.get("statut") == "acceptee_auto" and perm.get("genre") == "read", perm)

verifier("modèle local : rien n'est masqué", "ghp_A1b2" in (t.get("reponse") or ""), t.get("reponse"))

# Le même fournisseur, jugé distant par la session : ce que l'outil rend part
# masqué (la construction du fournisseur, elle, le garde local et sans clé).
from obsia_ui.gestionnaire import sessions as module_sessions  # noqa: E402
vrai_juge = module_sessions.modele_local
module_sessions.modele_local = lambda config, fournisseur: False
try:
    t = tour(base, cochee["id"], "Lis la note de démo.")
finally:
    module_sessions.modele_local = vrai_juge
verifier("modèle distant : le jeton ne part pas, le reste oui",
         "banane" in (t.get("reponse") or "") and "ghp_A1b2" not in (t.get("reponse") or ""), t.get("reponse"))
verifier("… et l'écran le dit", any("masquée" in a for a in t.get("avis") or []), t.get("avis"))

# H3 : écrire, au niveau Autonome (écriture en zone accordée d'office) puis
# au niveau Prudent (écriture hors zone refusée d'office).
autonome = registre.creer("autonome", "assistant", "enregistre:loc", "m", niveau="autonome", outils_harnais=True)
t = tour(base, autonome["id"], "Écris PROJETS/demo/ecrit.md")
ecrit = os.path.join(temp, "PROJETS", "demo", "ecrit.md")
verifier("Autonome : l'écriture en zone est faite", os.path.exists(ecrit) and "écrit par le modèle" in open(ecrit).read(),
         t.get("reponse"))
perm = t.get("permission") or {}
verifier("… par la décision de la session, diff à l'écran",
         perm.get("statut") == "acceptee_auto" and perm.get("genre") == "edit" and "+écrit par le modèle" in (perm.get("apercu") or ""), perm)
verifier("… avec ses témoins", os.path.isdir(os.path.join(temp, "_MAINTENANCE", "previews")))
hors = os.path.join(tempfile.mkdtemp(prefix="obsia-hors-zone-"), "x.md")
t = tour(base, cochee["id"], f"Écris {hors}")
verifier("Confiance : une écriture hors zone est refusée, rien n'est écrit",
         not os.path.exists(hors) and "Refusé" in (t.get("reponse") or ""), t.get("reponse"))
verifier("… et le modèle lit que le refus vient d'OBSIA-UI, pas de la personne",
         "d'office par OBSIA-UI" in (t.get("reponse") or ""), t.get("reponse"))

# H4 : le terminal.
t = tour(base, autonome["id"], "Lance echo bonjour-terminal; pwd")
verifier("local, Autonome : la commande tourne, sa sortie revient au modèle",
         "bonjour-terminal" in (t.get("reponse") or "") and os.path.realpath(temp) in (t.get("reponse") or ""), t.get("reponse"))
verifier("… et l'écran la suit jusqu'au bout", (t.get("terminal") or {}).get("en_cours") is False
         and "bonjour-terminal" in (t.get("terminal") or {}).get("sortie", ""), t.get("terminal"))


def attendre_puis(geste):
    def _(id_session):
        fin = time.time() + 8
        while time.time() < fin:
            _, etat = requete("GET", f"{base}/sessions/{id_session}")
            dernier = etat["tours"][-1] if etat["tours"] else {}
            if geste(id_session, dernier):
                return
            time.sleep(0.2)
    return _


def refuser_la_demande(id_session, dernier):
    p = dernier.get("permission") or {}
    if p.get("statut") == "en_attente":
        requete("POST", f"{base}/sessions/{id_session}/permission", {"id": p["id"], "accepte": False})
        return True
    return False


vrai_juge = module_sessions.modele_local
module_sessions.modele_local = lambda config, fournisseur: False
try:
    t = tour(base, autonome["id"], "Lance git push -f; touch distant.txt", pendant=attendre_puis(refuser_la_demande))
finally:
    module_sessions.modele_local = vrai_juge
verifier("distant, Autonome : une action importante se demande ; refusée, rien ne tourne",
         (t.get("permission") or {}).get("statut") == "refusee" and not os.path.exists(os.path.join(temp, "distant.txt")),
         t.get("permission"))

# SSH demandé aussi à un modèle local (2026-11-20) : la commande traverse
# bien la session jusqu'à `niveaux.decider`.
t = tour(base, autonome["id"], "Lance ssh -V; touch local-ssh.txt", pendant=attendre_puis(refuser_la_demande))
verifier("local, Autonome : ssh se demande ; refusée, rien ne tourne",
         (t.get("permission") or {}).get("statut") == "refusee" and not os.path.exists(os.path.join(temp, "local-ssh.txt")),
         t.get("permission"))


os.makedirs(os.path.join(du_projet, ".github"))
with open(os.path.join(du_projet, ".cache-secret"), "w", encoding="utf-8") as f:
    f.write("MOTIF caché")
for projet, attendu in (({"projet": "demo"}, True), ({}, False)):
    cible = os.path.join(du_projet, ".github", f"essai-{attendu}.yml")
    t = tour(base, autonome["id"], f"Écris {cible}", **projet)
    verifier(f"{'conversation du projet' if attendu else 'sans projet'} : ecrire dans un dossier caché de son worktree, {attendu}",
             os.path.exists(cible) == attendu and (t.get("permission") or {}).get("statut") != "en_attente", t.get("reponse"))
t = tour(base, autonome["id"], f"Lance grep -r MOTIF {du_projet}; echo fin", projet="demo")
verifier("… une recherche dans ce worktree saute les fichiers cachés",
         "fin" in (t.get("reponse") or "") and "MOTIF caché" not in (t.get("reponse") or ""), t.get("reponse"))


def arreter_la_commande(id_session, dernier):
    if (dernier.get("terminal") or {}).get("en_cours"):
        requete("POST", f"{base}/sessions/{id_session}/arret-commande", {})
        return True
    return False


debut = time.time()
t = tour(base, autonome["id"], "Lance echo debut; sleep 30", pendant=attendre_puis(arreter_la_commande))
verifier("le bouton arrête la commande, le tour continue et le modèle le sait",
         time.time() - debut < 12 and "arrêtée par la personne" in (t.get("reponse") or "") and t.get("erreur") is None,
         (round(time.time() - debut, 1), t.get("reponse")))

# H5 : la boucle, puis le plafond.
t = tour(base, autonome["id"], "Boucle")
verifier("à la boucle (même appel répété), le tour s'arrête tôt, se marque et garde une trace par appel",
         t.get("boucle_harnais") is True and not t.get("plafond_harnais")
         and len(t.get("appels_harnais") or []) == 2
         and t["appels_harnais"][0]["issue"] == "fait",
         (t.get("boucle_harnais"), t.get("plafond_harnais"), len(t.get("appels_harnais") or [])))
verifier("… la réponse dit la boucle et liste les appels faits",
         "Boucle détectée" in (t.get("reponse") or "") and "Appels faits (2)" in (t.get("reponse") or ""),
         (t.get("reponse") or "")[-200:])

t = tour(base, autonome["id"], "Vagabonde")
verifier("au plafond (appels tous différents), le tour s'arrête, se marque et garde une trace par appel",
         t.get("plafond_harnais") is True and not t.get("boucle_harnais")
         and len(t.get("appels_harnais") or []) == 25,
         (t.get("plafond_harnais"), len(t.get("appels_harnais") or [])))
verifier("… la réponse liste les appels faits", "Appels faits (25)" in (t.get("reponse") or ""), (t.get("reponse") or "")[-200:])

# Accès par dossier (2026-12-26) : la règle vaut dès l'appel suivant, sans redémarrer.
demo = os.path.join(temp, "PROJETS", "demo")
regle = {"PROJETS/demo": {"defaut": "cache", "obsia-admin": "ecrit", "inode": os.stat(demo).st_ino}}
with open(os.path.join(donnees, "acces.json"), "w", encoding="utf-8") as f:
    json.dump({"regles": regle}, f)
for quoi, instruction in (("lire", "Lis la note de démo."), ("terminal", "Lance cat PROJETS/demo/*; echo fini"),
                          ("ecrire", "Écris PROJETS/demo/reserve.md")):
    t = tour(base, autonome["id"], instruction)
    reponse = t.get("reponse") or ""
    fichier_cree = os.path.exists(os.path.join(demo, "reserve.md"))
    # Vu une fois en CI (2026-12-31) avec une réponse vide : le détail doit
    # départager un tour raté d'une écriture passée malgré la règle.
    verifier(f"note réservée : {quoi} ne la rend pas à la conversation",
             "banane" not in reponse and ("Refusé" in reponse or "fini" in reponse)
             and not fichier_cree,
             {"fichier_cree": fichier_cree, "erreur": t.get("erreur"), "arrete": t.get("arrete"),
              "interrompu": t.get("interrompu"), "reponse": reponse,
              "permission": t.get("permission"), "appels": t.get("appels_harnais")})
with open(os.path.join(donnees, "acces.json"), "w", encoding="utf-8") as f:
    json.dump({"regles": {"PROJETS/parti": regle["PROJETS/demo"]}}, f)
t = tour(base, autonome["id"], "Lis la note de démo.")
verifier("règle sans son dossier : refus qui la nomme", "PROJETS/parti" in (t.get("reponse") or "")
         and "banane" not in (t.get("reponse") or ""), t.get("reponse"))
os.unlink(os.path.join(donnees, "acces.json"))

corps_recus.clear()
t = tour(base, decochee["id"], "Bonjour.")
verifier("une version décochée n'envoie aucun outil", corps_recus and "tools" not in corps_recus[0], list(corps_recus[0]) if corps_recus else None)


def dit_muet(t):
    return sum("n'a rien répondu" in a for a in t.get("avis") or [])


verifier("un tour qui répond ne dit pas que le modèle s'est tu", dit_muet(t) == 0 and t.get("reponse"), t.get("avis"))
for quoi, version, instruction, appels in (
        ("sans outils", decochee, "Tais-toi", 0),
        ("avec outils", cochee, "Tais-toi", 0),
        ("du blanc pour toute réponse", decochee, "Tais-toi, en blanc", 0),
        ("un raisonnement sans réponse", decochee, "Tais-toi, mais réfléchis", 0),
        ("muet après un appel d'outil", cochee, "Lis puis tais-toi", 1)):
    t = tour(base, version["id"], instruction)
    verifier(f"modèle muet, {quoi} : le fil le dit une fois, sans en faire une erreur",
             dit_muet(t) == 1 and t.get("erreur") is None and not (t.get("reponse") or "").strip()
             and len(t.get("appels_harnais") or []) == appels,
             {c: t.get(c) for c in ("avis", "erreur", "reponse", "appels_harnais")})

srv.shutdown()
modele.shutdown()
shutil.rmtree(hors_coffre)
print()
print("Toutes les vérifications passent." if not echecs else f"{echecs} échec(s).")
sys.exit(1 if echecs else 0)
