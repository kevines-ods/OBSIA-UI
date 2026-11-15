"""Harnais d'outils — tranche H1 : la case « outils du harnais » (2026-11-15).

  1. une version directe se crée sans outils par défaut, et les reçoit si la
     case est cochée ; l'édition sans le champ garde la case ;
  2. une version ACP ne la prend jamais : son harnais a ses propres outils ;
  3. une version qui passe d'un fournisseur direct à un pont ACP la perd.
"""
import os
import sys
import tempfile

RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, RACINE)

from obsia_ui import versions  # noqa: E402

echecs = 0


def verifier(libelle: str, condition: bool, detail="") -> None:
    global echecs
    if condition:
        print(f"OK    {libelle}")
    else:
        echecs += 1
        print(f"ÉCHEC {libelle} — {detail}")


r = versions.Registre(tempfile.mkdtemp(prefix="obsia-version-harnais-"))
v = r.creer("lfm", "assistant", "enregistre:abc", "lfm2.5")
verifier("décochée par défaut", v.get("outils_harnais") is False, v)
v = r.creer("lfm-outils", "assistant", "enregistre:abc", "lfm2.5", outils_harnais=True)
verifier("cochée à la création", v.get("outils_harnais") is True, v)
e = r.editer(v["id"], "lfm-outils", "assistant", "enregistre:abc", "lfm2.5")
verifier("l'édition sans le champ garde la case", e.get("outils_harnais") is True, e)
e = r.editer(v["id"], "lfm-outils", "assistant", "enregistre:abc", "lfm2.5", outils_harnais=False)
verifier("… et la décoche si on l'envoie", e.get("outils_harnais") is False, e)
a = r.creer("opus", "assistant", "acp:claude", "opus", outils_harnais=True)
verifier("une version ACP ne la prend pas", a.get("outils_harnais") is False, a)
e = r.editer(v["id"], "lfm-outils", "assistant", "enregistre:abc", "lfm2.5", outils_harnais=True)
e = r.editer(v["id"], "lfm-outils", "assistant", "acp:opencode", "local/lfm")
verifier("passée en ACP, elle la perd", e.get("outils_harnais") is False, e)
s = r.creer("chaine", "assistant", "enregistre:abc", "m", outils_harnais="oui")
verifier("seul un vrai booléen coche", s.get("outils_harnais") is False, s)

print()
print("Toutes les vérifications passent." if not echecs else f"{echecs} échec(s).")
sys.exit(1 if echecs else 0)
