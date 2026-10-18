"""Phase 14 — les fichiers du coffre (US-37 ; critère 16).

Ce que cette suite doit prouver, et pas seulement affirmer :

  1. **Rien ne sort du coffre.** `..`, un chemin absolu, et surtout un lien
     symbolique qui pointe dehors. Le lien compte plus que les deux autres :
     c'est le seul cas qu'un contrôle textuel laisse passer, et c'est pour lui
     que la résolution vient avant le contrôle.
  2. **Rien ne modifie le coffre.** Empreinte sha256 et date de modification
     d'une note, relevées avant et après tous les appels HTTP ; aucune route
     d'écriture (un POST sur les routes de lecture est une route inconnue).
  3. **Ce qu'on ne sait pas lire est nommé.** Un binaire n'est pas du vide, un
     fichier trop gros n'est pas tronqué en silence, un dossier demandé comme
     fichier n'est pas « absent ».
  4. **Aucun chemin absolu ne fuit** dans une réponse : la page ne doit jamais
     apprendre où le coffre est monté sur la machine.
  5. **La page ouvre, montre et copie** — et quand elle ne peut pas copier,
     elle le dit au lieu de prétendre avoir copié.

Usage : python3 tests/test_phase14_coffre.py
"""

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

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ICI = os.path.dirname(os.path.abspath(__file__))
PAGE = os.path.join(RACINE, "obsia_ui", "static", "app.html")

AGENT_MD = """---
name: assistant
description: Un agent de test.
---

# Assistant
"""

NOTE = "Une note.\n\nDeuxième paragraphe, avec des accents : éàü.\n"

ECHECS = []


def verifier(nom, condition, detail=""):
    marque = "OK " if condition else "ÉCHEC"
    print(f"[{marque}] {nom}" + (f" — {detail}" if detail else ""))
    if not condition:
        ECHECS.append(nom)
    return condition


def preciser(condition, detail):
    """Le détail ne s'affiche que si la vérification échoue."""
    return "" if condition else detail


def ecrire(chemin, contenu, mode="w"):
    os.makedirs(os.path.dirname(chemin), exist_ok=True)
    with open(chemin, mode, **({} if "b" in mode else {"encoding": "utf-8"})) as f:
        f.write(contenu)
    return chemin


