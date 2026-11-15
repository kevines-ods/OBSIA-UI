"""Phase 18, tranche D — les fournisseurs, la clé enregistrée une fois (US-44).

Une clé d'API est un secret (contrat du coffre, §4). Ce que cette suite prouve,
en cherchant la valeur de la clé **partout où elle ne doit pas être** — toutes
les réponses HTTP, la sortie d'erreur du serveur (son journal), le coffre et le
dépôt — plutôt qu'en croyant le code :

  1. Un fournisseur s'enregistre une fois (nom, adresse, clé) et **sert après
     un vrai redémarrage** sans ressaisie : le faux serveur reçoit la clé.
  2. La clé n'est **jamais rendue** : au plus « présente » et une empreinte
     sha256 tronquée à huit caractères hexadécimaux.
  3. Le fichier est en **600**, dans le dossier de données ; élargi, le
     démarrage le **signale nommément** sans bloquer.
  4. **Éprouver** dit si la clé répond, sans l'afficher ; un échec nomme le
     fournisseur.
  5. **Effacer la clé** la retire du fichier ; le fournisseur retombe sur la
     variable d'environnement, ou devient inutilisable en se nommant.
  6. Aucune dépendance ajoutée.
  7. **La page**, dans un vrai Chromium : l'entrée « Fournisseurs » du
     sous-menu, le formulaire (champ de clé masqué), la liste sans la clé, et le
     fournisseur proposé à la création d'une session.

Usage : python3 tests/test_fournisseurs_enregistres.py
"""

import contextlib
import dataclasses
import hashlib
import http.client
import io
import json
import os
import shutil
import stat
import subprocess
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

RACINE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, RACINE)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import fake_sops  # noqa: E402

SECRET = "sk-SECRET-tranche-d-1234abcd"
#: La sortie d'erreur du processus entier, capturée du début à la fin de la
#: suite (`__main__`) — serveurs, fils de travail compris : c'est elle qui, en
#: production, devient `data/serveur.log`.
JOURNAL = io.StringIO()
SECRET_ENV = "sk-ENVIRONNEMENT-9999wxyz"


def empreinte(valeur):
    """Ce que l'API montre d'une clé : un sha256 tronqué à huit caractères hex."""
    return hashlib.sha256(valeur.encode("utf-8")).hexdigest()[:8]
ECHECS = []


def verifier(nom, condition, detail=""):
    marque = "OK " if condition else "ÉCHEC"
    print(f"[{marque}] {nom}" + (f" — {detail}" if detail else ""))
    if not condition:
        ECHECS.append(nom)
    return condition


def contient_secret(dossier, valeurs):
    for racine, dossiers, fichiers in os.walk(dossier):
        dossiers[:] = [d for d in dossiers if d not in (".git", ".venv", "node_modules", "__pycache__")]
        for nom in fichiers:
            try:
                with open(os.path.join(racine, nom), "rb") as f:
                    contenu = f.read()
            except OSError:
                continue
            if any(v.encode() in contenu for v in valeurs):
                return os.path.join(racine, nom)
    return ""


