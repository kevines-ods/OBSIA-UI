"""Le menu Apparence lisible (2026-12-10, tranche 1) : trois parties titrées
avec leur phrase d'aide (Thème, Colonnes de l'écran, Panneaux affichés), un
schéma des colonnes devant chaque disposition, une ligne qui dit au téléphone
pourquoi colonnes et panneaux n'y figurent pas, et la portée d'un changement
écrite en clair (le défaut, ou cette seule conversation). Tranche 2 : un
choix « Où l'afficher » par panneau, colonnes nommées par leur place. Chromium."""
import contextlib
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import urllib.request

ICI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(ICI))

echecs = 0


def verifier(libelle, condition, detail=""):
    global echecs
    print(f"[{'OK ' if condition else 'ÉCHEC'}] {libelle}" + (f" — {detail}" if detail and not condition else ""))
    echecs += 0 if condition else 1


coffre = tempfile.mkdtemp(prefix="obsia-apparence-coffre-")
donnees = tempfile.mkdtemp(prefix="obsia-apparence-donnees-")
os.makedirs(os.path.join(coffre, "OBSIA", "IA", "agents"))
with open(os.path.join(coffre, "OBSIA", "IA", "agents", "assistant.md"), "w", encoding="utf-8") as f:
    f.write("---\nname: assistant\ndescription: un agent\nread_only: true\n---\n\nBonjour.\n")

avant = dict(os.environ)
os.environ.update({"OBSIA_UI_TOKEN": "j", "OBSIA_VAULT_PATH": coffre, "OBSIA_UI_HOST": "127.0.0.1",
                   "OBSIA_UI_PORT": "0", "OBSIA_UI_DATA": donnees,
                   "OBSIA_UI_OPENAI_BASE_URL": "http://127.0.0.1:1", "OBSIA_UI_OPENAI_API_KEY": "bonne-cle"})
from obsia_ui import config, server  # noqa: E402

try:
    with contextlib.redirect_stderr(io.StringIO()):
        srv = server.construire_serveur(config.charger())
finally:
    os.environ.clear()
    os.environ.update(avant)
threading.Thread(target=srv.serve_forever, daemon=True).start()
base = f"http://127.0.0.1:{srv.server_address[1]}"

