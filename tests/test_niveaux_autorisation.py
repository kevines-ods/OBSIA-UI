"""Niveaux d'autorisation — tranche A, le moteur (2026-10-31).

Les questions étaient trop fréquentes. Une session porte désormais un niveau,
qui décide, pour chaque catégorie de demande, d'accorder d'office, de
demander ou de refuser. Ce que cette suite prouve :

  1. `permissions.classer` range une demande dans sa catégorie (lecture du
     coffre, lecture hors coffre, écriture en zone, écriture hors zone,
     secret, commande) ;
  2. `niveaux.decider` applique le tableau des quatre niveaux, et ne donne
     jamais à un agent en lecture seule plus que la lecture du coffre ;
  3. une session neuve, ou relue d'avant la tranche, est au niveau Prudent ;
     son niveau survit à l'écriture et à la relecture ;
  4. une demande accordée d'office est rendue `True` sans attendre personne,
     et reste écrite au fil (`acceptee_auto`).
"""
import os
import sys
import tempfile

RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, RACINE)

from obsia_ui import niveaux  # noqa: E402
from obsia_ui.permissions import classer  # noqa: E402
from obsia_ui.session import Session, Tour  # noqa: E402

echecs = 0


def verifier(libelle: str, condition: bool, detail="") -> None:
    global echecs
    if condition:
        print(f"OK    {libelle}")
    else:
        echecs += 1
        print(f"ÉCHEC {libelle} — {detail}")


base = tempfile.mkdtemp(prefix="obsia-niveaux-")
coffre = os.path.join(base, "coffre")
for d in ("PROJETS/demo", "DOCUMENTS", "OBSIA/IA/agents"):
    os.makedirs(os.path.join(coffre, d), exist_ok=True)


def c(*m):
    return os.path.join(coffre, *m)


def k(chemins, genre="edit", lecture_seule=False, ecrit=False):
    return classer(coffre, "batisseur", lecture_seule, "", chemins, genre, ecrit=ecrit, noms_agents=())


# --- 1. catégories -----------------------------------------------------------
cas = [
    ([c("PROJETS", "demo", "x.md")], "read", "lecture_coffre"),
    (["/etc/fstab"], "read", "lecture_hors_coffre"),
    ([c("PROJETS", "demo", "x.md")], "edit", "ecriture_zone"),
    ([c("DOCUMENTS", "d.md")], "edit", "ecriture_hors_zone"),
    (["/etc/fstab"], "edit", "ecriture_hors_zone"),
    ([os.path.expanduser("~/.ssh/id_ed25519")], "read", "secret"),
    ([c("PROJETS", "demo", ".env")], "edit", "secret"),
    ([], "execute", "commande"),
    ([c("PROJETS", "a.md"), c("DOCUMENTS", "b.md")], "edit", "ecriture_hors_zone"),
]
for chemins, genre, attendu in cas:
    obtenu = k(chemins, genre)[0]
    verifier(f"{genre} {[os.path.basename(x) for x in chemins]} → {attendu}", obtenu == attendu, obtenu)
# Relecture #115 : un fichier caché ordinaire écrit dans une zone n'est pas un secret.
for nom in (".gitignore", ".env.example", ".editorconfig", os.path.join(".github", "workflows", "ci.yml")):
    obtenu = k([c("PROJETS", "demo", nom)], "edit")[0]
    verifier(f"écrire {nom} dans une zone → ecriture_zone", obtenu == "ecriture_zone", obtenu)
for nom in (".env", os.path.join(".git", "config"), os.path.join(".ssh", "authorized_keys"), "cle.pem"):
    obtenu = k([c("PROJETS", "demo", nom)], "edit")[0]
    verifier(f"écrire {nom} dans une zone → secret", obtenu == "secret", obtenu)
from obsia_ui.permissions import porte_une_ecriture  # noqa: E402
verifier("un fetch avec method et headers reste une lecture",
         not porte_une_ecriture({"toolCall": {"kind": "fetch", "rawInput": {"url": "https://x", "method": "GET", "headers": {}}}}))
verifier("une lecture avec start_line/end_line reste une lecture",
         not porte_une_ecriture({"toolCall": {"kind": "read", "rawInput": {"file_path": "/etc/fstab", "start_line": 1, "end_line": 9}}}))
