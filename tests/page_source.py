"""Le texte de la page servie, en un seul morceau : app.html, son style
(app.css) et son script (app.js), séparés depuis l'analyse extérieure (P2).

Les suites qui cherchent une ligne de la page — une route appelée, un module
déclaré — la cherchent là où elle vit, sans savoir dans quel fichier.

Attention au sens : c'est juste pour une **absence** (« aucun sélecteur de
dossier, nulle part ») ou un appel (« la page appelle GET /mcp ») ; c'est
faux pour « le document déclare tel élément » — un élément créé par le
script le satisferait. Celles-là lisent app.html seul."""
import os

STATIQUE = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "obsia_ui", "static")


def lire_page() -> str:
    morceaux = []
    for nom in ("app.html", "app.css", "app.js"):
        with open(os.path.join(STATIQUE, nom), encoding="utf-8") as f:
            morceaux.append(f.read())
    return "\n".join(morceaux)
