#!/usr/bin/env python3
"""Les carnets depuis les chantiers — tranche T1, côté serveur (US-86, US-90).

Critères écrits **avant** le code (`construction-dune-tranche`).

Caractérisation — ce qui tient déjà et ne doit pas bouger :
  C1  `lister_chantiers` rend **une** entrée par dossier, le carnet le plus
      récent ; un carnet `clos` ou sans `agent:` n'y figure pas ;
  C2  `resoudre` refuse un chemin inventé et un carnet clos.

Nouveau :
  N1  `lister_carnets(coffre, dossier)` rend **tous** les carnets en cours de
      ce dossier, le plus récent d'abord, avec leur `titre` ;
  N2  `resoudre` accepte **tout** carnet en cours, plus seulement le plus
      récent de son dossier — sans quoi un carnet masqué ne lance rien ;
  N3  le JSON d'un chantier porte ses `carnets` (US-86) ;
  N4  un carnet en cours d'un autre projet n'apparaît pas dans la liste.

Bibliothèque standard seule, comme le reste du dépôt.
"""
from __future__ import annotations

import os
import shutil
import sys
import tempfile
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from obsia_ui import chantiers  # noqa: E402

ECHECS: list[str] = []


def verifier(nom: str, condition: bool, detail: str = "") -> None:
    marque = "OK " if condition else "ÉCHEC"
    print(f"[{marque}] {nom}" + (f" — {detail}" if detail else ""))
    if not condition:
        ECHECS.append(nom)


def carnet(coffre: str, relatif: str, statut: str, agent: str | None, titre: str, age: int) -> str:
    chemin = os.path.join(coffre, relatif)
    os.makedirs(os.path.dirname(chemin), exist_ok=True)
    lignes = ["---", f"titre: {titre}", "projet: alpha", f"statut: {statut}"]
    if agent:
        lignes.append(f"agent: {agent}")
    lignes += ["---", "", f"# {titre}", ""]
    with open(chemin, "w", encoding="utf-8") as f:
        f.write("\n".join(lignes))
    instant = time.time() - age
    os.utime(chemin, (instant, instant))
    return relatif


def main() -> int:
    coffre = tempfile.mkdtemp(prefix="obsia-carnets-")
    try:
        ancien = carnet(coffre, "0-PROJETS/alpha/carnets/2026-01-01-alpha-ancien.md", "en cours", "batisseur", "Ancien", 300)
        recent = carnet(coffre, "0-PROJETS/alpha/carnets/2026-01-02-alpha-recent.md", "en cours", "assistant", "Récent", 100)
        clos = carnet(coffre, "0-PROJETS/alpha/carnets/2026-01-03-alpha-clos.md", "clos", "batisseur", "Clos", 50)
        carnet(coffre, "0-PROJETS/alpha/carnets/2026-01-04-alpha-sans-agent.md", "en cours", None, "Sans agent", 40)
        autre = carnet(coffre, "0-PROJETS/beta/carnets/2026-01-05-beta.md", "en cours", "batisseur", "Bêta", 200)

        trouves = chantiers.lister_chantiers(coffre)
        verifier("C1 une entrée par dossier, le plus récent", [c.carnet for c in trouves] == [recent, autre],
                 f"{[c.carnet for c in trouves]}")
        verifier("C2 resoudre refuse l'inventé et le clos",
                 chantiers.resoudre(coffre, "0-PROJETS/alpha/carnets/invente.md") is None
                 and chantiers.resoudre(coffre, clos) is None)

        lister = getattr(chantiers, "lister_carnets", None)
        dossier = os.path.join(coffre, "0-PROJETS/alpha")
        liste = lister(coffre, dossier) if lister else []
        verifier("N1 tous les carnets en cours du dossier, récent d'abord",
                 [c.carnet for c in liste] == [recent, ancien], f"{[c.carnet for c in liste]}")
        verifier("N1 le titre est lu", [getattr(c, "titre", None) for c in liste] == ["Récent", "Ancien"])
        verifier("N2 resoudre accepte un carnet masqué par le repli",
                 chantiers.resoudre(coffre, ancien) is not None)
        verifier("N4 un autre projet n'apparaît pas", autre not in [c.carnet for c in liste])

        from obsia_ui.gestionnaire.chantiers import ChantiersMixin

        class Faux(ChantiersMixin):
            class deps:  # noqa: N801
                class config:  # noqa: N801
                    chemin_coffre = coffre

        json_alpha = Faux()._chantier_json(trouves[0])
        verifier("N3 le JSON d'un chantier porte ses carnets",
                 [c.get("carnet") for c in json_alpha.get("carnets", [])] == [recent, ancien],
                 f"{json_alpha.get('carnets')}")
    finally:
        shutil.rmtree(coffre, ignore_errors=True)

    print(f"\n{len(ECHECS)} échec(s)")
    return 0


if __name__ == "__main__":
    main()
    sys.exit(1 if ECHECS else 0)