def empreinte(chemin):
    with open(chemin, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


def requete(methode, url, jeton, corps=None, entetes=None):
    """Rend (statut, corps décodé ou texte, entêtes)."""
    donnees = None
    entetes = dict(entetes or {})
    entetes["Authorization"] = f"Bearer {jeton}"
    if corps is not None:
        donnees = json.dumps(corps).encode()
        entetes["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=donnees, method=methode, headers=entetes)
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            brut = r.read().decode()
            statut = r.status
    except urllib.error.HTTPError as exc:
        brut = exc.read().decode()
        statut = exc.code
    try:
        return statut, json.loads(brut)
    except ValueError:
        return statut, brut


def url_coffre(base, chemin, fichier=False):
    route = "/coffre/fichier" if fichier else "/coffre"
    return base + route + "?chemin=" + urllib.parse.quote(chemin, safe="")


def main():
    from obsia_ui import coffre

    dossier = tempfile.mkdtemp(prefix="obsia-ui-phase14-")
    dehors = tempfile.mkdtemp(prefix="obsia-ui-dehors-")
    coffre_racine = os.path.join(dossier, "coffre")
    donnees = os.path.join(dossier, "donnees")
    os.makedirs(donnees)

    try:
        # --- un coffre en miniature, avec tout ce qu'un chemin peut tenter ----
        ecrire(os.path.join(coffre_racine, "OBSIA", "IA", "agents", "assistant.md"), AGENT_MD)
        note = ecrire(os.path.join(coffre_racine, "0-SAVOIRS", "note.md"), NOTE)
        ecrire(os.path.join(coffre_racine, "0-SAVOIRS", "sous", "dedans.txt"), "dedans\n")
        ecrire(os.path.join(coffre_racine, "0-SAVOIRS", "note avec espace.md"), "espace\n")
        ecrire(os.path.join(coffre_racine, "0-SAVOIRS", "vide.txt"), "")
        ecrire(os.path.join(coffre_racine, "binaire.bin"), b"\xff\xfe\x00\x01\x80", mode="wb")
        ecrire(os.path.join(coffre_racine, "a.md"), "a\n")
        ecrire(os.path.join(coffre_racine, "B.md"), "B\n")
        ecrire(os.path.join(coffre_racine, "note\u00ab cit\u00e9e \u00bb.md"), "guillemets\n")
        ecrire(os.path.join(coffre_racine, ".git", "config"), "[core]\n")
        ecrire(os.path.join(coffre_racine, ".obsidian", "app.json"), "{}\n")
        os.makedirs(os.path.join(coffre_racine, "Vide"))
        os.makedirs(os.path.join(coffre_racine, "C"))
        os.makedirs(os.path.join(coffre_racine, "d"))
        ecrire(os.path.join(coffre_racine, "gros.txt"), "a" * (coffre.TAILLE_MAX + 1))
        secret = ecrire(os.path.join(dehors, "secret.txt"), "secret\n")
        os.symlink(secret, os.path.join(coffre_racine, "lien-dehors"))
        os.symlink(note, os.path.join(coffre_racine, "lien-dedans"))
        os.symlink(os.path.join(coffre_racine, "0-SAVOIRS"), os.path.join(coffre_racine, "lien-dossier"))
        os.symlink(os.path.join(coffre_racine, "disparu.txt"), os.path.join(coffre_racine, "lien-casse"))
        # Un dossier **voisin** dont le nom commence par celui du coffre :
        # `/…/coffre-voleur` commence par `/…/coffre` sans être dedans. C'est le
        # faux positif du préfixe, celui que le séparateur de `_est_dedans` existe
        # pour refuser — sans lui, un voisin s'ouvrirait comme s'il était au coffre
        # (relecture de la PR #43, point (b)).
        voisin = coffre_racine + "-voleur"
        os.makedirs(voisin, exist_ok=True)
        ecrire(os.path.join(voisin, "secret.txt"), "secret du voisin\n")
        os.symlink(voisin, os.path.join(coffre_racine, "lien-voisin"))

        # --- 1. résoudre ------------------------------------------------------
        verifier(
            "la racine se résout sur elle-même, vide ou « . »",
            coffre.resoudre(coffre_racine, "") == os.path.realpath(coffre_racine)
            and coffre.resoudre(coffre_racine, ".") == os.path.realpath(coffre_racine),
            f"{coffre.resoudre(coffre_racine, '')!r}",
        )
        verifier(
            "un chemin qui reste dedans se résout, même avec des « .. » au milieu",
            coffre.resoudre(coffre_racine, "0-SAVOIRS/../OBSIA")
            == os.path.realpath(os.path.join(coffre_racine, "OBSIA")),
            "0-SAVOIRS/../OBSIA devrait être accepté",
        )

        refus = [
            ("../dehors", "un « .. » qui sort"),
            ("0-SAVOIRS/../../dehors", "un « .. » plus profond qui sort"),
            ("/etc/passwd", "un chemin absolu"),
            ("lien-dehors", "un lien symbolique qui pointe dehors"),
            ("lien-dehors/secret.txt", "un fichier derrière un lien qui sort"),
            ("lien-voisin/secret.txt", "un voisin dont le nom commence comme le coffre"),
        ]
        for chemin, quoi in refus:
            try:
                coffre.resoudre(coffre_racine, chemin)
                ok, message = False, "aucune exception"
            except coffre.HorsCoffre as exc:
                ok, message = True, str(exc)
            verifier(
                f"refusé avant toute lecture : {quoi}",
                ok,
                message,
            )

        verifier(
            "un lien qui reste dedans n'est pas refusé",
            coffre.resoudre(coffre_racine, "lien-dedans")
            == os.path.realpath(note),
            "lien-dedans devrait résoudre vers la note",
        )

        # --- 2. lister --------------------------------------------------------
        liste = coffre.lister(coffre_racine, "")
        noms = [e["nom"] for e in liste["entrees"]]
        verifier(
            "la liste de la racine ne contient ni les entrées en point ni le lien qui sort",
            ".git" not in noms and ".obsidian" not in noms and "lien-dehors" not in noms
            and "lien-voisin" not in noms,
            f"noms : {noms}",
        )
        verifier(
            "les dossiers viennent avant les fichiers",
            [e["type"] for e in liste["entrees"]]
            == ["dossier"] * 6 + ["fichier"] * 7,
            f"types : {[e['type'] for e in liste['entrees']]}",
        )
        verifier(
            "et chaque groupe est trié par nom, sans que la casse décide",
            noms
            == [
                "0-SAVOIRS",
                "C",
                "d",
                "lien-dossier",
                "OBSIA",
                "Vide",
                "a.md",
                "B.md",
                "binaire.bin",
                "gros.txt",
                "lien-casse",
                "lien-dedans",
                "note« citée ».md",
            ],
            f"noms : {noms}",
        )
        verifier(
            "le chemin rendu est relatif au coffre, jamais le chemin de la machine",
            all(not e["chemin"].startswith("/") for e in liste["entrees"])
            and liste["chemin"] == "",
            f"chemin du dossier : {liste['chemin']!r}",
        )
        verifier(
            "la racine n'a pas de parent : on ne remontera pas hors du coffre",
            liste["parent"] is None,
            f"parent : {liste['parent']!r}",
        )
        fichier_b = next(e for e in liste["entrees"] if e["nom"] == "B.md")
        dossier_vide = next(e for e in liste["entrees"] if e["nom"] == "Vide")
        verifier(
            "un fichier porte sa taille, un dossier n'en a pas",
            fichier_b["octets"] == 2 and dossier_vide["octets"] is None,
            f"B.md : {fichier_b['octets']!r}, Vide : {dossier_vide['octets']!r}",
        )

        sous = coffre.lister(coffre_racine, "0-SAVOIRS")
        verifier(
            "un sous-dossier connaît son parent, et le nomme",
            sous["chemin"] == "0-SAVOIRS" and sous["parent"] == "",
            f"chemin {sous['chemin']!r}, parent {sous['parent']!r}",
        )
        ok, message = _refus(coffre.lister, coffre_racine, "binaire.bin", coffre.PasUnDossier, "dossier")
        verifier("un fichier passé à la liste est refusé en disant quoi faire", ok, message)
        ok, message = _refus(coffre.lister, coffre_racine, "absent", coffre.Absent, "absent")
        verifier("un chemin absent est nommé absent, pas « vide »", ok, message)
        casse, message_casse = _refus(coffre.lire, coffre_racine, "lien-casse", coffre.Absent, "absent")
        verifier(
            "un lien cassé est listé — il existe — et son ouverture dira qu'il est absent",
            "lien-casse" in noms and casse,
            message_casse,
        )

        # --- 3. lire ----------------------------------------------------------
        lu = coffre.lire(coffre_racine, "0-SAVOIRS/note.md")
        verifier(
            "ouvrir une note rend son texte exact, octet pour octet",
            lu["texte"] == NOTE and lu["octets"] == len(NOTE.encode()),
            f"texte {lu['texte']!r}, octets {lu['octets']}",
        )
        verifier(
            "un nom qui contient un guillemet s'ouvre comme un autre",
            coffre.lire(coffre_racine, "note\u00ab cit\u00e9e \u00bb.md")["texte"] == "guillemets\n",
            "note « citée » illisible",
        )
        verifier(
            "un fichier vide ne rend pas d'erreur : il rend zéro octet",
            coffre.lire(coffre_racine, "0-SAVOIRS/vide.txt") == {
                "chemin": "0-SAVOIRS/vide.txt",
                "texte": "",
                "octets": 0,
            },
            f"{coffre.lire(coffre_racine, '0-SAVOIRS/vide.txt')!r}",
        )
        ok, message = _refus(coffre.lire, coffre_racine, "binaire.bin", coffre.PasDuTexte, "binaire.bin")
        verifier("un binaire est refusé en le nommant, pas rendu en octets bruts", ok, message)
        ok, message = _refus(coffre.lire, coffre_racine, "gros.txt", coffre.TropGros, str(coffre.TAILLE_MAX))
        verifier("un fichier trop gros est refusé en disant sa taille et le plafond", ok, message)
        # Le plafond ne doit pas dépendre de ce que la taille disait **avant** la
        # lecture. Si le module demande la taille puis lit tout, un fichier qui
        # grossit entre les deux passe le refus et part en entier : la promesse
        # « 2 Mio » serait alors rompue sans refus nommé. On simule exactement
        # cette course — la taille annoncée est minuscule, le contenu est énorme —
        # et le refus doit tomber quand même (relecture de la PR #43, point (a)).
        taille_honnete = os.path.getsize

        def taille_qui_ment(chemin):
            if os.path.basename(str(chemin)) == "gros.txt":
                return 1  # « il mesure un octet », dit le système au premier regard
            return taille_honnete(chemin)

        os.path.getsize = taille_qui_ment
        try:
            ok, message = _refus(
                coffre.lire, coffre_racine, "gros.txt", coffre.TropGros, str(coffre.TAILLE_MAX)
            )
        finally:
            os.path.getsize = taille_honnete
        verifier(
            "le plafond tient même si la taille vue avant la lecture était fausse",
            ok,
            message,
        )
        ok, message = _refus(coffre.lire, coffre_racine, "0-SAVOIRS", coffre.PasUnFichier, "fichier")
        verifier("un dossier passé à la lecture est refusé en disant quoi faire", ok, message)
        ok, message = _refus(coffre.lire, coffre_racine, "0-SAVOIRS/absent.md", coffre.Absent, "absent")
        verifier("le mensonge de trop : un fichier absent n'est pas un fichier illisible", ok, message)

        # --- 4. le serveur HTTP ----------------------------------------------
        os.environ["OBSIA_UI_TOKEN"] = "jeton-de-test"
        os.environ["OBSIA_VAULT_PATH"] = coffre_racine
        os.environ["OBSIA_UI_HOST"] = "127.0.0.1"
        os.environ["OBSIA_UI_PORT"] = "0"
        os.environ["OBSIA_UI_DATA"] = donnees

        from obsia_ui import config, server

        jeton = "jeton-de-test"
        srv = server.construire_serveur(config.charger())
        base = f"http://127.0.0.1:{srv.server_address[1]}"
        fil_serveur = threading.Thread(target=srv.serve_forever, daemon=True)
        fil_serveur.start()
        time.sleep(0.2)

        avant_hash = empreinte(note)
        avant_mtime = os.stat(note).st_mtime_ns
        avant_donnees = sorted(os.listdir(donnees))

        statut, corps = requete("GET", base + "/coffre", jeton)
        verifier(
            "GET /coffre rend la racine du coffre",
            statut == 200 and corps.get("chemin") == "" and corps.get("parent") is None
            and any(e["nom"] == "0-SAVOIRS" for e in corps.get("entrees", [])),
            f"statut {statut}, corps {corps!r}",
        )

        statut, corps = requete("GET", url_coffre(base, "0-SAVOIRS"), jeton)
        verifier(
            "GET /coffre?chemin=… rend un sous-dossier et son parent",
            statut == 200 and corps.get("chemin") == "0-SAVOIRS" and corps.get("parent") == "",
            f"statut {statut}, corps {corps!r}",
        )

        statut, corps = requete("GET", url_coffre(base, "0-SAVOIRS/sous"), jeton)
        verifier(
            "une barre oblique encodée dans la requête est comprise",
            statut == 200 and [e["nom"] for e in corps.get("entrees", [])] == ["dedans.txt"],
            f"statut {statut}, corps {corps!r}",
        )

        for chemin, quoi, attendu in [
            ("../dehors", "un « .. »", 403),
            ("lien-dehors", "un lien qui sort", 403),
            ("absent", "un chemin absent", 404),
        ]:
            statut, corps = requete("GET", url_coffre(base, chemin), jeton)
            message = corps.get("erreur", "") if isinstance(corps, dict) else str(corps)
            verifier(
                f"la route de liste refuse {quoi}",
                statut == attendu and chemin.split("/")[-1] in message,
                f"statut {statut}, message {message!r}",
            )

        statut, corps = requete("GET", base + "/coffre?chemin=", jeton)
        verifier(
            "un paramètre vide veut dire la racine, pas « chemin inconnu »",
            statut == 200 and corps.get("chemin") == "",
            f"statut {statut}, corps {corps!r}",
        )

        statut, corps = requete("GET", url_coffre(base, "0-SAVOIRS/note.md"), jeton)
        verifier(
            "un fichier demandé à la liste est refusé en disant qu'il faut l'ouvrir",
            statut == 400 and "fichier" in corps.get("erreur", "").lower(),
            f"statut {statut}, corps {corps!r}",
        )

        statut, corps = requete("GET", url_coffre(base, "0-SAVOIRS/note.md", fichier=True), jeton)
        verifier(
            "GET /coffre/fichier rend le texte exact et son nombre d'octets",
            statut == 200 and corps.get("texte") == NOTE
            and corps.get("octets") == len(NOTE.encode()),
            f"statut {statut}, corps {corps!r}",
        )

        statut, corps = requete("GET", url_coffre(base, "0-SAVOIRS", fichier=True), jeton)
        verifier(
            "un dossier demandé à l'ouverture est refusé en disant qu'il faut l'ouvrir comme dossier",
            statut == 400 and "dossier" in corps.get("erreur", "").lower(),
            f"statut {statut}, corps {corps!r}",
        )

        for chemin, attendu, quoi in [
            ("binaire.bin", "texte", "un binaire"),
            ("gros.txt", "trop gros", "un fichier trop gros"),
            ("../dehors", None, "un « .. »"),
            ("lien-dehors", None, "un lien qui sort"),
        ]:
            statut, corps = requete("GET", url_coffre(base, chemin, fichier=True), jeton)
            message = corps.get("erreur", "") if isinstance(corps, dict) else str(corps)
            ok = statut in (400, 403) and (attendu is None or attendu in message.lower())
            verifier(
                f"la route d'ouverture refuse {quoi}",
                ok,
                f"statut {statut}, message {message!r}",
            )

        # aucune route n'écrit : ce sont des routes inconnues
        for methode, route in [
            ("POST", "/coffre"),
            ("POST", "/coffre/fichier"),
            ("PUT", "/coffre/fichier?chemin=0-SAVOIRS/note.md"),
            ("DELETE", "/coffre/fichier?chemin=0-SAVOIRS/note.md"),
        ]:
            statut, corps = requete(methode, base + route, jeton, {} if methode == "POST" else None)
            verifier(
                f"{methode} {route.split('?')[0]} n'existe pas — aucune écriture n'est offerte",
                statut in (404, 405, 501),
                f"statut {statut}",
            )

        intacte = empreinte(note) == avant_hash and os.stat(note).st_mtime_ns == avant_mtime
        verifier(
            "la note est intacte après tout ça : même empreinte, même date, même taille",
            intacte,
            preciser(intacte, "la note a changé pendant la lecture"),
        )
        verifier(
            "parcourir le coffre n'écrit rien dans le dossier de données",
            sorted(os.listdir(donnees)) == avant_donnees,
            f"données : {sorted(os.listdir(donnees))}",
        )

        # aucun chemin absolu dans les réponses, y compris les refus
        fuites = []
        for chemin in ("../dehors", "lien-dehors", "absent", "binaire.bin"):
            for fichier in (False, True):
                statut, corps = requete("GET", url_coffre(base, chemin, fichier=fichier), jeton)
                texte = json.dumps(corps, ensure_ascii=False)
                if coffre_racine in texte or os.path.realpath(coffre_racine) in texte:
                    fuites.append((chemin, texte))
        verifier(
            "aucune réponse ne révèle le chemin du coffre sur la machine",
            not fuites,
            f"fuites : {fuites[:2]}",
        )

        # On ferme pour de bon : un fil de serveur encore vivant continue de
        # tracer, et la mesure de couverture lit alors un dictionnaire qui bouge
        # sous elle (`RuntimeError: dictionary changed size during iteration`),
        # constaté une fois sur la mesure du plancher. `shutdown` arrête la
        # boucle, `server_close` rend le port, `join` attend que le fil meure.
        srv.shutdown()
        srv.server_close()
        fil_serveur.join(timeout=5)
        vivant = fil_serveur.is_alive()
        verifier("le serveur de la suite est arrêté, pas seulement muet",
                 not vivant,
                 preciser(not vivant,
                          "le fil du serveur tourne encore : il fausserait la mesure de couverture"))

        # --- 5. la page -------------------------------------------------------
        with open(PAGE, encoding="utf-8") as f:
            page = f.read()

        a_bouton = 'id="bouton-fichiers"' in page and 'id="fichiers"' in page
        verifier("la page a un bouton et un panneau pour les fichiers du coffre", a_bouton,
                 preciser(a_bouton, "bouton-fichiers ou panneau #fichiers absent"))
        mode_simple = (
            'body[data-mode="simple"] #bouton-fichiers' in page
            and 'body[data-mode="simple"] #fichiers' in page
        )
        verifier("le mode simple masque le bouton et le panneau, comme le cadrage le demande",
                 mode_simple, preciser(mode_simple, "règles de mode simple absentes"))
        # La règle du mode doit battre le `display: block` que le script pose **en
        # ligne** sur le panneau : une déclaration en ligne gagne sur la feuille de
        # style. Sans `!important`, le panneau restait visible en mode simple dès
        # qu'il avait été ouvert — constaté dans le navigateur (carnet, phase 14).
        # On lit la déclaration qui suit le sélecteur, pas le fichier entier : un
        # `!important` posé ailleurs ne compte pas.
        # Les deux panneaux d'atelier, pas seulement le nouveau : le défaut était
        # le même sur celui de la phase 13, il a été corrigé dans le même geste.
        perdues = []
        for selecteur in ('body[data-mode="simple"] #fichiers',
                          'body[data-mode="simple"] #mcp'):
            position = page.find(selecteur)
            declaration = page[position:position + 120] if position >= 0 else ""
            if "!important" not in declaration:
                perdues.append(selecteur)
        verifier("la règle du mode simple l'emporte sur le style posé en ligne par le script",
                 not perdues, preciser(not perdues, f"règles sans !important : {perdues}"))
        lit = '"/coffre?chemin="' in page and '"/coffre/fichier?chemin="' in page
        verifier("la page appelle les deux routes de lecture, et elles seules", lit,
                 preciser(lit, "appels de lecture absents"))
        ecrit = (
            'appel("POST", "/coffre' in page
            or 'appel("PUT", "/coffre' in page
            or 'appel("DELETE", "/coffre' in page
        )
        verifier("la page ne poste jamais sur les routes du coffre", not ecrit,
                 preciser(not ecrit, "un appel d'écriture traîne dans la page"))
        echappe = 'data-chemin="${attribut(' in page
        verifier("le chemin entre dans un attribut par l'échappement d'attribut, pas par celui du texte",
                 echappe, preciser(echappe, "data-chemin n'utilise pas attribut()"))
        garde = "typeof navigator" in page and "navigator.clipboard" in page
        verifier("la copie ne se lance pas à l'aveugle : l'API est testée avant d'être appelée",
                 garde, preciser(garde, "aucune garde autour de navigator.clipboard"))
        # Le second moyen compte autant que le premier : l'interface se sert en
        # HTTP sur le réseau local, où `navigator.clipboard` n'existe pas. Ce
        # contrôle veille à ce que le chemin de secours ne disparaisse pas en
        # silence ; que le navigateur l'exécute vraiment se voit dans Chromium
        # (carnet, phase 14), pas ici — le DOM simulé n'a pas d'arbre à
        # sélectionner.
        secours = 'document.execCommand("copy")' in page and "selectNodeContents" in page
        verifier("la page essaie un second moyen de copie avant de dire qu'elle ne peut pas copier",
                 secours, preciser(secours, "aucun chemin de copie hors de navigator.clipboard"))

        # --- la page, rejouée dans un DOM simulé ------------------------------
        # Les vérifications ci-dessus lisent le texte de la page ; elles ne
        # prouvent pas que le panneau se remplit. Ce scénario, lui, clique et lit.
        import subprocess

        node = shutil.which("node")
        if node is None:
            # Pas de saut silencieux : sans node, la page n'est pas rejouée, et le
            # dire vaut mieux que de laisser croire que le geste a été éprouvé.
            verifier(
                "la page est rejouée (node présent)",
                False,
                "node introuvable : le scénario « fichiers du coffre » n'a pas pu être rejoué",
            )
        else:
            sortie = subprocess.run(
                [node, os.path.join(ICI, "harnais_page.mjs"), PAGE],
                capture_output=True,
                text=True,
                timeout=180,
            )
            brut = sortie.stdout
            debut = brut.find("{")
            rapport = json.loads(brut[debut:]) if debut >= 0 else {}
            du_scenario = [
                v for v in rapport.get("verifications", []) if v.get("scenario") == "fichiers du coffre"
            ]
            verifier(
                "le harnais rejoue le scénario « fichiers du coffre »",
                len(du_scenario) >= 6,
                preciser(len(du_scenario) >= 6, f"{len(du_scenario)} vérification(s) trouvée(s)"),
            )
            tombees = [v["nom"] for v in du_scenario if not v.get("ok")]
            verifier(
                "le panneau des fichiers tient ses promesses, rejoué dans la page",
                not tombees,
                preciser(not tombees, " ; ".join(tombees)),
            )
    finally:
        shutil.rmtree(dossier, ignore_errors=True)
        shutil.rmtree(dehors, ignore_errors=True)
        shutil.rmtree(coffre_racine + "-voleur", ignore_errors=True)

    if ECHECS:
        print(f"\nÉCHECS ({len(ECHECS)}) : " + " ; ".join(ECHECS))
        return 1
    print("\nPhase 14 : tout passe.")
    return 0


def _refus(fonction, racine, chemin, exception, mot):
    """(vrai, message) si `fonction` lève `exception` en nommant le chemin."""
    try:
        fonction(racine, chemin)
    except exception as exc:
        return mot.lower() in str(exc).lower(), str(exc)
    except Exception as exc:  # noqa: BLE001 — une autre exception est un échec, et son texte nous dit laquelle
        return False, f"{type(exc).__name__} : {exc}"
    return False, "aucune exception"


if __name__ == "__main__":
    raise SystemExit(main())