try:
    requete = urllib.request.Request(f"{base}/sessions?token=j", method="POST", data=b"{}",
                                     headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(requete) as r:
        sid = json.load(r)["id"]
    with urllib.request.urlopen(urllib.request.Request(f"{base}/sessions?token=j", method="POST", data=b"{}",
                                                       headers={"Content-Type": "application/json"})) as r:
        sid2 = json.load(r)["id"]
    node = shutil.which("node")
    verifier("node est là (requis pour l'épreuve de page)", bool(node))
    if node:
        sortie = subprocess.run([node, os.path.join(ICI, "apparence_lisible.mjs"), f"{base}/?token=j", sid, sid2],
                                capture_output=True, text=True, timeout=240)
        m = {x["scenario"]: x for x in (json.loads(l) for l in sortie.stdout.splitlines() if l.startswith("{"))}
        verifier("le navigateur a rendu ses mesures", sortie.returncode == 0 and bool(m), sortie.stderr.strip()[-300:])
        b, t = m.get("bureau", {}), m.get("telephone", {})
        # Remplace « trois parties » : la partie « Couleur » (2026-12-10) suit le
        # thème ; elle a, elle aussi, sa phrase d'aide.
        verifier("bureau : quatre parties titrées, dans l'ordre",
                 b.get("titres") == ["Thème", "Couleur", "Colonnes de l'écran", "Panneaux affichés"], str(b.get("titres")))
        verifier("bureau : chaque partie porte sa phrase d'aide, reliée par aria-describedby",
                 b.get("aides") == 4, str(b.get("aides")))
        verifier("bureau : la ligne du téléphone ne se montre pas", b.get("ligneTelephone") is False, str(b))
        verifier("bureau : chaque disposition montre un schéma d'autant de colonnes qu'elle en a",
                 b.get("schemas") == {"deux-fil-large": 2, "trois-fil-centre": 3, "trois-egales": 3,
                                      "quatre-egales": 4, "une-colonne-fil-seul": 1}, str(b.get("schemas")))
        verifier("bureau : le schéma est caché aux lecteurs d'écran, le nom reste lu",
                 b.get("schemasCaches") is True and b.get("nomDeux") == "Deux colonnes, fil large", str(b))
        verifier("bureau : un nom de disposition tient sur une ligne", b.get("unLigne") is True, str(b.get("hauteurs")))
        verifier("bureau : « Auto » et sa coche tiennent sur une ligne", b.get("autoUneLigne") is True, str(b))
        verifier("bureau, sans conversation : la portée dit « par défaut », pas de bouton de retour",
                 "par défaut" in b.get("portee", "") and b.get("boutonDefaut") is False, str(b))
        s_, p_ = m.get("session", {}), m.get("propre", {})
        verifier("conversation ouverte : la portée dit qu'un changement ne vaudra que pour elle",
                 s_.get("portee") == "Un changement ici ne vaudra que pour cette conversation." and s_.get("boutonDefaut") is False, str(s_))
        verifier("après un changement : « Cette conversation a sa propre disposition » et le bouton de retour",
                 p_.get("portee") == "Cette conversation a sa propre disposition." and p_.get("boutonDefaut") is True, str(p_))
        oa = m.get("ou-afficher", {})
        verifier("« Où l'afficher » : les colonnes se nomment par leur place, pour chaque disposition",
                 oa.get("noms") == {"une-colonne-fil-seul": ["À l'écran"],
                                    "quatre-egales": ["Tout à gauche", "Au centre, à gauche", "Au centre, à droite", "Tout à droite"],
                                    "trois-fil-centre": ["À gauche", "Au centre", "À droite"]}, str(oa.get("noms")))
        verifier("« Où l'afficher » : chaque liste porte le nom du panneau en étiquette",
                 oa.get("etiquette") == "Conversations", str(oa))
        verifier("« Où l'afficher » : une flèche passe au panneau suivant sans changer la valeur",
                 oa.get("valeurInchangee") is True and oa.get("suivant") == "fil", str(oa))
        verifier("la portée se lit avant les colonnes et les panneaux, sans défiler",
                 b.get("porteeAvantColonnes") is True, str(b))
        co = m.get("course", {})
        verifier("course : un enregistrement lent pour une conversation ne marque pas celle ouverte entre-temps",
                 co.get("portee") == "Un changement ici ne vaudra que pour cette conversation." and co.get("boutonDefaut") is False, str(co))
        verifier("« Où l'afficher » : Alt+↓ reste à la liste native, le focus ne bouge pas",
                 oa.get("altFocus") == "placement-mcp", str(oa))
        verifier("« Où l'afficher » : l'ordre de la liste suit l'écran (un panneau placé en tête vient d'abord)",
                 bool(oa.get("ecran")) and oa.get("ordre", [])[:2] == oa.get("ecran", [])[:2] and oa.get("ordre", [None])[0] == "mcp",
                 f"{oa.get('ordre')} écran={oa.get('ecran')}")
        po = m.get("portable", {})
        verifier("portable 1280×720 : le menu tient dans la fenêtre, et défile",
                 0 < po.get("menuBas", 0) <= po.get("hauteurFenetre", 0) and po.get("defile") is True
                 and "Panneaux affichés" in po.get("titres", []), str(po))
        verifier("téléphone : le menu prend toute la largeur", t.get("menuLargeur") == t.get("largeurFenetre"), str(t))
        verifier("téléphone : la ligne dit pourquoi colonnes et panneaux n'y sont pas",
                 t.get("ligneTelephone") is True and "onglets" in t.get("texteTelephone", ""), str(t))
        # Remplace « seul le thème se montre » : la couleur vaut aussi au téléphone
        # (2026-12-10) ; colonnes et panneaux restent cachés.
        verifier("téléphone : seuls le thème et la couleur se montrent", t.get("titres") == ["Thème", "Couleur"], str(t.get("titres")))
        # Remplace « entre les trois boutons visibles » (sombre, clair, auto) :
        # depuis 2026-12-10, Apparence est un écran plein au téléphone, et son ‹
        # de retour est un quatrième bouton visible ; les parties cachées du
        # bureau restent hors du cycle.
        # Puis, la partie « Couleur » ajoutée le même jour, et ses trois
        # couleurs de plus du 2026-12-11 (Noir, Orange, Rouge) : dix boutons visibles.
        verifier("téléphone : les flèches ne circulent qu'entre les dix boutons visibles (‹, trois thèmes, six couleurs)",
                 t.get("cycle") == ["sombre", "clair", "bleu", "obsia", "violet", "noir", "orange", "rouge", "retour-apparence", "auto"], str(t.get("cycle")))
finally:
    srv.shutdown()
    srv.server_close()
    shutil.rmtree(coffre, ignore_errors=True)
    shutil.rmtree(donnees, ignore_errors=True)

sys.exit(1 if echecs else 0)
