"""M2-1 — la ligne de tour d'une boucle d'équipe (exception au preview, OBSIA #267).

Un cas par geste que `contrat-coffre-parent` exige du serveur ; tant que cette
suite n'est pas verte sur main, l'exception n'est pas en vigueur.

  1. Bornes : quatre champs, statut dans STATUTS_FINAUX, membre de l'équipe,
     compteur entier, au plus LIGNE_DE_TOUR_MAX caractères ; refus hors bornes.
  2. Garde des secrets avant l'ajout.
  3. Verrou de fichier propre au serveur, dans le dépôt de données.
  4. Carnet propre exigé ; ligne du tour précédent retrouvée à l'identique
     (le gestionnaire peut écrire avant ou après elle).
  5. Index vérifié avant le commit : un autre fichier indexé ⇒ refus, rien commité.
  6. Un commit marqué ne portant que la ligne, sur la branche courante.
  7. Commit faux reconnu après coup ⇒ `git revert` de lui seul.
  8. Copie datée du carnet, ligne au journal, échec consigné.
  9. Chemin du carnet à espaces et accents (essai réel du 2026-11-20 : Git
     cite ces chemins, `split()` les coupait, toute ligne était refusée).

Usage : python3 tests/test_ligne_de_tour.py
"""

import os
import subprocess
import sys
import tempfile

RACINE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, RACINE)

from obsia_ui import ligne_de_tour as ldt  # noqa: E402

ECHECS = []
CARNET = "0-PROJETS/X/carnets/2026-11-11-X-essai.md"
EQUIPE = ["assistant", "visionnaire"]


def verifier(nom, condition, detail=""):
    marque = "OK " if condition else "ÉCHEC"
    print(f"[{marque}] {nom}" + (f" — {detail}" if detail and not condition else ""))
    if not condition:
        ECHECS.append(nom)
    return condition


def git(coffre, *args):
    return subprocess.run(["git", "-C", coffre, *args], capture_output=True, text=True)


def coffre_neuf(carnet=CARNET):
    coffre = tempfile.mkdtemp(prefix="obsia-ldt-")
    os.makedirs(os.path.join(coffre, os.path.dirname(carnet)))
    os.makedirs(os.path.join(coffre, "_MAINTENANCE"))
    with open(os.path.join(coffre, carnet), "w") as f:
        f.write("# Carnet\n\n## Registre de la boucle d'équipe — 2026-11-11\n\n1. [visionnaire] relire\n")
    git(coffre, "init", "-q", "-b", "main")
    git(coffre, "config", "user.name", "essai")
    git(coffre, "config", "user.email", "essai@exemple.invalid")
    git(coffre, "add", "-A")
    git(coffre, "commit", "-qm", "départ")
    return coffre


def lire(coffre, rel=CARNET):
    with open(os.path.join(coffre, rel)) as f:
        return f.read()


def refuse(nom, fonction):
    try:
        fonction()
    except ldt.LigneRefusee as exc:
        verifier(nom, True)
        return str(exc)
    verifier(nom, False, "aucun refus")
    return ""


