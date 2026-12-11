"""Les couleurs (2026-12-10) : l'interface était bleue, le logo d'OBSIA vert.
À côté du bleu d'origine, deux couleurs — « OBSIA » (le vert du logo) et
« Violet » —, chacune en sombre et en clair. Ce que cette suite prouve :

  1. dans le CSS, chaque palette tient les seuils du thème (texte ≥ 4,5:1 sur
     les trois fonds, accent lisible sur le fond et sous son texte, trait franc
     ≥ 3:1), et ses deux copies claires sont identiques ;
  2. dans la page (Chromium) : choisie dans Apparence, la couleur se pose sur la
     racine, se garde au rechargement, suit le clair (choisi ou de l'appareil),
     et la barre système prend le fond affiché ; « Bleu » revient à l'origine.
"""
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

ICI = os.path.dirname(os.path.abspath(__file__))
RACINE = os.path.dirname(ICI)
sys.path.insert(0, RACINE)
sys.path.insert(0, ICI)

echecs = 0


def verifier(libelle, condition, detail=""):
    global echecs
    print(f"[{'OK ' if condition else 'ÉCHEC'}] {libelle}" + (f" — {detail}" if detail and not condition else ""))
    echecs += 0 if condition else 1


def luminance(h):
    h = h.lstrip("#")
    c = [int(h[i:i + 2], 16) / 255 for i in (0, 2, 4)]
    c = [x / 12.92 if x <= 0.03928 else ((x + 0.055) / 1.055) ** 2.4 for x in c]
    return 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2]


def contraste(a, b):
    x, y = sorted([luminance(a), luminance(b)], reverse=True)
    return (x + 0.05) / (y + 0.05)


def variables(bloc):
    return dict(re.findall(r"--([a-z0-9-]+):\s*(#[0-9A-Fa-f]{6})", bloc))


css = open(os.path.join(RACINE, "obsia_ui", "static", "app.css"), encoding="utf-8").read()
for nom in ("obsia", "violet", "noir", "orange", "rouge"):
    sombre = re.search(r':root\[data-couleur="%s"\] \{([^}]*)\}' % nom, css)
    media = re.search(r':root\[data-couleur="%s"\]:not\(\[data-theme="sombre"\]\) \{([^}]*)\}' % nom, css)
    clair = re.search(r':root\[data-couleur="%s"\]\[data-theme="clair"\] \{([^}]*)\}' % nom, css)
    verifier(f"{nom} : trois blocs (sombre, clair de l'appareil, clair choisi)", bool(sombre and media and clair))
    if not (sombre and media and clair):
        continue
    verifier(f"{nom} : les deux copies claires sont identiques", variables(media.group(1)) == variables(clair.group(1)))
    for teinte, bloc in (("sombre", sombre.group(1)), ("clair", clair.group(1))):
        v = variables(bloc)
        fonds = [v.get("bg"), v.get("surface"), v.get("surface-2")]
        verifier(f"{nom} {teinte} : toutes les variables du thème sont données",
                 all(v.get(k) for k in ("bg", "surface", "surface-2", "border", "text", "text-muted", "accent",
                                        "accent-text-on", "bulle-vous", "bulle-vous-bord", "line-strong")), str(sorted(v)))
        if not all(fonds):
            continue
        for k in ("text", "text-muted"):
            pire = min(contraste(v[k], f) for f in fonds)
            verifier(f"{nom} {teinte} : --{k} ≥ 4,5:1 sur les trois fonds", pire >= 4.5, f"{pire:.2f}")
        pire = min(contraste(v["accent"], f) for f in fonds[:2])
        verifier(f"{nom} {teinte} : l'accent se lit sur le fond (≥ 4,5:1)", pire >= 4.5, f"{pire:.2f}")
        verifier(f"{nom} {teinte} : le texte sur l'accent se lit (≥ 4,5:1)",
                 contraste(v["accent-text-on"], v["accent"]) >= 4.5, f"{contraste(v['accent-text-on'], v['accent']):.2f}")
        verifier(f"{nom} {teinte} : le texte se lit dans votre bulle (≥ 4,5:1)",
                 contraste(v["text"], v["bulle-vous"]) >= 4.5, f"{contraste(v['text'], v['bulle-vous']):.2f}")
        pire = min(contraste(v["line-strong"], f) for f in (v["bg"], v["surface-2"]))
        verifier(f"{nom} {teinte} : le trait franc ≥ 3:1", pire >= 3, f"{pire:.2f}")
# Noir (2026-12-11) : un fond noir pur, qui éteint les pixels d'un écran OLED.
verifier("Noir sombre a un fond noir pur (#000000)",
         "--bg: #000000" in (re.search(r':root\[data-couleur="noir"\] \{([^}]*)\}', css) or [""])[0])
