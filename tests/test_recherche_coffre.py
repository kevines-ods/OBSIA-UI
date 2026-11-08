#!/usr/bin/env python3
"""T4-1 — chercher dans le coffre, en lecture seule (`GET /coffre/recherche`).

Ce que cette suite doit prouver :

  1. **Un mot connu trouve le bon fichier**, avec la ligne et l'extrait.
  2. **Les règles de `GET /coffre` valent ici** : `..`, un chemin absolu, un
     lien qui sort — refus nommés (403, `code`) ; un lien qui sort n'est pas
     suivi pendant le parcours ; un fichier qui n'est pas du texte est ignoré.
  3. **Les cas se nomment** : `q` vide ou trop court (400), coffre illisible
     (503 avec la raison), zéro résultat (200, liste vide).
  4. **La limite tronque en le disant** (`tronque`, `total` exact).
  5. **Rien ne s'écrit** : la note garde son empreinte.

Usage : python3 tests/test_recherche_coffre.py
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, RACINE)

ECHECS = []


def verifier(nom, condition, detail=""):
    marque = "OK " if condition else "ÉCHEC"
    print(f"[{marque}] {nom}" + (f" — {detail}" if detail else ""))
    if not condition:
        ECHECS.append(nom)
    return condition


def ecrire(chemin, contenu, mode="w"):
    os.makedirs(os.path.dirname(chemin), exist_ok=True)
    with open(chemin, mode, **({} if "b" in mode else {"encoding": "utf-8"})) as f:
        f.write(contenu)
    return chemin


def empreinte(chemin):
    with open(chemin, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


def requete(url, jeton):
    req = urllib.request.Request(url, headers={"Authorization": f"Bearer {jeton}"})
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            return r.status, json.loads(r.read().decode())
    except urllib.error.HTTPError as exc:
        brut = exc.read().decode()
        try:
            return exc.code, json.loads(brut)
        except ValueError:
            return exc.code, brut


def url_recherche(base, **parametres):
    return base + "/coffre/recherche?" + urllib.parse.urlencode(parametres)


def main():
    from obsia_ui import coffre

    tmp = tempfile.mkdtemp(prefix="obsia-recherche-")
    try:
        racine = os.path.join(tmp, "coffre")
        dehors = os.path.join(tmp, "dehors")
        note = ecrire(os.path.join(racine, "0-SAVOIRS", "pompe à chaleur.md"),
                      "# Pompe\n\nLe réglage du circulateur se fait en hiver.\n")
        ecrire(os.path.join(racine, "0-PROJETS", "jardin.md"), "Rien à voir.\n")
        ecrire(os.path.join(racine, "0-PROJETS", "image.md"), b"\xff\xfecirculateur\x00", "wb")
        ecrire(os.path.join(racine, ".obsidian", "cache.md"), "circulateur caché\n")
        ecrire(os.path.join(dehors, "secret.md"), "circulateur hors du coffre\n")
        os.symlink(dehors, os.path.join(racine, "lien-dehors"))
        # Un lien de FICHIER qui sort : `resoudre` ne le voit pas (le départ
        # est la racine), seul le filtre par fichier l'écarte.
        os.symlink(os.path.join(dehors, "secret.md"), os.path.join(racine, "0-PROJETS", "lien-note.md"))
        ecrire(os.path.join(racine, ".git", "COMMIT_EDITMSG.md"), "circulateur dans git\n")
        ecrire(os.path.join(racine, "0-PROJETS", "depot", ".git", "notes.md"), "circulateur dans git\n")
        for i in range(30):
            ecrire(os.path.join(racine, "0-EN-VRAC", f"vrac {i:02d}.md"), "écureuil\n")

        # --- 1. le module ---------------------------------------------------
        r = coffre.chercher(racine, "Circulateur")
        verifier("un mot connu trouve le bon fichier, sans tenir compte de la casse",
                 [x["chemin"] for x in r["resultats"]] == ["0-SAVOIRS/pompe à chaleur.md"]
                 and r["resultats"][0]["ligne"] == 3 and "circulateur" in r["resultats"][0]["extrait"]
                 and r["total"] == 1 and r["tronque"] is False, repr(r))
        verifier("un lien de fichier qui sort du coffre n'est pas lu",
                 all("lien-note" not in x["chemin"] for x in r["resultats"]), repr(r))
        verifier("aucun dossier .git n'est parcouru", all(".git" not in x["chemin"] for x in r["resultats"]), repr(r))
        # Le choix d'afficher les dossiers en point peut changer : `.git` reste
        # hors de la recherche quand même (constante propre à la recherche).
        masque = coffre.PREFIXE_MASQUE
        coffre.PREFIXE_MASQUE = "§"
        try:
            r = coffre.chercher(racine, "dans git")
        finally:
            coffre.PREFIXE_MASQUE = masque
        verifier(".git reste exclu même si les dossiers en point s'affichent", r["total"] == 0, repr(r))
        r = coffre.chercher(racine, "écureuil", limite=20)
        verifier("la limite tronque en le disant, et le total reste exact",
                 len(r["resultats"]) == 20 and r["total"] == 30 and r["tronque"] is True, repr(r)[:200])
        r = coffre.chercher(racine, "introuvable-xyz")
        verifier("zéro résultat n'est pas une erreur", r == {"resultats": [], "total": 0, "tronque": False, "portee": ["md", "txt"]}, repr(r))
        r = coffre.chercher(racine, "circulateur", chemin="0-SAVOIRS")
        verifier("un sous-dossier borne la recherche", r["total"] == 1, repr(r))
        for chemin in ("../../etc/passwd", "/etc", "lien-dehors"):
            try:
                coffre.chercher(racine, "circulateur", chemin=chemin)
                verifier(f"le chemin {chemin!r} est refusé", False, "aucun refus")
            except coffre.HorsCoffre as exc:
                verifier(f"le chemin {chemin!r} est refusé en le nommant", chemin.split("/")[-1] in str(exc), str(exc))
        try:
            coffre.chercher(racine, "c")
            verifier("une requête d'un caractère est refusée", False, "aucun refus")
        except coffre.RequeteTropCourte as exc:
            verifier("une requête d'un caractère est refusée en le disant", "2" in str(exc), str(exc))
        try:
            coffre.chercher(racine, "circulateur", limite=coffre.LIMITE_MAX + 1)
            verifier("une limite au-delà du plafond est refusée", False, "aucun refus")
        except coffre.LimiteInvalide as exc:
            verifier("une limite au-delà du plafond est refusée en le disant", str(coffre.LIMITE_MAX) in str(exc), str(exc))

        # --- 2. la route -----------------------------------------------------
        os.environ["OBSIA_UI_TOKEN"] = "jeton-de-test"
        os.environ["OBSIA_VAULT_PATH"] = racine
        os.environ["OBSIA_UI_HOST"] = "127.0.0.1"
        os.environ["OBSIA_UI_PORT"] = "0"
        os.environ["OBSIA_UI_DATA"] = os.path.join(tmp, "donnees")
        from obsia_ui import config, server

        jeton = "jeton-de-test"
        avant = empreinte(note)
        srv = server.construire_serveur(config.charger())
        base = f"http://127.0.0.1:{srv.server_address[1]}"
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        time.sleep(0.2)
        try:
            debut = time.monotonic()
            statut, corps = requete(url_recherche(base, q="circulateur"), jeton)
            duree = time.monotonic() - debut
            verifier("GET /coffre/recherche trouve le bon fichier",
                     statut == 200 and [x["chemin"] for x in corps.get("resultats", [])]
                     == ["0-SAVOIRS/pompe à chaleur.md"], f"{statut} {corps!r}")
            verifier("la réponse vient en moins de 2 s", duree < 2, f"{duree:.2f} s")
            verifier("aucun chemin absolu ne fuit", tmp not in json.dumps(corps), json.dumps(corps))

            statut, corps = requete(url_recherche(base, q="circulateur", chemin="../../etc/passwd"), jeton)
            verifier("../../etc/passwd reçoit un refus nommé",
                     statut == 403 and corps.get("code") == "hors_coffre" and "passwd" in corps.get("erreur", ""),
                     f"{statut} {corps!r}")
            for q, quoi in (("", "vide"), ("a", "d'un caractère")):
                statut, corps = requete(url_recherche(base, q=q), jeton)
                verifier(f"une requête {quoi} reçoit 400 nommé",
                         statut == 400 and corps.get("code") == "requete_trop_courte", f"{statut} {corps!r}")
            statut, corps = requete(base + "/coffre/recherche", jeton)
            verifier("sans q : 400 nommé", statut == 400 and corps.get("code") == "requete_trop_courte", f"{statut} {corps!r}")
            statut, corps = requete(url_recherche(base, q="circulateur", limite="beaucoup"), jeton)
            verifier("une limite qui n'est pas un nombre : 400 nommé",
                     statut == 400 and corps.get("code") == "limite_invalide", f"{statut} {corps!r}")
            statut, corps = requete(url_recherche(base, q="circulateur", limite="1000000"), jeton)
            verifier("une limite démesurée : 400 nommé, pas 8 Mo de réponse",
                     statut == 400 and corps.get("code") == "limite_invalide", f"{statut} {corps!r}")
            statut, corps = requete(url_recherche(base, q="circulateur", chemin="absent"), jeton)
            verifier("un sous-dossier absent : 404 nommé",
                     statut == 404 and corps.get("code") == "absent", f"{statut} {corps!r}")
            statut, corps = requete(url_recherche(base, q="circulateur", chemin="0-SAVOIRS/pompe à chaleur.md"), jeton)
            verifier("un fichier passé comme sous-dossier : 400 nommé",
                     statut == 400 and corps.get("code") == "pas_un_dossier", f"{statut} {corps!r}")
            statut, corps = requete(url_recherche(base, q="introuvable-xyz"), jeton)
            verifier("zéro résultat : 200, liste vide",
                     statut == 200 and corps == {"resultats": [], "total": 0, "tronque": False, "portee": ["md", "txt"]}, f"{statut} {corps!r}")

            ecart = racine + ".ecarte"
            os.rename(racine, ecart)
            try:
                statut, corps = requete(url_recherche(base, q="circulateur"), jeton)
            finally:
                os.rename(ecart, racine)
            verifier("coffre illisible : 503 avec la raison",
                     statut == 503 and corps.get("code") == "coffre_illisible" and corps.get("erreur"),
                     f"{statut} {corps!r}")
            verifier("rien ne s'écrit dans le coffre", empreinte(note) == avant)
        finally:
            srv.shutdown()
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    return 0


if __name__ == "__main__":
    issue = main()
    sys.exit(1 if ECHECS else (issue or 0))