verifier("une écriture hors zone garde sa raison même quand elle se demande",
         k([c("DOCUMENTS", "d.md")], "edit")[1] != "")
verifier("chemin relatif : refus sans catégorie", k(["x.md"], "read")[0] == "refus" and k(["x.md"], "read")[1])
verifier("écriture sans fichier : refus", k([], "edit")[0] == "refus")
verifier("agent en lecture seule qui écrit : refus", k([c("PROJETS", "x")], "edit", lecture_seule=True)[0] == "refus")

# --- 2. le tableau -----------------------------------------------------------
A, D, R = "accorder", "demander", "refuser"
TABLEAU = {
    #                lect_coffre lect_hors ecr_zone ecr_hors secret commande autre
    "prudent":   (D, D, D, R, R, D, D),
    "confiance": (A, D, D, R, R, D, D),
    "autonome":  (A, A, A, D, R, A, D),
    "dangereux": (A, A, A, A, R, A, A),
}
CATS = ("lecture_coffre", "lecture_hors_coffre", "ecriture_zone", "ecriture_hors_zone", "secret", "commande", "autre")
for niveau, attendus in TABLEAU.items():
    for cat, attendu in zip(CATS, attendus):
        obtenu = niveaux.decider(niveau, cat, lecture_seule=False, modele_local=False)
        verifier(f"{niveau} / {cat} → {attendu}", obtenu == attendu, obtenu)
verifier("dangereux / secret avec un modèle local → demander",
         niveaux.decider("dangereux", "secret", lecture_seule=False, modele_local=True) == D)
verifier("refus quel que soit le niveau", all(niveaux.decider(n, "refus", lecture_seule=False, modele_local=True) == R
                                              for n in TABLEAU))
for niveau, attendu in (("prudent", D), ("confiance", D), ("autonome", D), ("dangereux", A)):
    obtenu = niveaux.decider(niveau, "commande", lecture_seule=False, modele_local=False, important=True)
    verifier(f"{niveau} / commande importante → {attendu}", obtenu == attendu, obtenu)
for niveau in TABLEAU:
    verifier(f"lecture seule en {niveau} : une commande se demande",
             niveaux.decider(niveau, "commande", lecture_seule=True, modele_local=False) == D)
verifier("lecture seule : la lecture du coffre suit le niveau",
         niveaux.decider("confiance", "lecture_coffre", lecture_seule=True, modele_local=False) == A)
verifier("niveau inconnu traité comme prudent",
         niveaux.decider("n-importe", "lecture_coffre", lecture_seule=False, modele_local=False) == D)
verifier("les quatre niveaux, dans l'ordre", niveaux.NIVEAUX == ("prudent", "confiance", "autonome", "dangereux"))

# --- 3. la session porte son niveau ------------------------------------------
s = Session(id="s1", agent="batisseur", fournisseur="f", modele="m")
verifier("session neuve : prudent", s.niveau == "prudent")
s.niveau = "autonome"
verifier("le niveau survit à l'écriture et à la relecture", Session.depuis_dict(s.vers_dict()).niveau == "autonome")
ancien = s.vers_dict()
del ancien["niveau"]
verifier("une session d'avant la tranche se relit prudente", Session.depuis_dict(ancien).niveau == "prudent")

# --- 4. l'accord d'office ----------------------------------------------------
from obsia_ui.session import MagasinDeSessions as Magasin  # noqa: E402

magasin = Magasin(os.path.join(base, "donnees"))
session = magasin.creer("batisseur", "f", "m") if hasattr(magasin, "creer") else None
if session is None:
    verifier("le magasin crée une session", False, "Magasin.creer introuvable")
else:
    tour = Tour(instruction="x", agent="batisseur")
    session.tours.append(tour)
    rendu = magasin.demander_permission(session, tour, {"titre": "t", "chemins": []}, "acceptee_auto", delai=0.1)
    verifier("accordée d'office : True, sans attendre", rendu is True, rendu)
    verifier("… et écrite au fil", tour.permission and tour.permission.get("statut") == "acceptee_auto", tour.permission)

print()
print("Toutes les vérifications passent." if not echecs else f"{echecs} échec(s).")
sys.exit(1 if echecs else 0)
