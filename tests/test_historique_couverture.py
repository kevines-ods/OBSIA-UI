"""L'historique des relevés de couverture vit hors de CONSTRAINTS.md (tranche 3).

CONSTRAINTS.md portait mêlés la règle (régime bloquant, garde du plancher,
tableau tenu avec des chiffres) et le journal daté de vingt relevés : chaque
lecteur paie tout l'historique pour n'avoir besoin que de la règle et du
chiffre du jour. La tranche 3 est un **déménagement**, pas une révision :
aucun chiffre n'est réécrit ni réinterprété — les paragraphes « Puis »
partent tels quels, et ce qui reste ne change pas.

Ce que ce test tient, une preuve par critère :
1. l'historique vit dans son propre fichier sous `docs/`, nommé par le
   renvoi de `CONSTRAINTS.md` — un renvoi mort (fichier absent) se voit ;
2. le journal déménagé est **complet** : le premier relevé (« Puis **89,2 %** »
   à la phase 6) et le dernier (« 6622/7158 », tranche 2 du 2026-11-13) y
   sont, et tous les paragraphes « Puis **… %** » ont suivi ;
3. `CONSTRAINTS.md` garde le chiffre du jour — le dernier relevé, daté —
   et porte le renvoi vers le journal ;
4. il ne reste **aucun** paragraphe « Puis » dans `CONSTRAINTS.md` :
   l'historique ne s'y survit pas en double ;
5. la règle reste entière : le régime bloquant, le tableau « Tenu avec des
   chiffres » et sa ligne de couverture, le plancher tenu à chaque *diff*,
   et la lecture du seuil par `mesurer_couverture.py` fonctionne toujours.
"""
import os
import re
import sys

ICI = os.path.dirname(os.path.abspath(__file__))
RACINE = os.path.dirname(ICI)
sys.path.insert(0, ICI)
CONSTRAINTS = os.path.join(RACINE, "CONSTRAINTS.md")

ECHECS = []


def verifier(nom, condition, detail=""):
    print(f"[{'OK ' if condition else 'ÉCHEC'}] {nom}" + (f" — {detail}" if detail and not condition else ""))
    if not condition:
        ECHECS.append(nom)


avec_contraints = open(CONSTRAINTS, encoding="utf-8").read()

# 3 — le chiffre du jour et le renvoi restent dans CONSTRAINTS.md — la forme,
# pas un chiffre gravé : le chiffre du jour est celui de la dernière mesure,
# il bouge à chaque tranche, et ce test ne doit pas le figer.
LIGNE_DU_JOUR = re.compile(
    r"Dernier relevé : \*\*\d+(?:,\d+)? %\*\* des instructions \(\*\*\d+/\d+\*\*\), le \d{4}-\d{2}-\d{2}",
)
verifier("CONSTRAINTS.md garde le chiffre du jour (dernier relevé, daté)",
         bool(LIGNE_DU_JOUR.search(avec_contraints)),
         [l for l in avec_contraints.splitlines() if "Dernier relevé" in l][:1])
RENVOI = re.compile(r"`docs/([A-Za-z0-9\-]+\.md)`")
lignes_de_renvoi = [l for l in avec_contraints.splitlines()
                     if "historique" in l.lower() and RENVOI.search(l)]
trouves = [RENVOI.search(l).group(1) for l in lignes_de_renvoi]
journal = os.path.join(RACINE, "docs", trouves[0]) if trouves else ""
verifier("CONSTRAINTS.md porte un renvoi vers le journal sous docs/",
         bool(trouves) and os.path.isfile(journal),
         f"renvoi trouvé : {trouves[:1]}")

# 1 — le fichier du renvoi existe : un renvoi mort se voit, il ne se devine pas.
if trouves and journal:
    veritable_journal = open(journal, encoding="utf-8").read()
else:
    veritable_journal = ""
    verifier("le journal désigné par le renvoi existe", False, "renvoi absent ou cassé")

# 2 — le journal déménagé est complet : premier et dernier relevés, et tous
# les « Puis » ont suivi.
if veritable_journal:
    verifier("le journal commence au premier relevé (89,2 %, phase 6)",
             "Puis **89,2 %**" in veritable_journal and "la phase 6" in veritable_journal,
             veritable_journal[:80])
    verifier("le journal va jusqu'au dernier relevé (6622/7158, tranche 2)",
             "6622/7158" in veritable_journal and "tranche 2" in veritable_journal)
    dans_le_journal = len(re.findall(r"Puis \*\*\d", veritable_journal))
    verifier("tous les paragraphes « Puis » ont suivi (au moins 17 relevés)",
             dans_le_journal >= 17, dans_le_journal)

# 4 — il ne reste aucun historique dans CONSTRAINTS.md.
verifier("CONSTRAINTS.md ne garde aucun paragraphe « Puis »",
         re.findall(r"Puis \*\*\d", avec_contraints) == [],
         len(re.findall(r"Puis \*\*\d", avec_contraints)))

# 5 — la règle reste entière et le lecteur du seuil fonctionne toujours.
verifier("le régime bloquant reste écrit", "**Régime : bloquant.**" in avec_contraints)
verifier("le tableau « Tenu avec des chiffres » reste", "## Tenu avec des chiffres" in avec_contraints)
verifier("le plancher tenu à chaque diff reste", "## Le plancher — tenu à chaque *diff*" in avec_contraints)
verifier("la ligne de couverture du tableau reste (≥ 87 %, mesurer_couverture.py)",
         "≥ 87 %" in avec_contraints and "mesurer_couverture.py" in avec_contraints)
verifier("les exceptions tracées restent", "## Exceptions tracées" in avec_contraints)
try:
    import mesurer_couverture  # noqa: E402

    seuil = mesurer_couverture.seuil_du_tableau(CONSTRAINTS, "mesurer_couverture.py")
    verifier("mesurer_couverture lit toujours son seuil dans CONSTRAINTS.md (87)",
             seuil == 87.0, seuil)
except Exception as exc:  # noqa: BLE001
    verifier("mesurer_couverture lit toujours son seuil dans CONSTRAINTS.md", False, exc)

print()
print("Toutes les vérifications passent." if not ECHECS else f"{len(ECHECS)} échec(s).")
sys.exit(1 if ECHECS else 0)
