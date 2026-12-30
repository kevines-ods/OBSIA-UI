"""Chantier 2026-11-03 — la conversation ouverte se resynchronise après une coupure.

Ce que ce fichier prouve, en rejouant la vraie page dans un DOM simulé
(`tests/harnais_page.mjs`) :

- **une réouverture du flux relit la conversation** : le flux se coupe pendant un
  tour, le tour se termine côté serveur, le navigateur rouvre seul et rejoue
  `open` — la réponse arrivée pendant le trou doit apparaître. C'est le symptôme
  exact du 2026-11-03 : trois tours terminés, écran figé, agent cru muet ;
- **le retour sur l'onglet la relit aussi** : un onglet caché pendant la coupure
  peut rater la réouverture, les listes seules ne ramèneraient jamais le tour ;
- **un filet périodique tourne pendant un tour** et **se range dès qu'il finit** :
  sans lui, une connexion qui ne rend plus rien laisserait l'écran figé sans
  qu'aucun `open` ne vienne le réveiller ;
- **une rafale d'événements ne lance qu'une relecture à la fois** (2026-12-16) :
  une en vol, une seule qui la suit, et une relecture bloquée au-delà de 30 s
  n'empêche pas la suivante — 249 relectures de 530 Ko en cinq minutes avaient
  figé le navigateur du téléphone ;
- **une relecture plus ancienne n'écrase pas une plus récente** (relecture du
  Contradicteur) : deux relectures de la même conversation se chevauchent, le
  réseau les rend dans le désordre, et la vieille réponse réafficherait « en
  cours » tout en réarmant le filet — le symptôme d'origine, réintroduit.

Ce que ce fichier ne prouve pas : que le navigateur peint ce résultat. La coupure
est simulée (la source passe en erreur, puis rejoue `open`) ; le comportement d'un
vrai réseau coupé reste à voir à la main.

`node` est requis, et son absence **échoue** au lieu d'être sautée : un contrôle qui
se saute se lit comme un vert.

Bibliothèque standard seule, comme le reste du dépôt.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys

RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PAGE = os.path.join(RACINE, "obsia_ui", "static", "app.html")
HARNAIS = os.path.join(RACINE, "tests", "harnais_page.mjs")

#: Les quatre scénarios du harnais que ce fichier exige, et le nombre de critères
#: attendus pour chacun — un scénario vidé de ses vérifications ne passe pas.
ATTENDUS = {
    "flux coupé": 2,
    "retour sur l'onglet": 1,
    "filet pendant un tour": 4,
    # 2026-11-18 : un message envoyé s'affiche même flux muet ; un flux mort
    # sans se fermer est rouvert par la veille.
    "envoi sans flux": 2,
    "flux muet": 3,
    # 2026-11-19 : le flux du panneau terminal, même veille.
    "terminal muet": 3,
    "relectures dans le désordre": 5,
    # 2026-12-16 : une rafale d'événements ne lance qu'une relecture à la fois.
    "rafale d'événements": 7,
    # Relecture de la PR #336 : l'attente derrière une relecture bloquée se résout.
    "suivante d'une relecture bloquée": 4,
    # CI de la PR #336 : un refus survit à la relecture regroupée qui le suit.
    "refus d'une relecture regroupée": 1,
}

ECHECS: list[str] = []


def verifier(nom: str, condition: bool, detail: str = "") -> None:
    marque = "OK " if condition else "ÉCHEC"
    print(f"[{marque}] {nom}" + (f" — {detail}" if detail else ""))
    if not condition:
        ECHECS.append(nom)


def main() -> int:
    node = shutil.which("node")
    if node is None:
        verifier("node est présent pour exécuter la page", False, "node introuvable : `node --version` doit répondre")
        print(f"\nÉCHECS ({len(ECHECS)}) : " + " ; ".join(ECHECS))
        return 1

    proc = subprocess.run([node, HARNAIS, PAGE], capture_output=True, text=True, timeout=180, cwd=RACINE)
    if proc.returncode != 0:
        verifier("le harnais exécute la page", False, f"node a rendu {proc.returncode} : {proc.stderr.strip()[:800]}")
        print(f"\nÉCHECS ({len(ECHECS)}) : " + " ; ".join(ECHECS))
        return 1
    try:
        rapport = json.loads(proc.stdout)
    except json.JSONDecodeError as exc:
        verifier("le harnais rend un rapport lisible", False, f"{exc} — sortie : {proc.stdout[:400]}")
        print(f"\nÉCHECS ({len(ECHECS)}) : " + " ; ".join(ECHECS))
        return 1

    for scenario, minimum in ATTENDUS.items():
        siennes = [v for v in rapport["verifications"] if v["scenario"] == scenario]
        verifier(
            f"le harnais a rejoué le scénario « {scenario} »",
            len(siennes) >= minimum,
            f"{len(siennes)} vérification(s), {minimum} attendue(s)",
        )
        for v in siennes:
            verifier(f"{scenario} — {v['nom']}", v["ok"], v["detail"])

    if ECHECS:
        print(f"\nÉCHECS ({len(ECHECS)}) : " + " ; ".join(ECHECS))
        return 1
    print("\nRésynchronisation du flux : tout est vert.")
    return 0


if __name__ == "__main__":
    issue = main()
    sys.exit(1 if ECHECS else (issue or 0))