def main():
    # 1. bornes
    ligne = ldt.formater(1, "visionnaire", "termine", 0, EQUIPE)
    verifier("1. format à quatre champs", ligne == "- tour 1 | visionnaire | termine | compteur 0", ligne)
    refuse("1. statut hors STATUTS_FINAUX refusé", lambda: ldt.formater(1, "visionnaire", "plan : 1. tout", 0, EQUIPE))
    refuse("1. membre hors équipe refusé", lambda: ldt.formater(1, "inconnu", "termine", 0, EQUIPE))
    refuse("1. compteur non entier refusé", lambda: ldt.formater(1, "visionnaire", "termine", "3", EQUIPE))
    refuse("1. numéro de tour invalide refusé", lambda: ldt.formater(0, "visionnaire", "termine", 0, EQUIPE))
    long_nom = "a" * (ldt.LIGNE_DE_TOUR_MAX + 1)
    refuse("1. au-delà de LIGNE_DE_TOUR_MAX : refus, pas de troncature",
           lambda: ldt.formater(1, long_nom, "termine", 0, EQUIPE + [long_nom]))
    verifier("1. LIGNE_DE_TOUR_MAX vaut 200", ldt.LIGNE_DE_TOUR_MAX == 200)

    # 2. secrets
    refuse("2. une forme de secret est refusée avant l'ajout",
           lambda: ldt.formater(1, "age-secret-key-1qqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqq", "termine", 0,
                                EQUIPE + ["age-secret-key-1qqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqqq"]))

    # 6. le commit
    coffre = coffre_neuf()
    avant_head = git(coffre, "rev-parse", "HEAD").stdout.strip()
    sha = ldt.inscrire(coffre, CARNET, ligne, precedente=None)
    verifier("6. la ligne est à la fin du carnet", lire(coffre).endswith(ligne + "\n"), lire(coffre)[-120:])
    noms = git(coffre, "show", "--name-only", "--format=", "HEAD").stdout.split()
    verifier("6. le commit ne porte que le carnet", noms == [CARNET], f"{noms}")
    diff = git(coffre, "show", "--format=", "-U0", "HEAD").stdout
    ajouts = [l for l in diff.splitlines() if l.startswith("+") and not l.startswith("+++")]
    retraits = [l for l in diff.splitlines() if l.startswith("-") and not l.startswith("---")]
    verifier("6. le commit n'ajoute que la ligne", ajouts == ["+" + ligne] and not retraits, diff)
    message = git(coffre, "log", "-1", "--format=%s").stdout.strip()
    verifier("6. commit marqué", message.startswith(ldt.MARQUE), message)
    verifier("6. un seul commit de plus", git(coffre, "rev-parse", "HEAD~1").stdout.strip() == avant_head and sha)

    # 8. trace
    copies = os.listdir(os.path.join(coffre, "_MAINTENANCE", "copies"))
    verifier("8. copie datée du carnet", len(copies) == 1, f"{copies}")
    journal = lire(coffre, "_MAINTENANCE/journal.md")
    verifier("8. la ligne est au journal", "ligne de tour 1" in journal and CARNET in journal, journal)

    # 3. verrou
    verifier("3. verrou de fichier dans le dépôt, nom propre au serveur",
             os.path.exists(os.path.join(coffre, ".git", ldt.NOM_VERROU)) and "obsia-ui" in ldt.NOM_VERROU)

    # 4. carnet propre, ligne précédente
    ligne2 = ldt.formater(2, "assistant", "termine", 1, EQUIPE)
    with open(os.path.join(coffre, CARNET), "a") as f:
        f.write("- note du gestionnaire, non commitée\n")
    texte_sale = lire(coffre)
    refuse("4. carnet modifié non commité : refus", lambda: ldt.inscrire(coffre, CARNET, ligne2, precedente=ligne))
    verifier("4. refus : carnet laissé tel quel", lire(coffre) == texte_sale)
    git(coffre, "commit", "-qam", "le gestionnaire écrit après la ligne")
    ldt.inscrire(coffre, CARNET, ligne2, precedente=ligne)
    verifier("4. le gestionnaire a écrit après la ligne : accepté", lire(coffre).endswith(ligne2 + "\n"))
    texte = lire(coffre).replace(ligne + "\n", "- tour 1 | visionnaire | erreur | compteur 0\n")
    with open(os.path.join(coffre, CARNET), "w") as f:
        f.write(texte)
    git(coffre, "commit", "-qam", "ligne 1 modifiée par quelqu'un")
    ligne3 = ldt.formater(3, "visionnaire", "termine", 0, EQUIPE)
    head = git(coffre, "rev-parse", "HEAD").stdout.strip()
    message = refuse("4. ligne précédente modifiée : refus", lambda: ldt.inscrire(coffre, CARNET, ligne3, precedente=ligne2.replace("tour 2", "tour 9")))
    verifier("4. refus : aucun commit", git(coffre, "rev-parse", "HEAD").stdout.strip() == head)
    journal = lire(coffre, "_MAINTENANCE/journal.md")
    verifier("8. l'échec est consigné au journal", "refusée" in journal, journal[-300:])

    # 5. index
    with open(os.path.join(coffre, "autre.md"), "w") as f:
        f.write("autre\n")
    git(coffre, "add", "autre.md")
    avant = lire(coffre)
    refuse("5. un autre fichier indexé : refus", lambda: ldt.inscrire(coffre, CARNET, ligne3, precedente=ligne2))
    verifier("5. refus : rien commité, carnet rétabli",
             git(coffre, "rev-parse", "HEAD").stdout.strip() == head and lire(coffre) == avant)
    git(coffre, "reset", "-q", "autre.md")
    os.remove(os.path.join(coffre, "autre.md"))

    # 7. commit faux après coup → revert de lui seul
    origine = ldt._commit_conforme
    ldt._commit_conforme = lambda *a, **k: False
    try:
        refuse("7. commit reconnu faux : refus", lambda: ldt.inscrire(coffre, CARNET, ligne3, precedente=ligne2))
    finally:
        ldt._commit_conforme = origine
    sujets = git(coffre, "log", "-3", "--format=%s").stdout.splitlines()
    verifier("7. défait par git revert du seul commit",
             sujets and sujets[0].startswith("Revert") and sujets[1].startswith(ldt.MARQUE), f"{sujets}")
    verifier("7. le carnet n'a plus la ligne", not lire(coffre).endswith(ligne3 + "\n"))

    # 6. carnet sans saut de ligne final (fréquent sous un éditeur)
    sans = coffre_neuf()
    with open(os.path.join(sans, CARNET), "a") as f:
        f.write("- dernière ligne sans saut")
    git(sans, "commit", "-qam", "carnet sans saut final")
    ldt.inscrire(sans, CARNET, ligne, precedente=None)
    verifier("6. carnet sans saut de ligne final : la ligne s'ajoute, la dernière reste intacte",
             lire(sans).endswith("- dernière ligne sans saut\n" + ligne + "\n"), lire(sans)[-120:])

    # 9. chemin à espaces et accents, deux tours de suite
    accents = "0-PROJETS/Optimisation écosystèmes X/carnets/2026-11-20-Optimisation écosystèmes X-essai.md"
    ea = coffre_neuf(accents)
    try:
        ldt.inscrire(ea, accents, ligne, precedente=None)
        ldt.inscrire(ea, accents, ligne2, precedente=ligne)
        verifier("9. chemin à espaces et accents : deux lignes commitées",
                 lire(ea, accents).endswith(ligne + "\n" + ligne2 + "\n"), lire(ea, accents)[-120:])
    except ldt.LigneRefusee as exc:
        verifier("9. chemin à espaces et accents : deux lignes commitées", False, str(exc))

    # 3. le verrou sérialise vraiment (un autre détenteur fait attendre)
    import fcntl
    import threading
    import time
    v = coffre_neuf()
    chemin_verrou = os.path.join(v, ".git", ldt.NOM_VERROU)
    detenteur = open(chemin_verrou, "a+")
    fcntl.flock(detenteur, fcntl.LOCK_EX)
    fini = threading.Event()
    fil = threading.Thread(target=lambda: (ldt.inscrire(v, CARNET, ligne, precedente=None), fini.set()))
    fil.start()
    time.sleep(0.6)
    verifier("3. tant qu'un autre tient le verrou, l'ajout attend", not fini.is_set())
    fcntl.flock(detenteur, fcntl.LOCK_UN)
    detenteur.close()
    fil.join(10)
    verifier("3. le verrou rendu, l'ajout se fait", fini.is_set() and lire(v).endswith(ligne + "\n"))

    # 7. un autre écrivain commite entre notre commit et sa vérification : rien n'est défait
    a_ = coffre_neuf()
    def autre_commit(racine):
        with open(os.path.join(racine, "autre.md"), "w") as f:
            f.write("autre\n")
        git(racine, "add", "autre.md")
        git(racine, "commit", "-qm", "commit d'un agent")
    ldt._apres_commit, origine_ac = autre_commit, ldt._apres_commit
    try:
        refuse("7. autre commit pendant l'ajout : refus", lambda: ldt.inscrire(a_, CARNET, ligne, precedente=None))
    finally:
        ldt._apres_commit = origine_ac
    sujets = git(a_, "log", "-2", "--format=%s").stdout.splitlines()
    verifier("7. le commit de l'autre n'est pas défait, aucun revert",
             sujets[0] == "commit d'un agent" and sujets[1].startswith(ldt.MARQUE)
             and "Revert" not in git(a_, "log", "--format=%s").stdout, f"{sujets}")

    # 7. revert impossible : arrêt sans toucher au dépôt
    r = coffre_neuf()
    def salir(racine):
        with open(os.path.join(racine, CARNET), "a") as f:
            f.write("- modification locale\n")
    ldt._apres_commit, ldt._commit_conforme = salir, (lambda *a, **k: False)
    try:
        message = refuse("7. commit faux et revert impossible : refus", lambda: ldt.inscrire(r, CARNET, ligne, precedente=None))
    finally:
        ldt._apres_commit, ldt._commit_conforme = origine_ac, origine
    verifier("7. revert impossible : dépôt laissé tel quel, cause dite",
             "revert impossible" in message and "Revert" not in git(r, "log", "--format=%s").stdout
             and lire(r).endswith("- modification locale\n"), message)

    # rétablir sans écraser un autre écrivain : l'index est refusé, mais un agent
    # a écrit le carnet entre-temps — son texte reste
    w = coffre_neuf()
    with open(os.path.join(w, "autre.md"), "w") as f:
        f.write("autre\n")
    git(w, "add", "autre.md")
    ecrit_par_agent = "- écrit par un agent pendant l'ajout\n"
    origine_add = ldt._git
    def git_espion(racine, *args):
        rendu = origine_add(racine, *args)
        if args[:2] == ("add", "--"):
            with open(os.path.join(racine, CARNET), "a") as f:
                f.write(ecrit_par_agent)
        return rendu
    ldt._git = git_espion
    try:
        message = refuse("rétablir : index refusé, le carnet a bougé : refus",
                         lambda: ldt.inscrire(w, CARNET, ligne, precedente=None))
    finally:
        ldt._git = origine_add
    verifier("rétablir : le texte de l'autre écrivain n'est pas effacé",
             lire(w).endswith(ecrit_par_agent) and "à vérifier à la main" in message, message)

    # commit du carnet après une écriture avec preview : seulement le texte montré
    c = coffre_neuf()
    montre = lire(c) + "\n## Registre approuvé\n"
    with open(os.path.join(c, CARNET), "w") as f:
        f.write(montre + "- ajout d'un agent après le preview\n")
    refuse("commit du carnet : texte différent de celui montré, refus",
           lambda: ldt.commiter_carnet(c, CARNET, "registre approuvé", attendu=montre))
    verifier("commit du carnet : rien commité", git(c, "log", "-1", "--format=%s").stdout.strip() == "départ")

    # lecture d'une boucle au carnet (M2-3)
    texte = ("## Registre de la boucle d'équipe — d\n\nDemande : x\n\n1. plan\n\nRevue du plan : approuvé.\n"
             "- tour 1 | assistant | termine | compteur 3\n"
             "## Registre de la boucle d'équipe — d\n\nDemande : x\n\n2. replan\n\nRevue du plan : approuvé.\n"
             "- tour 2 | assistant | termine | compteur 0\n"
             "## Registre de la boucle d'équipe (reprise) — d\n\nDemande : x\n\n3. reprise\n\nRevue du plan : approuvé.\n"
             "- tour 3 | visionnaire | termine | compteur 4\n")
    lu = ldt.lecture_de_boucle(texte, 0)
    verifier("lecture : blocs, remises hors reprise, dernier plan, lignes, pas de bilan",
             lu["blocs"] == 3 and lu["remises"] == 1 and lu["plan"] == "3. reprise"
             and len(lu["lignes"]) == 3 and not lu["bilan"], f"{lu}")
    verifier("lecture depuis une origine plus loin", ldt.lecture_de_boucle(texte, 2)["lignes"] == ["- tour 3 | visionnaire | termine | compteur 4"])

    # hors dépôt Git
    nu = tempfile.mkdtemp(prefix="obsia-ldt-nu-")
    os.makedirs(os.path.join(nu, os.path.dirname(CARNET)))
    with open(os.path.join(nu, CARNET), "w") as f:
        f.write("# Carnet\n")
    refuse("6. coffre hors dépôt Git : refus", lambda: ldt.inscrire(nu, CARNET, ligne, precedente=None))

    # fcntl absent (Windows) : le verrou indisponible se refuse nommé —
    # les appelants ne rattrapent que `LigneRefusee`. Un vrai dépôt : le
    # refus doit venir du verrou, pas d'un porte d'entrée manquante.
    original_fcntl = sys.modules.get("fcntl")
    sys.modules["fcntl"] = None
    try:
        verrou = coffre_neuf()
        refuse("fcntl absent : le verrou indisponible se refuse nommé",
               lambda: ldt.inscrire(verrou, CARNET, ligne, precedente=None))
        refuse("fcntl absent : commiter_carnet se refuse nommé",
               lambda: ldt.commiter_carnet(verrou, CARNET, "essai"))
    finally:
        if original_fcntl is None:
            sys.modules.pop("fcntl", None)
        else:
            sys.modules["fcntl"] = original_fcntl

    print()
    print(f"{len(ECHECS)} échec(s)" if ECHECS else "Tout est vert.")


if __name__ == "__main__":
    main()
    sys.exit(1 if ECHECS else 0)
