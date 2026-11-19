"""Un carnet sans `titre:` s'affiche sous un titre lisible (2026-11-19).

23 carnets sur 57 du coffre n'ont pas de `titre:` : l'écran montrait le nom de
fichier brut (« 2026-11-03-modeles-locaux-batterie-…md »). Le titre de secours
garde le sujet du nom — date et projet retirés, tirets en espaces — sans rien
écrire dans le carnet. Un `titre:` présent reste celui qui s'affiche.

Usage : python3 tests/test_titre_de_secours.py
"""
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from obsia_ui import chantiers  # noqa: E402

ECHECS = []


def verifier(nom, condition, detail=""):
    print(f"[{'OK ' if condition else 'ÉCHEC'}] {nom}" + (f" — {detail}" if detail and not condition else ""))
    if not condition:
        ECHECS.append(nom)


t = chantiers.titre_de_secours
verifier("date et projet retirés, tirets en espaces",
         t("c/2026-11-03-modeles-locaux-batterie-33-epreuves.md", "modeles-locaux") == "Batterie 33 epreuves",
         t("c/2026-11-03-modeles-locaux-batterie-33-epreuves.md", "modeles-locaux"))
verifier("un projet avec espaces", t("c/2026-10-25-Voix et dictée-phase-implementation.md", "Voix et dictée") == "Phase implementation")
verifier("un nom hors convention reste lisible", t("c/notes-de-travail.md", "p") == "Notes de travail")

coffre = tempfile.mkdtemp(prefix="obsia-titre-")
dossier = os.path.join(coffre, "0-PROJETS", "alpha", "carnets")
os.makedirs(dossier)
sans = os.path.join(dossier, "2026-11-19-alpha-reprise-du-banc.md")
avec = os.path.join(dossier, "2026-11-19-alpha-autre.md")
with open(sans, "w", encoding="utf-8") as f:
    f.write("---\nprojet: alpha\nagent: assistant\nstatut: en cours\n---\n\n# x\n")
with open(avec, "w", encoding="utf-8") as f:
    f.write("---\ntitre: Le vrai titre\nprojet: alpha\nagent: assistant\nstatut: en cours\n---\n\n# x\n")
c = chantiers.lire_chantier(coffre, sans)
verifier("un carnet sans titre: reçoit le titre de secours", c is not None and c.titre == "Reprise du banc", str(c and c.titre))
c = chantiers.lire_chantier(coffre, avec)
verifier("un titre: présent reste celui qui s'affiche", c is not None and c.titre == "Le vrai titre", str(c and c.titre))
with open(sans, encoding="utf-8") as f:
    verifier("le carnet n'est pas réécrit", "titre:" not in f.read())

print(f"\n{len(ECHECS)} échec(s)")
sys.exit(1 if ECHECS else 0)
