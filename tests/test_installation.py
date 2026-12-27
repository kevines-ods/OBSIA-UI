"""DESIGN §1 bis, étape 4 (2026-12-09) : l'application s'installe — manifeste
lu sans erreur, servi sans jeton, qui n'en porte aucun ; sans jeton, la page le
dit et propose d'appairer l'appareil (l'application installée sur iPhone ne
partage pas la mémoire de Safari) ; d'un lien collé, elle ne garde que le jeton
et recharge sa propre racine (Chromium)."""
import contextlib
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time

ICI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(ICI))
sys.path.insert(0, ICI)

echecs = 0


def verifier(libelle, condition, detail=""):
    global echecs
    print(f"[{'OK ' if condition else 'ÉCHEC'}] {libelle}" + (f" — {detail}" if detail and not condition else ""))
    echecs += 0 if condition else 1


coffre = tempfile.mkdtemp(prefix="obsia-installation-coffre-")
donnees = tempfile.mkdtemp(prefix="obsia-installation-donnees-")
os.makedirs(os.path.join(coffre, "OBSIA", "IA", "agents"))
with open(os.path.join(coffre, "OBSIA", "IA", "agents", "assistant.md"), "w", encoding="utf-8") as f:
    f.write("---\nname: assistant\ndescription: un agent\nread_only: true\n---\n\nBonjour.\n")
carnet = "PROJETS/alpha/carnets/2026-12-08-alpha.md"
os.makedirs(os.path.join(coffre, os.path.dirname(carnet)))
with open(os.path.join(coffre, carnet), "w", encoding="utf-8") as f:
    f.write("---\nprojet: Alpha\nagent: assistant\nstatut: en cours\n---\n\n# Carnet\n")

# Un jeton au format réel (token_urlsafe(32), 43 caractères) : le chemin du
# jeton brut et le jeton tronqué s'éprouvent pour de vrai.
JETON = "Zk3vQ9-pL_7wXyT2aBcD4eFgH5iJ6kLmN8oPqRsTuVw"
avant = dict(os.environ)
os.environ.update({"OBSIA_UI_TOKEN": JETON, "OBSIA_VAULT_PATH": coffre, "OBSIA_UI_HOST": "127.0.0.1",
                   "OBSIA_UI_PORT": "0", "OBSIA_UI_DATA": donnees,
                   "OBSIA_UI_OPENAI_BASE_URL": "http://127.0.0.1:1", "OBSIA_UI_OPENAI_API_KEY": "bonne-cle"})
from obsia_ui import config, server  # noqa: E402

try:
    with contextlib.redirect_stderr(io.StringIO()):
        srv = server.construire_serveur(config.charger())
finally:
    os.environ.clear()
    os.environ.update(avant)


# Un serveur lent, comme sous la CI chargée (4 suites sur 4 cœurs) : la page
# d'appairage attendait une durée fixe, et le bouton « Copier le lien » n'était
# pas encore là (CI de la #383). Le scénario doit attendre ce qu'il mesure.
LENTEUR = 2.5
LENTES = {"/appairage", "/sessions"}


class Lent(srv.RequestHandlerClass):
    def do_GET(self):  # noqa: N802 — nom imposé par http.server
        if self.path.partition("?")[0] in LENTES:
            time.sleep(LENTEUR)
        super().do_GET()


srv.RequestHandlerClass = Lent
threading.Thread(target=srv.serve_forever, daemon=True).start()
base = f"http://127.0.0.1:{srv.server_address[1]}"


