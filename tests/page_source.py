"""Le texte de la page servie, en un seul morceau : app.html, son style
(app.css) et ses scripts, dans l'ordre où la page les charge.

Les suites qui cherchent une ligne de la page — une route appelée, un module
déclaré — la cherchent là où elle vit, sans savoir dans quel fichier.

**La liste des scripts se lit dans `app.html`**, jamais ici : depuis le
découpage de `app.js` (T0) et la carte du courrier (T2), la page en charge
treize. Une liste recopiée se
périmerait au premier fichier ajouté, et une assertion d'absence passerait
alors sur un fichier qu'on a oublié de lire — un vert qui ne prouve rien.

Attention au sens : c'est juste pour une **absence** (« aucun sélecteur de
dossier, nulle part ») ou un appel (« la page appelle GET /mcp ») ; c'est
faux pour « le document déclare tel élément » — un élément créé par le
script le satisferait. Celles-là lisent app.html seul."""
import os
import re

STATIQUE = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "obsia_ui", "static")

MOTIF_SCRIPT = re.compile(r'<script[^>]*\bsrc="\./?([^"]+\.js)"')


def scripts_de_la_page() -> list:
    """Les noms des scripts que `app.html` charge, dans l'ordre des balises."""
    with open(os.path.join(STATIQUE, "app.html"), encoding="utf-8") as f:
        return MOTIF_SCRIPT.findall(f.read())


def lire_page() -> str:
    morceaux = []
    for nom in ("app.html", "app.css", *scripts_de_la_page()):
        with open(os.path.join(STATIQUE, nom), encoding="utf-8") as f:
            morceaux.append(f.read())
    return "\n".join(morceaux)
