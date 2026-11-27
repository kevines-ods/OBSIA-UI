"""Tranche U1 — la section « Mise à jour », en lecture seule (cadrage M1).

Sur de **vrais dépôts Git temporaires** — jamais un Git simulé : ce qu'on
éprouve, c'est ce que Git répond. La suite prouve :

  1. sans dépôt Git : refus nommé `pas-de-depot` ; sans git : `git-introuvable` ;
  2. git est résolu en chemin absolu au démarrage ;
  3. arbre propre puis sale : « version locale modifiée » ;
  4. le commit en service est le HEAD du démarrage ; un HEAD changé ensuite
     dit « redémarrage nécessaire », sans changer le commit en service ;
  5. les 5 dernières fusions, première parenté : numéro et première ligne
     non vide du corps pour une PR, le sujet tel quel sinon ;
  6. disponibilité : branche sans suivi (refus nommé), FETCH_HEAD absent
     (« inconnue », jamais), ancien (« inconnue », sa date), récent
     (« à jour »), et commits en attente (« disponible », leur nombre) ;
  7. aucun fetch : la lecture ne touche ni FETCH_HEAD ni les références distantes ;
  8. la route GET /mise-a-jour : fermée sans jeton, rend l'état sous jeton ;
  9. relecture de la PR n°298 : une sortie non UTF-8 (nom de fichier latin-1)
     ne fait pas tomber la lecture ; un `git log` en échec rend
     « fusions-illisibles », jamais « 0 fusion » ; Git ne reçoit aucun
     secret de l'environnement ; un Git lent ne dépasse pas le budget de la
     lecture, qui se dit interrompue.

Usage : python3 tests/test_mise_a_jour.py
"""

import contextlib
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request

ICI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(ICI))

from obsia_ui import mise_a_jour  # noqa: E402

ECHECS = []


def verifier(nom, condition, detail=""):
    print(f"[{'OK ' if condition else 'ÉCHEC'}] {nom}" + (f" — {detail}" if detail and not condition else ""))
    if not condition:
        ECHECS.append(nom)


