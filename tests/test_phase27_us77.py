"""Phase 27, US-77 : une conversation ouverte depuis un chantier porte le nom
de son projet, et le garde au relu du disque ; sans projet, rien ne change."""
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from obsia_ui.session import MagasinDeSessions  # noqa: E402

echecs = 0


def verifier(libelle, condition, detail=""):
    global echecs
    print(f"[{'OK ' if condition else 'ÉCHEC'}] {libelle}" + (f" — {detail}" if detail and not condition else ""))
    echecs += 0 if condition else 1


with tempfile.TemporaryDirectory() as dossier:
    magasin = MagasinDeSessions(dossier)
    a = magasin.creer("batisseur", "acp", "claude", chantier="0-PROJETS/X/carnets/c.md", projet="OBSIA-UI")
    verifier("le nom par défaut est le nom du projet", a.nom == "OBSIA-UI", a.nom)
    verifier("le projet est rangé dans la session", a.vers_dict().get("projet") == "OBSIA-UI")
    b = magasin.creer("batisseur", "acp", "claude", chantier="0-PROJETS/X/carnets/c.md", projet="OBSIA-UI")
    verifier("un second fil du même projet est numéroté", b.nom == "OBSIA-UI (2)", b.nom)
    c = magasin.creer("assistant", "openai_compat", "")
    verifier("sans projet, le nom reste « agent — date »", c.nom.startswith("assistant — "), c.nom)
    relu = {s.id: s for s in MagasinDeSessions(dossier).lister()}
    verifier("le projet survit au relu du disque", relu[a.id].projet == "OBSIA-UI" and relu[a.id].nom == "OBSIA-UI")

sys.exit(1 if echecs else 0)
