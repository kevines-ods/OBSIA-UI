#!/usr/bin/env python3
"""Le silence toléré d'un harness avant erreur — réglable dans le .env.

Critères d'acceptation, écrits **avant** le code.

  1. Sans `OBSIA_UI_DELAI_REPONSE`, le pont attend 300 s : c'est le défaut, le
     même sur toutes les machines.
  2. Réglé, c'est la valeur réglée qui gouverne.
  3. Une valeur illisible, nulle ou infinie est refusée **au démarrage**, en
     nommant la variable — comme `OBSIA_UI_DELAI_MODELE`.
  4. Les deux endroits qui construisent le pont lui transmettent réellement le
     réglage (contrôle statique : sans cela, la variable ne gouvernerait rien).
  5. La constante du module reste lue **à chaque attente** quand rien n'est
     réglé : `test_agents_cli_acp.py` raccourcit `DELAI_REPONSE` en cours de
     tour pour éprouver le pont muet, et ce raccourci doit continuer de marcher.

Bibliothèque standard seule, comme le reste du dépôt.

Usage : python3 tests/test_delai_reponse.py
"""
import ast
import os
import subprocess
import sys
import tempfile

RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, RACINE)

ECHECS: list[str] = []


def verifier(nom: str, condition: bool, detail: str = "") -> None:
    marque = "OK " if condition else "ÉCHEC"
    print(f"[{marque}] {nom}" + (f" — {detail}" if detail else ""))
    if not condition:
        ECHECS.append(nom)


def delai_du_pont(regle):
    """Ce que le pont attend, vu de l'extérieur, sans lancer d'agent.

    Un pont dont on ne fait que poser le réglage : c'est la seule chose que ces
    critères regardent, et lancer un vrai agent pour la lire coûterait un tour.
    """
    from obsia_ui.providers import acp

    fournisseur = acp.AcpProvider.__new__(acp.AcpProvider)
    fournisseur._delai_reponse = regle
    try:
        return fournisseur.delai_reponse
    except AttributeError:
        # Rien ne règle encore ce délai : le critère le dira, sans casser la suite.
        return None


def ponts_construits_sans_reglage() -> tuple[list[str], int]:
    """Les `AcpProvider(...)` qui ne reçoivent pas `delai_reponse=…`, et le total.

    Le contrôle est statique parce qu'un pont ne se construit qu'avec un agent
    installé : la CI n'en a pas, et le réglage doit être prouvé partout.
    """
    sans, total = [], 0
    for nom in ("commun.py", "agents.py"):
        chemin = os.path.join(RACINE, "obsia_ui", "gestionnaire", nom)
        arbre = ast.parse(open(chemin, encoding="utf-8").read())
        for noeud in ast.walk(arbre):
            if not isinstance(noeud, ast.Call):
                continue
            appele = noeud.func
            etiquette = appele.id if isinstance(appele, ast.Name) else getattr(appele, "attr", "")
            if etiquette != "AcpProvider":
                continue
            total += 1
            mots = {mot.arg: mot.value for mot in noeud.keywords if mot.arg}
            valeur = mots.get("delai_reponse")
            if not (isinstance(valeur, ast.Attribute) and valeur.attr == "delai_reponse"):
                sans.append(f"{nom}:{noeud.lineno}")
    return sans, total


def main() -> int:
    base = tempfile.mkdtemp(prefix="obsia-delai-")
    os.environ["OBSIA_UI_TOKEN"] = "jeton-de-test"
    os.environ["OBSIA_VAULT_PATH"] = base
    os.environ["OBSIA_UI_DATA"] = os.path.join(base, "data")
    os.environ.pop("OBSIA_UI_DELAI_REPONSE", None)

    from obsia_ui import config
    from obsia_ui.providers import acp

    try:
        # -- 1. le défaut, et le raccourci du pont muet ------------------------
        cfg = config.charger()
        reglage = getattr(cfg, "delai_reponse", "absent")
        verifier(
            "sans OBSIA_UI_DELAI_REPONSE, le pont attend 300 s",
            delai_du_pont(reglage) == 300.0,
            f"{delai_du_pont(reglage)!r} (réglage : {reglage!r})",
        )
        ancien = acp.DELAI_REPONSE
        try:
            acp.DELAI_REPONSE = 0.4
            verifier(
                "la constante du pont reste lue à chaque attente, pas figée à la construction",
                delai_du_pont(reglage) == 0.4,
                f"{delai_du_pont(reglage)!r} après avoir posé 0.4",
            )
        finally:
            acp.DELAI_REPONSE = ancien

        # -- 2. la valeur réglée ----------------------------------------------
        os.environ["OBSIA_UI_DELAI_REPONSE"] = "900"
        cfg = config.charger()
        reglage = getattr(cfg, "delai_reponse", "absent")
        verifier("OBSIA_UI_DELAI_REPONSE est lu", reglage == 900.0, str(reglage))
        verifier(
            "le silence toléré du pont devient celui du réglage",
            delai_du_pont(reglage) == 900.0,
            str(delai_du_pont(reglage)),
        )

        # -- 3. les valeurs refusées ------------------------------------------
        for mauvais in ("abc", "0", "-3", "nan", "inf"):
            essai = subprocess.run(
                [sys.executable, "-c", "from obsia_ui import config; config.charger()"],
                cwd=RACINE, capture_output=True, text=True,
                env={**os.environ, "OBSIA_UI_DELAI_REPONSE": mauvais},
            )
            verifier(
                f"une valeur illisible ou nulle ({mauvais!r}) est refusée au démarrage, en nommant la variable",
                essai.returncode != 0 and "OBSIA_UI_DELAI_REPONSE" in essai.stderr,
                essai.stderr.strip()[-120:],
            )

        # -- 4. le réglage est réellement transmis ----------------------------
        sans, total = ponts_construits_sans_reglage()
        verifier(
            "chaque construction du pont lui transmet le réglage",
            total >= 2 and not sans,
            f"{total} construction(s), sans réglage : {sans or 'aucune'}",
        )
    finally:
        os.environ.pop("OBSIA_UI_DELAI_REPONSE", None)

    if ECHECS:
        print(f"\n{len(ECHECS)} critère(s) en échec.")
        return 1
    print("\nTous les critères passent.")
    return 0


if __name__ == "__main__":
    issue = main()
    sys.exit(1 if ECHECS else (issue or 0))
