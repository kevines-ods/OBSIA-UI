"""MCP pour modèles directs — tranche 2 : la classe d'un outil et sa décision.

Ce que ce fichier prouve, et rien de plus :

- la classe d'un outil se lit dans **sa fiche** (OBSIA #276) : `outils_lecture`,
  `outils_ecriture_locale`, `outils_effet_externe` ; absent, ou dans deux
  listes, il est **non déclaré** ;
- `niveaux.decider` applique le tableau validé par l'utilisateur (2026-11-16) :
  l'effet externe et le non déclaré se **demandent à tous les niveaux,
  Dangereux compris** ; un agent en lecture seule n'obtient d'office que la
  lecture.

Bibliothèque standard seule, comme le reste du dépôt.
"""
import os
import sys
import tempfile

RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, RACINE)

from obsia_ui import mcp, niveaux  # noqa: E402

echecs = 0


def verifier(libelle: str, condition: bool, detail="") -> None:
    global echecs
    if condition:
        print(f"OK    {libelle}")
    else:
        echecs += 1
        print(f"ÉCHEC {libelle} — {detail}")


A, D = niveaux.ACCORDER, niveaux.DEMANDER
ATTENDU = {
    "mcp_lecture":         {"prudent": D, "confiance": A, "autonome": A, "dangereux": A},
    "mcp_ecriture_locale": {"prudent": D, "confiance": D, "autonome": A, "dangereux": A},
    "mcp_effet_externe":   {"prudent": D, "confiance": D, "autonome": D, "dangereux": D},
    "mcp_non_declare":     {"prudent": D, "confiance": D, "autonome": D, "dangereux": D},
}
for categorie, par_niveau in ATTENDU.items():
    for niveau, attendu in par_niveau.items():
        for local in (True, False):
            obtenu = niveaux.decider(niveau, categorie, lecture_seule=False,
                                     modele_local=local, harnais=True)
            verifier(f"{categorie} en {niveau} (local={local}) → {attendu}",
                     obtenu == attendu, f"obtenu {obtenu}")

verifier("lecture seule : la lecture MCP reste accordée en confiance",
         niveaux.decider("confiance", "mcp_lecture", lecture_seule=True, modele_local=False) == A)
verifier("lecture seule : l'écriture locale MCP se demande même en autonome",
         niveaux.decider("autonome", "mcp_ecriture_locale", lecture_seule=True, modele_local=False) == D)

# --- la classe se lit dans la fiche -----------------------------------------
coffre = tempfile.mkdtemp(prefix="obsia-mcp-classes-")
dossier = os.path.join(coffre, "OBSIA", "IA", "MCP")
os.makedirs(dossier)
with open(os.path.join(dossier, "bruno.md"), "w", encoding="utf-8") as f:
    f.write("---\nkind: mcp\nname: bruno\ntransport: stdio\npermission: normal\n"
            "outils_lecture:\n  - lire\n  - double\noutils_ecriture_locale:\n  - ecrire\n"
            "outils_effet_externe:\n  - envoyer\n  - double\n---\n\nCorps.\n")
with open(os.path.join(dossier, "nu.md"), "w", encoding="utf-8") as f:
    f.write("---\nkind: mcp\nname: nu\ntransport: stdio\npermission: normal\n---\n\nCorps.\n")
serveurs = {s.nom: s for s in mcp.lister(coffre, dossier_donnees=coffre)}
bruno, nu = serveurs["bruno"], serveurs["nu"]
for outil, attendu in (("lire", "mcp_lecture"), ("ecrire", "mcp_ecriture_locale"),
                       ("envoyer", "mcp_effet_externe"), ("inconnu", "mcp_non_declare"),
                       ("double", "mcp_non_declare")):
    obtenu = mcp.classe_outil(bruno, outil)
    verifier(f"outil « {outil} » → {attendu}", obtenu == attendu, f"obtenu {obtenu}")
verifier("une fiche sans listes : tout outil est non déclaré",
         mcp.classe_outil(nu, "lire") == "mcp_non_declare")

print(f"\n{'Tranche 2 MCP : tout passe' if not echecs else f'{echecs} échec(s).'}")
sys.exit(1 if echecs else 0)
