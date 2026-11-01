"""Le texte de la page servie, en un seul morceau : app.html, son style
(app.css) et son script (app.js), séparés depuis l'analyse extérieure (P2).

Les suites qui cherchent une ligne de la page — une route appelée, un module
déclaré — la cherchent là où elle vit, sans savoir dans quel fichier."""
import os

STATIQUE = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "obsia_ui", "static")


def lire_page() -> str:
    morceaux = []
    for nom in ("app.html", "app.css", "app.js"):
        with open(os.path.join(STATIQUE, nom), encoding="utf-8") as f:
            morceaux.append(f.read())
    return "\n".join(morceaux)