def appel(methode, chemin, corps=None):
    import urllib.request
    requete = urllib.request.Request(f"{base}{chemin}?token=j", method=methode,
                                     data=json.dumps(corps).encode() if corps is not None else None,
                                     headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(requete) as r:
        return json.load(r)


try:
    node = shutil.which("node")
    verifier("node est là (requis pour l'épreuve de page)", bool(node))
    if node:
        sortie = subprocess.run([node, os.path.join(ICI, "installation.mjs"), base, JETON],
                                capture_output=True, text=True, timeout=240)
        m = {x["scenario"]: x for x in (json.loads(l) for l in sortie.stdout.splitlines() if l.startswith("{"))}
        verifier("le navigateur a rendu ses mesures", sortie.returncode == 0 and bool(m), sortie.stderr.strip()[-300:])
        g = lambda k: m.get(k, {})
        ne, lc = g("neuf"), g("lien-colle")
        verifier("la page déclare son manifeste et l'icône d'iOS",
                 ne.get("manifeste") == "./manifeste.webmanifest" and ne.get("pomme") == "./apple-touch-icon.png", str(ne))
        verifier("le navigateur lit le manifeste sans erreur",
                 ne.get("erreursManifeste") == [] and str(ne.get("urlManifeste", "")).endswith("/manifeste.webmanifest"), str(ne))
        # Sur 127.0.0.1, contexte sûr : Chromium dit si l'application s'installe
        # (manifeste, icônes 192 et 512, start_url). Sur une adresse http du
        # réseau privé, Android n'en fera qu'un raccourci (DESIGN §1 bis).
        verifier("Chromium juge l'application installable", ne.get("installable") == [], str(ne.get("installable")))
        verifier("sans jeton, la page propose d'appairer l'appareil, sans refus en jargon au-dessus",
                 ne.get("panneau") is True and not ne.get("stocke") and ne.get("refus") is None, str(ne))
        verifier("la page d'appairage cache la saisie et la barre d'état", ne.get("saisieVue") == [], str(ne.get("saisieVue")))
        # Remplace « la saisie et la barre d'état reviennent » : depuis la saisie
        # compacte (2026-12-10), la barre d'état n'existe plus au téléphone — son
        # contenu est dans le menu « + » (test_saisie_compacte).
        verifier("appairé par le lien collé, la saisie revient",
                 lc.get("panneau") is False and lc.get("saisieVue") == ["zone-saisie"], str(lc.get("saisieVue")))
        verifier("la page d'appairage montre l'icône d'OBSIA, chargée sans jeton",
                 ne.get("logo") == {"charge": True, "taille": [64, 64]}, str(ne.get("logo")))
        verifier("au doigt, le champ fait 44 px et 16 px de texte, le bouton 44 px",
                 ne.get("doigt", {}).get("champ", [0, 0])[0] >= 44 and ne.get("doigt", {}).get("champ", [0, 0])[1] >= 16
                 and ne.get("doigt", {}).get("bouton", 0) >= 44, str(ne.get("doigt")))
        for nom, libelle in (("mot", "un mot de huit lettres"), ("tronque", "un jeton tronqué")):
            x = g(nom)
            verifier(f"{libelle} : refusé par le serveur, rien n'est rangé, la raison est dite",
                     x.get("panneau") is True and not x.get("stocke") and "refusé" in (x.get("aide") or "")
                     and x.get("invalide") == "true" and x.get("focus") == "lien-appairage", str(x))
        sj = g("sans-jeton")
        verifier("une phrase sans jeton est refusée sans appel au serveur, avec la raison",
                 not sj.get("stocke") and "ne porte pas de jeton" in (sj.get("aide") or ""), str(sj))
        verifier("d'un lien collé, seul le jeton est gardé ; la page recharge sa racine",
                 lc.get("stocke") == JETON and lc.get("adresse") == "/", str(lc))
        verifier("appairée, la page cache le panneau et ne montre plus de refus",
                 lc.get("panneau") is False and lc.get("refus") is None, str(lc))
        cp = g("copier")
        verifier("Réglages → Appairer copie le lien en entier, d'un toucher de 44 px",
                 cp.get("dit") == "Lien copié." and cp.get("copie", "").endswith("?token=" + JETON)
                 and cp.get("hauteur", 0) >= 44, str(cp))
        jp = g("jeton-perime")
        verifier("un jeton rangé que le serveur refuse est oublié, et l'appairage redemandé avec la raison",
                 jp.get("panneau") is True and not jp.get("stocke") and "plus accepté" in (jp.get("raison") or ""), str(jp))
        verifier("« token=… » collé seul est accepté", g("token-egal").get("stocke") == JETON, str(g("token-egal")))
        verifier("le jeton brut collé est accepté", g("jeton-brut").get("stocke") == JETON
                 and g("jeton-brut").get("panneau") is False, str(g("jeton-brut")))
finally:
    srv.shutdown()
    srv.server_close()
    shutil.rmtree(coffre, ignore_errors=True)
    shutil.rmtree(donnees, ignore_errors=True)

sys.exit(1 if echecs else 0)