ENV_GIT = dict(os.environ, GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@t", GIT_COMMITTER_NAME="t",
               GIT_COMMITTER_EMAIL="t@t", GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1")


def git(dossier, *args):
    return subprocess.run(["git", "-C", dossier, *args], check=True, capture_output=True,
                          text=True, env=ENV_GIT).stdout.strip()


def commit(dossier, nom, contenu="x"):
    with open(os.path.join(dossier, nom), "w", encoding="utf-8") as f:
        f.write(contenu)
    git(dossier, "add", nom)
    git(dossier, "commit", "-q", "-m", f"ajoute {nom}")


def fusion(dossier, branche, message):
    git(dossier, "checkout", "-q", "-b", branche)
    commit(dossier, branche.replace("/", "-") + ".txt")
    git(dossier, "checkout", "-q", "main")
    git(dossier, "merge", "-q", "--no-ff", branche, "-m", message)


def depot_avec_amont(racine):
    """Un amont nu et son clone : la branche suivie est `origin/main`."""
    amont = os.path.join(racine, "amont.git")
    source = os.path.join(racine, "source")
    os.makedirs(source)
    git(source, "init", "-q", "-b", "main")
    commit(source, "a.txt")
    fusion(source, "batisseur/sans-corps", "Merge branch 'batisseur/sans-corps'")
    fusion(source, "batisseur/une-pr", "Merge pull request #12 from x/une-pr\n\n\n  Le titre de la PR  \n\nle reste du corps")
    fusion(source, "batisseur/pr-sans-corps", "Merge pull request #13 from x/pr-sans-corps")
    git(racine, "clone", "-q", "--bare", source, amont)
    clone = os.path.join(racine, "clone")
    git(racine, "clone", "-q", amont, clone)
    return source, amont, clone


def tests_refus(racine):
    hors = os.path.join(racine, "hors-depot")
    os.makedirs(hors)
    lecteur = mise_a_jour.Lecteur(hors)
    verifier("sans dépôt Git : refus nommé « pas-de-depot »",
             lecteur.etat() == {"refus": "pas-de-depot"}, str(lecteur.etat()))
    absent = mise_a_jour.Lecteur(hors, git=os.path.join(racine, "pas-de-git"))
    verifier("git introuvable : refus nommé « git-introuvable »",
             absent.etat() == {"refus": "git-introuvable"} and absent.git is None, str(absent.etat()))
    vide = mise_a_jour.Lecteur(hors, git="")
    verifier("git absent du PATH : même refus nommé", vide.etat() == {"refus": "git-introuvable"})


def tests_clone(racine):
    source, amont, clone = depot_avec_amont(racine)
    maintenant = [time.time()]
    lecteur = mise_a_jour.Lecteur(os.path.join(clone), horloge=lambda: maintenant[0])
    verifier("git est résolu en chemin absolu au démarrage",
             lecteur.git and os.path.isabs(lecteur.git), str(lecteur.git))
    head = git(clone, "rev-parse", "HEAD")
    e = lecteur.etat()
    verifier("le clone est nommé, son chemin rendu",
             e["clone"] == {"chemin": os.path.realpath(clone), "nom": "clone"}, str(e["clone"]))
    verifier("le commit en service est le HEAD du démarrage", e["en_service"] == head, str(e))
    verifier("arbre propre : ni « modifiée » ni « redémarrage nécessaire »",
             e["modifiee"] is False and e["redemarrage_necessaire"] is False, str(e))

    # 5. Les fusions, dans l'ordre de la première parenté.
    f = e["fusions"]
    verifier("trois fusions de première parenté, la plus récente d'abord",
             [x["numero"] for x in f] == [13, 12, None], str(f))
    verifier("une PR : son numéro et la première ligne non vide du corps",
             f[1]["titre"] == "Le titre de la PR", str(f[1]))
    verifier("une PR sans corps : le sujet tel quel",
             f[0]["titre"] == "Merge pull request #13 from x/pr-sans-corps", str(f[0]))
    verifier("une fusion sans numéro : le sujet tel quel",
             f[2]["numero"] is None and f[2]["titre"] == "Merge branch 'batisseur/sans-corps'", str(f[2]))
    verifier("chaque fusion porte sa date et son commit",
             all(x["date"] and len(x["commit"]) == 40 for x in f))
    for i in range(4):
        fusion(source, f"batisseur/lot-{i}", f"Merge pull request #{20 + i} from x/lot\n\nLot {i}")
    commit(source, "hors-fusion.txt")
    git(source, "push", "-q", amont, "main")

    # 6. Disponibilité — un clone neuf n'a pas de FETCH_HEAD : jamais contrôlé.
    fetch_head = os.path.join(clone, ".git", "FETCH_HEAD")
    if os.path.exists(fetch_head):
        os.remove(fetch_head)
    d = lecteur.etat()["disponibilite"]
    verifier("FETCH_HEAD absent : « inconnue », dernier contrôle jamais",
             d["etat"] == "inconnue" and d["dernier_controle"] is None and d["branche_suivie"] == "origin/main", str(d))
    verifier("la lecture n'a lancé aucun fetch (FETCH_HEAD toujours absent)", not os.path.exists(fetch_head))

    git(clone, "fetch", "-q")
    ancien = maintenant[0] - 2 * 3600
    os.utime(fetch_head, (ancien, ancien))
    d = lecteur.etat()["disponibilite"]
    verifier("des commits en attente : « disponible », leur nombre", d["etat"] == "disponible" and d["commits"] == 9, str(d))

    git(clone, "merge", "-q", "--ff-only", "origin/main")
    os.utime(fetch_head, (ancien, ancien))
    e = lecteur.etat()
    d = e["disponibilite"]
    verifier("FETCH_HEAD ancien : « inconnue », avec sa date",
             d["etat"] == "inconnue" and d["commits"] == 0 and d["dernier_controle"].startswith(
                 time.strftime("%Y-%m-%d", time.gmtime(ancien))), str(d))
    verifier("HEAD changé après le démarrage : « redémarrage nécessaire »",
             e["redemarrage_necessaire"] is True and e["en_service"] == head and e["disque"] != head, str(e))
    verifier("cinq fusions au plus, le corps de la plus récente en titre",
             len(e["fusions"]) == 5 and e["fusions"][0]["titre"] == "Lot 3", str(e["fusions"]))

    recent = maintenant[0] - 60
    os.utime(fetch_head, (recent, recent))
    d = lecteur.etat()["disponibilite"]
    verifier("FETCH_HEAD récent et rien en attente : « à jour »", d["etat"] == "a-jour", str(d))

    with open(os.path.join(clone, "a.txt"), "w", encoding="utf-8") as fic:
        fic.write("modifié")
    verifier("arbre sale : « version locale modifiée »", lecteur.etat()["modifiee"] is True)
    git(clone, "checkout", "-q", "a.txt")

    # Une branche sans suivi : refus nommé, le reste se lit toujours.
    git(clone, "checkout", "-q", "-b", "locale")
    e = lecteur.etat()
    verifier("branche sans suivi : refus nommé « branche-suivie-introuvable »",
             e["disponibilite"] == {"etat": "refus", "refus": "branche-suivie-introuvable"}, str(e["disponibilite"]))
    verifier("et le reste de la section se lit quand même", e["en_service"] == head and e["fusions"])
    return clone


def enveloppe(racine, nom, corps):
    """Un faux git qui fait `corps` puis passe la main au vrai."""
    chemin = os.path.join(racine, nom)
    with open(chemin, "w", encoding="utf-8") as f:
        f.write(f"#!/usr/bin/env bash\n{corps}\nexec {shutil.which('git')} \"$@\"\n")
    os.chmod(chemin, 0o755)
    return chemin


def tests_robustesse(racine):
    _, _, clone = depot_avec_amont(os.path.join(racine, "robustesse"))

    # 1. Un nom de fichier latin-1, rendu brut par `status` (quotepath éteint).
    git(clone, "config", "core.quotepath", "false")
    with open(os.path.join(clone.encode(), b"caf\xe9.txt"), "w") as f:
        f.write("x")
    try:
        e = mise_a_jour.Lecteur(clone).etat()
        ok, detail = e["modifiee"] is True, str(e.get("modifiee"))
    except Exception as exc:  # c'était un 500 avant la relecture
        ok, detail = False, repr(exc)
    verifier("une sortie Git non UTF-8 se lit : l'arbre est dit modifié, sans exception", ok, detail)

    # 2. `git log` en échec : la lecture le dit, ce n'est pas « aucune fusion ».
    casse = enveloppe(racine, "git-sans-log", 'case "$*" in *" log "*) exit 128 ;; esac')
    e = mise_a_jour.Lecteur(clone, git=casse).etat()
    verifier("un git log en échec rend « fusions-illisibles », jamais une liste vide",
             e["fusions"] is None and e["fusions_refus"] == "fusions-illisibles", str(e.get("fusions")))
    e = mise_a_jour.Lecteur(clone).etat()
    verifier("un git log lisible ne porte aucun refus", e["fusions_refus"] is None and e["fusions"])

    # 4. Git ne voit aucun secret de l'interface.
    trace = os.path.join(racine, "env-de-git.txt")
    espion = enveloppe(racine, "git-espion", f"env >> {trace}")
    avant = os.environ.get("OBSIA_UI_TOKEN")
    os.environ["OBSIA_UI_TOKEN"] = "secret-de-test-u1"
    os.environ["UN_JETON_API_KEY"] = "secret-de-test-u1"
    try:
        mise_a_jour.Lecteur(clone, git=espion).etat()
    finally:
        os.environ.pop("UN_JETON_API_KEY", None)
        if avant is None:
            os.environ.pop("OBSIA_UI_TOKEN", None)
        else:
            os.environ["OBSIA_UI_TOKEN"] = avant
    with open(trace, encoding="utf-8") as f:
        vu = f.read()
    verifier("Git ne reçoit ni le jeton de l'interface ni aucun secret de l'environnement",
             vu and "secret-de-test-u1" not in vu and "OBSIA_UI_" not in vu, vu[:200])
    verifier("… mais garde PATH et HOME, et lit sans verrou ni invite",
             "\nPATH=" in "\n" + vu and "GIT_OPTIONAL_LOCKS=0" in vu and "GIT_TERMINAL_PROMPT=0" in vu)

    # 5. Un Git lent : le budget borne toute la lecture.
    lent = enveloppe(racine, "git-lent", "sleep 1")
    budget = mise_a_jour.BUDGET_GIT
    mise_a_jour.BUDGET_GIT = 2.5
    try:
        lecteur = mise_a_jour.Lecteur(clone, git=lent)
        debut = time.monotonic()
        e = lecteur.etat()
        duree = time.monotonic() - debut
    finally:
        mise_a_jour.BUDGET_GIT = budget
    verifier("un Git lent ne dépasse pas le budget de la lecture", duree < 4, f"{duree:.1f} s")
    verifier("et la lecture se dit interrompue, sans prétendre redémarrage ni refus de suivi",
             e["interrompue"] is True and e["redemarrage_necessaire"] is False
             and e["disponibilite"]["etat"] == "inconnue", str(e))
    verifier("une lecture complète ne se dit pas interrompue",
             mise_a_jour.Lecteur(clone).etat()["interrompue"] is False)


def tests_budget_et_etats_non_lus(racine):
    """Contre-relecture de 0bde303 : une coupure du budget n'invente aucun état."""
    _, _, clone = depot_avec_amont(os.path.join(racine, "budget"))
    head = git(clone, "rev-parse", "HEAD")
    budget = mise_a_jour.BUDGET_GIT
    mise_a_jour.BUDGET_GIT = 2.0
    try:
        # a) `status` coupé par le budget, sur un arbre propre.
        status_lent = enveloppe(racine, "git-status-lent", 'case "$*" in *" status "*) sleep 4 ;; esac')
        e = mise_a_jour.Lecteur(clone, git=status_lent).etat()
        verifier("un status coupé par le budget est « non lu », jamais « modifiée »",
                 e["modifiee"] is None and e["interrompue"] is True, str(e.get("modifiee")))

        # b) Un démarrage lent : chaque appel a son propre budget.
        rev_parse_lent = enveloppe(racine, "git-rev-parse-lent", 'case "$*" in *rev-parse*) sleep 1.5 ;; esac')
        lecteur = mise_a_jour.Lecteur(clone, git=rev_parse_lent)
        verifier("deux appels lents au démarrage lisent quand même le commit en service",
                 lecteur.en_service == head, str(lecteur.en_service))
        verifier("… et rien ne fait dire « redémarrage nécessaire »",
                 lecteur.etat()["redemarrage_necessaire"] is False)

        # b bis) Un démarrage vraiment coupé : « non lu », jamais « redémarrage nécessaire ».
        head_coupe = enveloppe(racine, "git-head-coupe", 'case "$*" in *"--verify -q HEAD"*) sleep 4 ;; esac')
        lecteur = mise_a_jour.Lecteur(clone, git=head_coupe)
        lecteur.git = shutil.which("git")  # le disque se relit sans entrave
        e = lecteur.etat()
        verifier("un démarrage coupé laisse le commit en service non lu, sans « redémarrage nécessaire »",
                 e["en_service"] is None and e["redemarrage_necessaire"] is False and e["disque"] == head, str(e))
    finally:
        mise_a_jour.BUDGET_GIT = budget


def tests_route(racine, clone):
    coffre = os.path.join(racine, "coffre")
    os.makedirs(os.path.join(coffre, "OBSIA", "IA", "agents"))
    with open(os.path.join(coffre, "OBSIA", "IA", "agents", "assistant.md"), "w", encoding="utf-8") as f:
        f.write("---\nname: assistant\ndescription: a\nread_only: false\n---\n\nFICHE.\n")
    os.environ.update({"OBSIA_UI_TOKEN": "j", "OBSIA_VAULT_PATH": coffre, "OBSIA_UI_HOST": "127.0.0.1",
                       "OBSIA_UI_PORT": "0", "OBSIA_UI_DATA": os.path.join(racine, "donnees"),
                       "OBSIA_UI_TERMINAL": ""})
    from obsia_ui import config, server
    with contextlib.redirect_stderr(io.StringIO()):
        srv = server.construire_serveur(config.charger())
    srv.dependances.mise_a_jour = mise_a_jour.Lecteur(clone)
    fil = threading.Thread(target=srv.serve_forever, daemon=True)
    fil.start()
    base = f"http://127.0.0.1:{srv.server_address[1]}/mise-a-jour"
    try:
        try:
            urllib.request.urlopen(base, timeout=10)
            ferme = False
        except urllib.error.HTTPError as exc:
            ferme = exc.code == 401
        verifier("la route est fermée sans jeton", ferme)
        with urllib.request.urlopen(base + "?token=j", timeout=10) as r:
            corps = json.loads(r.read())
        verifier("sous jeton, elle rend l'état du clone",
                 corps.get("clone", {}).get("nom") == "clone" and corps.get("refus") is None, str(corps)[:200])
        verifier("elle ne confond pas le commit en service avec VERSION_SERVIE",
                 "version_servie" not in corps and len(corps.get("en_service") or "") == 40)
    finally:
        srv.shutdown()
        srv.server_close()
        fil.join(timeout=5)


if __name__ == "__main__":
    racine = tempfile.mkdtemp(prefix="obsia-mise-a-jour-")
    try:
        if not shutil.which("git"):
            verifier("git est disponible pour éprouver de vrais dépôts", False)
        else:
            tests_refus(racine)
            clone = tests_clone(racine)
            tests_robustesse(racine)
            tests_budget_et_etats_non_lus(racine)
            tests_route(racine, clone)
    finally:
        shutil.rmtree(racine, ignore_errors=True)
    print(f"\n{len(ECHECS)} échec(s)" if ECHECS else "\nTout est vert.")
    sys.exit(1 if ECHECS else 0)
