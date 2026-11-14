#!/usr/bin/env python3
"""Le résumé du projet désigne l'agent de sa conversation.

Critères d'acceptation, écrits **avant** le code (`tests-dabord`).

Constat d'origine : un projet dont le carnet en cours le plus récent est celui
d'un autre agent (une veille de l'administrateur) s'ouvrait avec cet agent,
alors que son résumé dit `agent: batisseur`.

  R-1  si `<dossier> — résumé.md` porte `agent:`, le projet est représenté par
       le carnet en cours le plus récent **de cet agent** ;
  R-2  sans carnet en cours de cet agent, le projet garde le repli : son
       carnet en cours le plus récent ;
  R-3  sans résumé, ou un résumé sans `agent:`, rien ne change ;
  R-4  un carnet ouvert par son identifiant garde son propre agent (US-88) ;
  R-5  un sous-projet lit **son** résumé, jamais celui du projet parent.

Bibliothèque standard seule, comme le reste du dépôt.
"""
from __future__ import annotations

import os
import shutil
import sys
import tempfile
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

ECHECS: list[str] = []


def verifier(nom: str, condition: bool, detail: str = "") -> None:
    marque = "OK " if condition else "ÉCHEC"
    print(f"[{marque}] {nom}" + (f" — {detail}" if detail else ""))
    if not condition:
        ECHECS.append(nom)


def ecrire(chemin: str, texte: str, modifie_le: float | None = None) -> None:
    os.makedirs(os.path.dirname(chemin), exist_ok=True)
    with open(chemin, "w", encoding="utf-8") as f:
        f.write(texte)
    if modifie_le is not None:
        os.utime(chemin, (modifie_le, modifie_le))


def carnet(coffre: str, dossier: str, nom: str, agent: str, modifie_le: float) -> None:
    ecrire(
        os.path.join(coffre, "0-PROJETS", dossier, "carnets", nom),
        f"---\nagent: {agent}\nprojet: {os.path.basename(dossier)}\nstatut: en cours\n---\n\n# {nom}\n",
        modifie_le,
    )


def resume(coffre: str, dossier: str, entete: str) -> None:
    nom = os.path.basename(dossier)
    ecrire(
        os.path.join(coffre, "0-PROJETS", dossier, f"{nom} — résumé.md"),
        f"---\n{entete}statut: en cours\n---\n\n# {nom}\n",
    )


def main() -> int:
    from obsia_ui import chantiers

    coffre = tempfile.mkdtemp(prefix="obsia-ui-agent-du-resume-")
    t = time.time()
    try:
        # R-1 : le résumé dit batisseur, le carnet le plus récent est d'un autre agent
        carnet(coffre, "optim", "2026-11-07-optim-plan.md", "batisseur", t - 500)
        carnet(coffre, "optim", "2026-11-10-optim-veille.md", "administrateur", t - 100)
        resume(coffre, "optim", "agent: batisseur\n")
        # R-2 : le résumé nomme un agent sans carnet en cours
        carnet(coffre, "orphelin", "2026-11-01-orphelin-a.md", "assistant", t - 400)
        resume(coffre, "orphelin", "agent: visionnaire\n")
        # R-3 : résumé sans `agent:`
        carnet(coffre, "muet", "2026-11-01-muet-a.md", "batisseur", t - 600)
        carnet(coffre, "muet", "2026-11-02-muet-b.md", "assistant", t - 300)
        resume(coffre, "muet", "type: projet\n")
        # R-5 : le parent dit batisseur, le sous-projet n'a pas de résumé
        resume(coffre, "parent", "agent: batisseur\n")
        carnet(coffre, os.path.join("parent", "enfant"), "2026-11-03-enfant-a.md", "batisseur", t - 700)
        carnet(coffre, os.path.join("parent", "enfant"), "2026-11-04-enfant-b.md", "assistant", t - 200)

        par_nom = {c.nom: c for c in chantiers.lister_chantiers(coffre)}

        optim = par_nom.get("optim")
        verifier(
            "R-1 : le résumé désigne l'agent du projet",
            optim is not None and optim.agent == "batisseur",
            f"agent : {optim.agent if optim else None!r}",
        )
        verifier(
            "R-1 : le projet s'ouvre sur le carnet le plus récent de cet agent",
            optim is not None and optim.carnet.endswith("2026-11-07-optim-plan.md"),
            f"carnet : {optim.carnet if optim else None!r}",
        )
        orphelin = par_nom.get("orphelin")
        verifier(
            "R-2 : sans carnet de l'agent du résumé, repli sur le plus récent",
            orphelin is not None and orphelin.agent == "assistant",
            f"agent : {orphelin.agent if orphelin else None!r}",
        )
        muet = par_nom.get("muet")
        verifier(
            "R-3 : un résumé sans agent ne change rien",
            muet is not None and muet.agent == "assistant",
            f"agent : {muet.agent if muet else None!r}",
        )
        enfant = par_nom.get("enfant")
        verifier(
            "R-5 : un sous-projet ne lit pas le résumé de son parent",
            enfant is not None and enfant.agent == "assistant",
            f"agent : {enfant.agent if enfant else None!r}",
        )
        veille = chantiers.resoudre(coffre, os.path.join("0-PROJETS", "optim", "carnets", "2026-11-10-optim-veille.md"))
        verifier(
            "R-4 : un carnet ouvert par son identifiant garde son agent",
            veille is not None and veille.agent == "administrateur",
            f"agent : {veille.agent if veille else None!r}",
        )
        verifier(
            "le carnet de l'autre agent reste dans les carnets du projet (US-86)",
            optim is not None and len(chantiers.lister_carnets(coffre, optim.dossier)) == 2,
        )
    finally:
        shutil.rmtree(coffre, ignore_errors=True)

    print()
    if ECHECS:
        print(f"{len(ECHECS)} échec(s) : " + " ; ".join(ECHECS))
        return 1
    print("Tous les critères passent.")
    return 0


if __name__ == "__main__":
    main()
    sys.exit(1 if ECHECS else 0)