# Rouge (2026-12-11) : l'accent ne se confond pas avec le rouge d'erreur, qui
# reste celui du thème — sinon un bouton ressemblerait à une alerte.
ERREURS = {"sombre": "#F87171", "clair": "#C2261F"}
erreur_sombre = re.search(r"--error:\s*(#[0-9A-Fa-f]{6})", css)
if erreur_sombre:
    ERREURS["sombre"] = erreur_sombre.group(1)
for teinte, motif in (("sombre", r':root\[data-couleur="rouge"\] \{([^}]*)\}'),
                      ("clair", r':root\[data-couleur="rouge"\]\[data-theme="clair"\] \{([^}]*)\}')):
    bloc = re.search(motif, css)
    accent = variables(bloc.group(1)).get("accent") if bloc else None
    verifier(f"rouge {teinte} : l'accent se distingue du rouge d'erreur", bool(accent) and accent.upper() != ERREURS[teinte].upper()
             and abs(luminance(accent) - luminance(ERREURS[teinte])) + sum(abs(int(accent[i:i+2], 16) - int(ERREURS[teinte][i:i+2], 16)) for i in (1, 3, 5)) / 255 > 0.25,
             f"{accent} contre {ERREURS[teinte]}")
verifier("OBSIA sombre prend le vert du logo (#52B788)",
         "#52B788" in (re.search(r':root\[data-couleur="obsia"\] \{([^}]*)\}', css) or [""])[0])

coffre = tempfile.mkdtemp(prefix="obsia-couleurs-coffre-")
donnees = tempfile.mkdtemp(prefix="obsia-couleurs-donnees-")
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
    node = shutil.which("node")
    verifier("node est là (requis pour l'épreuve de page)", bool(node))
    if node:
        sortie = subprocess.run([node, os.path.join(ICI, "couleurs.mjs"), f"{base}/?token=j"],
                                capture_output=True, text=True, timeout=240)
        m = {x["scenario"]: x for x in (json.loads(l) for l in sortie.stdout.splitlines() if l.startswith("{"))}
        verifier("le navigateur a rendu ses mesures", sortie.returncode == 0 and bool(m), sortie.stderr.strip()[-300:])
        d = m.get("depart", {})
        verifier("Apparence propose Bleu, OBSIA, Violet, Noir, Orange, Rouge",
                 d.get("boutons") == ["Bleu", "OBSIA", "Violet", "Noir", "Orange", "Rouge"], str(d.get("boutons")))
        verifier("au départ, le bleu d'origine, coché, sans rien de gardé",
                 d.get("couleur") is None and d.get("accent") == "#6C8EFF" and d.get("presse") == ["bleu"] and d.get("garde") is None, str(d))
        attendu = {"obsia-sombre": ("obsia", "#52B788", "#0A110F"), "violet-sombre": ("violet", "#A78BFA", "#0E0B14"),
                   "violet-recharge": ("violet", "#A78BFA", "#0E0B14"), "violet-clair": ("violet", "#6D3FD1", "#F7F6FA"),
                   "obsia-clair": ("obsia", "#1E7A50", "#F4F8F6"), "obsia-auto-clair": ("obsia", "#1E7A50", "#F4F8F6")}
        for sc, (c, accent, fond) in attendu.items():
            x = m.get(sc, {})
            verifier(f"{sc} : couleur posée, accent {accent}, fond {fond}, cochée et gardée",
                     x.get("couleur") == c and x.get("accent") == accent and x.get("fond") == fond
                     and x.get("presse") == [c] and x.get("garde") == c, str(x))
        for c in ("noir", "orange", "rouge"):
            x = m.get(f"{c}-sombre", {})
            verifier(f"{c} : posée, cochée et gardée", x.get("couleur") == c and x.get("presse") == [c] and x.get("garde") == c, str(x))
            verifier(f"{c} : la barre système prend le fond affiché", bool(x.get("fond")) and x.get("meta") == x.get("fond"), str(x))
        verifier("noir : le fond affiché est noir pur", m.get("noir-sombre", {}).get("fond") == "#000000", str(m.get("noir-sombre")))
        for sc in ("depart", "obsia-sombre", "violet-sombre", "violet-clair", "obsia-clair", "bleu"):
            x = m.get(sc, {})
            verifier(f"{sc} : le nom OBSIA prend la couleur choisie", x.get("titre") == x.get("accent"), str([x.get("titre"), x.get("accent")]))
        for sc in ("obsia-sombre", "violet-clair", "obsia-auto-clair"):
            x = m.get(sc, {})
            verifier(f"{sc} : la barre système prend le fond affiché", x.get("meta") == x.get("fond"), str(x))
        bl = m.get("bleu", {})
        verifier("Bleu : retour à l'origine, rien de gardé",
                 bl.get("couleur") is None and bl.get("accent") == "#6C8EFF" and bl.get("garde") is None and bl.get("meta") == "#0B0E14", str(bl))
finally:
    srv.shutdown()
    srv.server_close()
    shutil.rmtree(coffre, ignore_errors=True)
    shutil.rmtree(donnees, ignore_errors=True)

sys.exit(1 if echecs else 0)