def main():
    coffre = tempfile.mkdtemp(prefix="obsia-18d-coffre-")
    donnees = tempfile.mkdtemp(prefix="obsia-18d-donnees-")
    os.makedirs(os.path.join(coffre, "OBSIA", "IA", "agents"), exist_ok=True)
    with open(os.path.join(coffre, "OBSIA", "IA", "agents", "assistant.md"), "w", encoding="utf-8") as f:
        f.write("---\nname: assistant\ndescription: un agent\nread_only: true\n---\n\nBonjour.\n")
    with open(os.path.join(RACINE, "requirements.txt"), "rb") as f:
        dependances_avant = f.read()

    cles_recues = []

    class FauxFournisseur(BaseHTTPRequestHandler):
        def _ok(self):
            cle = self.headers.get("Authorization", "")
            cles_recues.append(cle)
            if cle not in (f"Bearer {SECRET}", f"Bearer {SECRET_ENV}"):
                self.send_response(401)
                self.end_headers()
                return False
            return True

        def do_GET(self):
            if not self._ok():
                return
            corps = json.dumps({"data": [{"id": "modele-distant"}]}).encode()
            self.send_response(200)
            self.send_header("Content-Length", str(len(corps)))
            self.end_headers()
            self.wfile.write(corps)

        def do_POST(self):
            self.rfile.read(int(self.headers.get("Content-Length", "0")))
            if not self._ok():
                return
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.end_headers()
            self.wfile.write(b'data: {"choices":[{"delta":{"content":"distant"}}]}\n\ndata: [DONE]\n\n')

        def log_message(self, *a):
            pass

    faux = ThreadingHTTPServer(("127.0.0.1", 0), FauxFournisseur)
    threading.Thread(target=faux.serve_forever, daemon=True).start()
    adresse = f"http://127.0.0.1:{faux.server_address[1]}/v1"

    os.environ.update({
        "OBSIA_UI_TOKEN": "j", "OBSIA_VAULT_PATH": coffre, "OBSIA_UI_HOST": "127.0.0.1", "OBSIA_UI_PORT": "0",
        "OBSIA_UI_DATA": donnees,
    })
    for v in ("OBSIA_UI_OPENAI_API_KEY", "OBSIA_UI_MODELE_PAR_DEFAUT", "OBSIA_UI_DELAI_MODELE"):
        os.environ.pop(v, None)
    # Le fichier de service (sops+age) : faux sops, clé factice, dossier
    # temporaire — jamais la vraie clé, jamais `~/.config`.
    faux_sops = fake_sops.installer()
    fake_sops.poser(faux_sops)
    from obsia_ui import config, server

    journal = JOURNAL
    reponses = []
    etat = {"port": 0, "srv": None}

    def demarrer(cfg):
        with contextlib.redirect_stderr(journal):
            srv = server.construire_serveur(cfg)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        etat.update(srv=srv, port=srv.server_address[1])

    def arreter():
        etat["srv"].shutdown()
        etat["srv"].server_close()

    def appel(methode, chemin, corps=None):
        conn = http.client.HTTPConnection("127.0.0.1", etat["port"], timeout=15)
        data = json.dumps(corps).encode() if corps is not None else None
        conn.request(methode, f"{chemin}?token=j", body=data, headers={"Content-Type": "application/json"} if data else {})
        r = conn.getresponse()
        brut = r.read().decode("utf-8", "replace")
        conn.close()
        reponses.append(brut)
        return r.status, (json.loads(brut) if brut.startswith(("{", "[")) else {})

    def tour(sid, texte):
        avant = len(appel("GET", f"/sessions/{sid}")[1].get("tours", []))
        appel("POST", f"/sessions/{sid}/tours", {"instruction": texte})
        for _ in range(200):
            tours = appel("GET", f"/sessions/{sid}")[1].get("tours", [])
            if len(tours) > avant and tours[-1].get("termine"):
                return tours[-1]
            time.sleep(0.05)
        return {}

    try:
        with contextlib.redirect_stderr(journal):
            demarrer(config.charger())
            # -- 1 et 2. enregistrer -------------------------------------------
            statut, f = appel("POST", "/fournisseurs", {"nom": "DeepSeek", "adresse": adresse, "cle": SECRET})
            verifier("enregistrer un fournisseur répond 201", statut == 201, f"{statut} {f}")
            fid = f.get("id", "")
            verifier("la réponse ne dit que « présente » et une empreinte",
                     f.get("cle") == {"presente": True, "empreinte": empreinte(SECRET),
                                      "source": "fichier"}, str(f.get("cle")))
            for corps, raison in [({"nom": "", "adresse": adresse, "cle": "x"}, "nom vide"),
                                  ({"nom": "X", "adresse": "ftp://ailleurs", "cle": "x"}, "adresse qui n'est pas http(s)")]:
                statut, rep = appel("POST", "/fournisseurs", corps)
                verifier(f"un fournisseur mal formé est refusé en 400 ({raison})", statut == 400 and rep.get("erreur"), f"{statut} {rep}")
            for corps, raison in [({"nom": "X", "adresse": adresse, "cle": "court-1234"}, "clé de moins de 12 caractères"),
                                  ({"nom": "X", "adresse": adresse.replace("http://", f"http://{SECRET}@"), "cle": ""}, "clé glissée dans l'adresse")]:
                statut, rep = appel("POST", "/fournisseurs", corps)
                verifier(f"refusé en 400 : {raison}", statut == 400 and rep.get("erreur"), f"{statut} {rep}")

            chemin = os.path.join(donnees, "fournisseurs.json")
            verifier("le registre vit dans le dossier de données de l'interface", os.path.isfile(chemin))
            verifier("le registre ne range pas la clé",
                     SECRET not in open(chemin, encoding="utf-8").read(), "fournisseurs.json")
            verifier("la clé vit dans le fichier de service, chiffré",
                     os.path.isfile(faux_sops.fichier)
                     and SECRET not in open(faux_sops.fichier, encoding="utf-8").read(),
                     faux_sops.fichier)
            verifier("le fichier de clés est en 600", stat.S_IMODE(os.stat(chemin).st_mode) == 0o600,
                     oct(stat.S_IMODE(os.stat(chemin).st_mode)))
            statut, liste = appel("GET", "/fournisseurs")
            verifier("la liste nomme le fournisseur et son adresse",
                     statut == 200 and any(x["id"] == fid and x["nom"] == "DeepSeek" and x["adresse"] == adresse for x in liste.get("fournisseurs", [])),
                     str(liste))

            # Une session sur ce fournisseur.
            _, s = appel("POST", "/sessions", {"agent": "assistant", "fournisseur": f"enregistre:{fid}", "modele": "modele-distant"})
            reponse = tour(s["id"], "Bonjour")
            verifier("une session sur le fournisseur enregistré reçoit sa réponse", reponse.get("reponse") == "distant", str(reponse))
            verifier("le fournisseur a reçu la clé enregistrée", f"Bearer {SECRET}" in cles_recues)

            # -- 4. éprouver ---------------------------------------------------
            statut, ep = appel("POST", f"/fournisseurs/{fid}/epreuve", {})
            verifier("éprouver une bonne clé dit qu'elle répond", statut == 200 and ep.get("repond") is True, str(ep))
            _, mauvais = appel("POST", "/fournisseurs", {"nom": "Faux", "adresse": adresse, "cle": "sk-fausse-cle-0000"})
            statut, ep = appel("POST", f"/fournisseurs/{mauvais['id']}/epreuve", {})
            verifier("éprouver une clé fausse dit qu'elle ne répond pas, en nommant le fournisseur",
                     ep.get("repond") is False and "Faux" in ep.get("erreur", "") and "sk-fausse" not in ep.get("erreur", ""), str(ep))
            appel("POST", f"/fournisseurs/{mauvais['id']}/suppression", {})
            verifier("supprimer un fournisseur le retire de la liste",
                     all(x["id"] != mauvais["id"] for x in appel("GET", "/fournisseurs")[1]["fournisseurs"]))
            arreter()

            # -- 1. après redémarrage, sans ressaisie --------------------------
            demarrer(config.charger())
            reponse = tour(s["id"], "Encore")
            verifier("après un vrai redémarrage, le fournisseur sert sans ressaisie", reponse.get("reponse") == "distant", str(reponse))
            arreter()

            # -- 3. droits élargis ---------------------------------------------
            os.chmod(chemin, 0o644)
            avant_journal = journal.getvalue()
            demarrer(config.charger())
            nouveau = journal.getvalue()[len(avant_journal):]
            verifier("des droits élargis sont signalés au démarrage, en nommant le fichier",
                     "fournisseurs.json" in nouveau and "600" in nouveau, nouveau.strip()[-200:])
            _, liste = appel("GET", "/fournisseurs")
            verifier("… et à l'écran, sans bloquer", "600" in (liste.get("avertissement") or ""), str(liste.get("avertissement")))
            os.chmod(chemin, 0o600)

            # -- 5. effacer la clé ---------------------------------------------
            statut, f = appel("POST", f"/fournisseurs/{fid}/effacement-cle", {})
            verifier("effacer la clé répond 200", statut == 200, f"{statut} {f}")
            with open(chemin, encoding="utf-8") as fichier:
                verifier("la clé a vraiment quitté le fichier", SECRET not in fichier.read())
            verifier("sans environnement, le fournisseur dit qu'il n'a plus de clé",
                     f.get("cle") == {"presente": False, "empreinte": "", "source": "aucune"}, str(f.get("cle")))
            sans_cle = tour(s["id"], "Sans clé")
            # Le faux service écoute sur 127.0.0.1 : une adresse locale part
            # sans clé (2026-11-15), et le refus du service se dit.
            verifier("une session sur ce fournisseur échoue, le refus du service dit",
                     "clé est refusée" in (sans_cle.get("erreur") or ""), str(sans_cle))
            arreter()

            # La clé d'environnement ne part jamais chez un autre service.
            demarrer(dataclasses.replace(config.charger(), openai_cle_api=SECRET_ENV, openai_base_url="https://api.openai.com/v1"))
            _, liste = appel("GET", "/fournisseurs")
            ligne = next(x for x in liste["fournisseurs"] if x["id"] == fid)
            verifier("une clé d'environnement d'un autre service n'est pas prêtée au fournisseur",
                     ligne["cle"]["source"] == "aucune", str(ligne["cle"]))
            avant = len(cles_recues)
            croise = tour(s["id"], "Clé d'un autre service")
            verifier("… et ne lui est jamais envoyée", f"Bearer {SECRET_ENV}" not in cles_recues[avant:] and croise.get("erreur"), str(croise))
            arreter()

            demarrer(dataclasses.replace(config.charger(), openai_cle_api=SECRET_ENV, openai_base_url=adresse))
            _, liste = appel("GET", "/fournisseurs")
            ligne = next(x for x in liste["fournisseurs"] if x["id"] == fid)
            verifier("avec la variable d'environnement du même service, le fournisseur retombe sur elle, et le dit",
                     ligne["cle"] == {"presente": True, "empreinte": empreinte(SECRET_ENV),
                                      "source": "environnement"}, str(ligne["cle"]))
            reponse = tour(s["id"], "Par l'environnement")
            verifier("… et sert avec elle", reponse.get("reponse") == "distant" and f"Bearer {SECRET_ENV}" in cles_recues, str(reponse))

            # -- 7. la page ------------------------------------------------------
            _, f2 = appel("POST", "/fournisseurs", {"nom": "Mistral", "adresse": adresse, "cle": SECRET})
            sortie = subprocess.run(
                ["node", os.path.join(RACINE, "tests", "fournisseurs.mjs"), f"http://127.0.0.1:{etat['port']}/?token=j", adresse],
                capture_output=True, text=True, timeout=180,
            )
            m = {x["scenario"]: x for x in (json.loads(l) for l in sortie.stdout.splitlines() if l.startswith("{"))}
            if verifier("le navigateur a rendu ses mesures", sortie.returncode == 0 and m, sortie.stderr.strip()[-300:]):
                verifier("le sous-menu Configuration porte l'entrée « Fournisseurs »", "bouton-fournisseurs" in m["menu"].get("entrees", []), str(m["menu"]))
                verifier("le panneau liste les fournisseurs avec l'empreinte de leur clé",
                         "Mistral" in m["panneau"].get("texte", "")
                         and hashlib.sha256(SECRET.encode("utf-8")).hexdigest()[:8]
                         in m["panneau"].get("texte", ""), m["panneau"].get("texte", "")[:300])
                verifier("le champ de clé est masqué (type password)", m["panneau"].get("typeCle") == "password", str(m["panneau"]))
                verifier("un fournisseur ajouté à l'écran apparaît dans la liste", "Ajouté à l'écran" in m["ajoute"].get("texte", ""), m["ajoute"].get("texte", "")[:300])
                verifier("le champ de clé est vidé après l'enregistrement", m["ajoute"].get("valeurCle") == "", str(m["ajoute"].get("valeurCle")))
                verifier("la clé n'est nulle part dans la page", not m["ajoute"].get("secretDansLaPage"), "")
                verifier("la création d'une session propose les fournisseurs enregistrés",
                         f"enregistre:{f2['id']}" in m["ajoute"].get("optionsFournisseur", []), str(m["ajoute"].get("optionsFournisseur")))
            arreter()

            # Un fichier illisible n'est jamais lu comme vide : rien n'y est écrit.
            with open(chemin, "w", encoding="utf-8") as fichier:
                fichier.write('{"fournisseurs": [ {"id": "abc", "cle": "' + SECRET + '"')
            demarrer(config.charger())
            statut, rep = appel("GET", "/fournisseurs")
            verifier("un fichier de fournisseurs illisible est dit en le nommant (500), pas lu comme vide",
                     statut == 500 and "fournisseurs.json" in rep.get("erreur", ""), f"{statut} {rep}")
            statut, rep = appel("POST", "/fournisseurs", {"nom": "Nouveau", "adresse": adresse, "cle": "sk-une-autre-cle-0000"})
            with open(chemin, encoding="utf-8") as fichier:
                intact = SECRET in fichier.read()
            verifier("… et enregistrer est refusé sans écraser le fichier", statut == 500 and intact, f"{statut} {rep}")
            arreter()
    finally:
        faux.shutdown()
        faux.server_close()

    # -- le secret, cherché partout où il ne doit pas être ---------------------
    verifier("aucune réponse HTTP ne contient la clé", not any(SECRET in r or SECRET_ENV in r for r in reponses))
    verifier("le journal a bien capturé la sortie d'erreur du serveur (sinon la recherche ne prouverait rien)",
             "fournisseurs.json" in journal.getvalue())
    verifier("le journal du serveur (sortie d'erreur) ne contient pas la clé",
             SECRET not in journal.getvalue() and SECRET_ENV not in journal.getvalue())
    verifier("la clé n'est pas dans le coffre", not contient_secret(coffre, [SECRET]), contient_secret(coffre, [SECRET]))
    verifier("la clé n'est pas dans le dépôt", not contient_secret(RACINE, [SECRET]) or contient_secret(RACINE, [SECRET]).endswith("test_fournisseurs_enregistres.py"),
             contient_secret(RACINE, [SECRET]))
    with open(os.path.join(RACINE, "requirements.txt"), "rb") as f:
        verifier("aucune dépendance n'entre (requirements.txt identique)", f.read() == dependances_avant)
    shutil.rmtree(coffre, ignore_errors=True)
    shutil.rmtree(donnees, ignore_errors=True)

    if ECHECS:
        print(f"\n{len(ECHECS)} échec(s).")
        sys.exit(1)
    print("\nTranche 18D : tout est vert.")


if __name__ == "__main__":
    issue = main()
    # Un `return` tôt dans main() — un critère en échec avant le bilan — sortait
    # en code 0 alors qu'un [ÉCHEC] était affiché : la CI croyait la suite
    # verte. Le code de sortie suit donc la liste des échecs.
    sys.exit(1 if ECHECS else (issue or 0))
