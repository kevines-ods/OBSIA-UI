"""La saisie compacte au téléphone (2026-12-10) : la zone de saisie prenait
près de 30 % de l'écran. La rangée « contexte » laisse place à une fine jauge
colorée au-dessus du champ, le compte et « Réinitialiser » passent dans le menu
« + », et le champ part sur une ligne puis grandit en écrivant. Au bureau, rien
ne change (Chromium)."""
import contextlib
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import urllib.request

ICI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(ICI))
sys.path.insert(0, ICI)

echecs = 0


def verifier(libelle, condition, detail=""):
    global echecs
    print(f"[{'OK ' if condition else 'ÉCHEC'}] {libelle}" + (f" — {detail}" if detail and not condition else ""))
    echecs += 0 if condition else 1


coffre = tempfile.mkdtemp(prefix="obsia-saisie-coffre-")
donnees = tempfile.mkdtemp(prefix="obsia-saisie-donnees-")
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
# Une session ouverte : la jauge a un compte (≈ 121 tokens, le rôle de l'agent).
with urllib.request.urlopen(urllib.request.Request(f"{base}/sessions?token=j", method="POST", data=b"{}",
                                                   headers={"Content-Type": "application/json"})) as r:
    r.read()

try:
    node = shutil.which("node")
    verifier("node est là (requis pour l'épreuve de page)", bool(node))
    if node:
        sortie = subprocess.run([node, os.path.join(ICI, "saisie_compacte.mjs"), f"{base}/?token=j"],
                                capture_output=True, text=True, timeout=240)
        m = {x["scenario"]: x for x in (json.loads(l) for l in sortie.stdout.splitlines() if l.startswith("{"))}
        verifier("le navigateur a rendu ses mesures", sortie.returncode == 0 and bool(m), sortie.stderr.strip()[-300:])
        b, t, q4, q40, v, me = (m.get(k, {}) for k in ("bureau", "telephone", "quatre-lignes", "quarante-lignes", "videe", "menu"))
        # Au bureau, rien ne change.
        verifier("au bureau, la barre d'état reste sous la saisie", b.get("barreEtat") is not None, str(b))
        # 2026-12-13 (le « + » en lignes) : le contexte est une ligne du « + »,
        # au bureau comme au téléphone.
        verifier("au bureau aussi, le menu « + » porte la ligne du contexte", b.get("contexteMenu") is not None, str(b.get("contexteMenu")))
        verifier("au bureau, ni fine jauge", b.get("fine") is None, str(b.get("fine")))
        verifier("au bureau, le champ garde ses trois lignes", (b.get("champ") or {}).get("hauteur", 0) >= 70, str(b.get("champ")))
        # Au téléphone.
        verifier("au téléphone, plus de rangée « contexte » sous la saisie", t.get("barreEtat") is None, str(t.get("barreEtat")))
        verifier("au téléphone, le champ vide tient sur une ligne (44 px)", (t.get("champ") or {}).get("hauteur") == 44, str(t.get("champ")))
        bas = (t.get("onglets") or {}).get("haut", 0)
        haut = (t.get("saisie") or {}).get("haut", bas)
        verifier("au téléphone, la saisie au repos prend au plus 140 px au-dessus des onglets (233 avant)",
                 0 < bas - haut <= 140, f"{bas - haut} px")
        verifier("sans limite connue, la fine jauge se cache (un trait vide se lirait « contexte vide »)",
                 t.get("fine") is None, str(t.get("fine")))
        h4 = (q4.get("champ") or {}).get("hauteur", 0)
        verifier("quatre lignes : le champ grandit", h4 > 90, str(q4.get("champ")))
        verifier("quarante lignes : le champ s'arrête à son plafond (30 % de l'écran)",
                 abs((q40.get("champ") or {}).get("hauteur", 0) - q40.get("plafond", -99)) <= 2, f"{q40.get('champ')} / {q40.get('plafond')}")
        verifier("vidé, le champ revient à une ligne", (v.get("champ") or {}).get("hauteur") == 44, str(v.get("champ")))
        # La ligne dit déjà « Contexte » : sa valeur est le compte de la jauge, sans le mot.
        verifier("le menu « + » porte le compte du contexte, le même que la jauge",
                 me.get("contexteMenu") is not None and me.get("jaugeMenu", "").startswith("≈")
                 and me.get("jaugeMenu") == re.sub(r"^\s*contexte\s*", "", me.get("jauge") or "").strip(),
                 str([me.get("jaugeMenu"), me.get("jauge")]))
        verifier("« Réinitialiser le contexte » du menu pose la même question avant d'agir, et referme le menu",
                 me.get("questions") == ["Êtes-vous sûr de vouloir réinitialiser le contexte ?"] and me.get("menuFerme") is True, str(me))
        couleurs = {}
        for nom in ("normal", "alerte", "atteint"):
            x = m.get(f"seuil-{nom}", {})
            couleurs[nom] = x.get("couleur")
            verifier(f"limite connue ({nom}) : la fine jauge paraît au-dessus du champ, au niveau « {nom} »",
                     x.get("fine") is not None and x.get("niveau") == nom
                     and (x.get("fine") or {}).get("haut", 0) < (x.get("champ") or {}).get("haut", 0), str(x))
        verifier("la jauge pleine ne dépasse pas 100 %", m.get("seuil-atteint", {}).get("remplie") == "100%", str(m.get("seuil-atteint", {}).get("remplie")))
        verifier("trois niveaux, trois couleurs", len(set(couleurs.values())) == 3, str(couleurs))
finally:
    srv.shutdown()
    srv.server_close()
    shutil.rmtree(coffre, ignore_errors=True)
    shutil.rmtree(donnees, ignore_errors=True)

sys.exit(1 if echecs else 0)
