"""Phase 15 — les routes du terminal (US-16), vues de l'extérieur.

Ce que cette suite prouve, et qui n'est pas dans la suite du module :

  1. **Le terminal est derrière le jeton**, comme le reste : sans jeton, rien.
  2. **Un seul terminal** : ouvrir deux fois rend le même, et le second appel
     dit qu'il n'a rien créé. Une page rechargée ne laisse pas un shell de plus.
  3. **L'aller-retour marche** : on ouvre, on frappe en base64 par POST, on lit
     la sortie par le flux SSE — et ce qu'on a tapé revient.
  4. **Chaque refus est nommé** : frappe illisible, frappe vide, frappe trop
     longue, curseur illisible, taille hors de ce qu'un pty encode ou qui n'est
     pas un entier (un booléen n'en est pas un), pilotage sans terminal ouvert.
  5. **La fin est dite** : quand le shell sort, le flux rend un dernier
     événement avec `fin` et son code, au lieu de rester muet pour toujours.
  6. **Fermer ferme** : le shell est tué, le registre est vidé, et piloter
     ensuite rend 404 plutôt que de faire semblant. Fermer un terminal déjà
     mort réussit : c'est ce qu'on demande, et c'est ce que fait le bouton
     « Fermer » du tiroir après un `exit`.

Usage : python3 tests/test_terminal_routes.py
"""

import base64
import http.client
import json
import os
import shutil
import sys
import tempfile
import threading
import time

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

ECHECS = []


def verifier(nom, condition, detail=""):
    marque = "OK " if condition else "ÉCHEC"
    print(f"[{marque}] {nom}" + (f" — {detail}" if detail else ""))
    if not condition:
        ECHECS.append(nom)
    return condition


def preciser(condition, detail):
    return "" if condition else detail


def main():
    coffre = tempfile.mkdtemp(prefix="obsia-terminal-coffre-")
    donnees = tempfile.mkdtemp(prefix="obsia-terminal-donnees-")
    os.makedirs(os.path.join(coffre, "OBSIA", "IA", "agents"), exist_ok=True)
    with open(
        os.path.join(coffre, "OBSIA", "IA", "agents", "assistant.md"), "w", encoding="utf-8"
    ) as fichier:
        fichier.write("---\nname: assistant\ndescription: un agent pour la suite\nautorite: lecture\n---\n\nBonjour.\n")

    os.environ["OBSIA_UI_TOKEN"] = "jeton-terminal"
    os.environ["OBSIA_VAULT_PATH"] = coffre
    os.environ["OBSIA_UI_HOST"] = "127.0.0.1"
    os.environ["OBSIA_UI_PORT"] = "0"
    os.environ["OBSIA_UI_DATA"] = donnees
    # éteint par défaut depuis la phase 18 (US-47) : cette suite l'allume
    os.environ["OBSIA_UI_TERMINAL"] = "1"

    from obsia_ui import config, server

    jeton = "jeton-terminal"
    cfg = config.charger()
    srv = server.construire_serveur(cfg)
    port = srv.server_address[1]
    base = f"http://127.0.0.1:{port}"
    fil = threading.Thread(target=srv.serve_forever, daemon=True)
    fil.start()
    time.sleep(0.2)

    flux_ouverts = []

    def requete(methode, chemin, corps=None, avec_jeton=True):
        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
        donnees = json.dumps(corps).encode("utf-8") if corps is not None else None
        entetes = {"Content-Type": "application/json"} if donnees else {}
        # Jeton en en-tête : le flux refuse le jeton dans l'URL (2026-12-16).
        if avec_jeton:
            entetes["Authorization"] = f"Bearer {jeton}"
        conn.request(methode, chemin, body=donnees, headers=entetes)
        reponse = conn.getresponse()
        brut = reponse.read()
        conn.close()
        try:
            charge = json.loads(brut.decode("utf-8")) if brut else {}
        except json.JSONDecodeError:
            charge = {"_brut": brut.decode("utf-8", "replace")}
        return reponse.status, charge

    def ouvrir_flux(depuis=0):
        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
        conn.request("GET", f"/terminal/sortie?depuis={depuis}", headers={"Authorization": f"Bearer {jeton}"})
        reponse = conn.getresponse()
        flux_ouverts.append((conn, reponse))
        return reponse

    def lire_evenement(reponse):
        while True:
            try:
                ligne = reponse.fp.readline()
            except TimeoutError:
                # Un flux qui se tait n'est pas une exception à laisser remonter :
                # c'est la même chose qu'un flux refermé, et c'est à une
                # vérification nommée de le dire. Vu en mutant le serveur pour
                # qu'il n'annonce plus la fin : la suite tombait par une trace
                # au lieu de nommer ce qui manquait.
                return None
            if not ligne:
                return None
            if ligne.startswith(b"data: "):
                return json.loads(ligne[6:].decode("utf-8"))

    def lire_jusqua(reponse, attendu, delai=10.0):
        """Lit les événements jusqu'à voir `attendu` dans la sortie décodée."""
        fin = time.time() + delai
        texte = ""
        dernier = None
        while time.time() < fin:
            evenement = lire_evenement(reponse)
            if evenement is None:
                return texte, dernier
            dernier = evenement
            if evenement.get("octets"):
                texte += base64.b64decode(evenement["octets"]).decode("utf-8", "replace")
            if attendu in texte:
                return texte, dernier
        return texte, dernier

    try:
        # -- 1. le jeton d'abord ------------------------------------------
        statut, _ = requete("GET", "/terminal", avec_jeton=False)
        verifier(
            "sans jeton, le terminal ne répond pas",
            statut in (401, 403),
            preciser(statut in (401, 403), f"statut {statut} sans jeton"),
        )

        statut, etat = requete("GET", "/terminal")
        verifier(
            "avant toute ouverture, l'état dit qu'il n'y a rien d'ouvert",
            statut == 200 and etat.get("ouvert") is False and etat.get("curseur") == 0,
            preciser(statut == 200, f"statut {statut}, état {etat}"),
        )

        # -- 2. un seul terminal ------------------------------------------
        statut, premier = requete("POST", "/terminal")
        verifier(
            "ouvrir le terminal rend 201 et dit qu'il est nouveau",
            statut == 201 and premier.get("nouveau") is True and premier.get("ouvert") is True,
            preciser(statut == 201, f"statut {statut}, corps {premier}"),
        )
        statut, second = requete("POST", "/terminal")
        verifier(
            "ouvrir deux fois rend le même terminal, et le dit",
            statut == 200 and second.get("nouveau") is False,
            preciser(statut == 200 and second.get("nouveau") is False, f"statut {statut}, corps {second}"),
        )

        # -- 3. l'aller-retour --------------------------------------------
        flux = ouvrir_flux(second.get("curseur", 0))
        verifier(
            "le flux de sortie s'ouvre en event-stream",
            flux.status == 200 and "text/event-stream" in (flux.getheader("Content-Type") or ""),
            preciser(flux.status == 200, f"statut {flux.status}, type {flux.getheader('Content-Type')!r}"),
        )

        frappe = base64.b64encode(b"echo coucou-du-terminal\n").decode("ascii")
        statut, envoi = requete("POST", "/terminal/frappe", {"octets": frappe})
        verifier(
            "une frappe en base64 est acceptée et comptée",
            statut == 200 and envoi.get("ecrit") == len("echo coucou-du-terminal\n"),
            preciser(statut == 200, f"statut {statut}, corps {envoi}"),
        )

        texte, _ = lire_jusqua(flux, "coucou-du-terminal")
        verifier(
            "ce qu'on a tapé revient par le flux",
            "coucou-du-terminal" in texte,
            preciser("coucou-du-terminal" in texte, f"lu : {texte[-160:]!r}"),
        )

        # -- 4. chaque refus est nommé ------------------------------------
        statut, refus = requete("POST", "/terminal/frappe", {"octets": "pas du base64 !!"})
        verifier(
            "une frappe illisible est refusée en nommant base64",
            statut == 400 and "base64" in refus.get("erreur", ""),
            preciser(statut == 400, f"statut {statut}, corps {refus}"),
        )

        statut, refus = requete("POST", "/terminal/frappe", {"octets": ""})
        verifier(
            "une frappe vide est refusée, pas ignorée",
            statut == 400 and "vide" in refus.get("erreur", ""),
            preciser(statut == 400, f"statut {statut}, corps {refus}"),
        )

        trop = base64.b64encode(b"x" * (server.FRAPPE_MAX + 1)).decode("ascii")
        statut, refus = requete("POST", "/terminal/frappe", {"octets": trop})
        verifier(
            "une frappe plus longue que la borne est refusée en donnant la borne",
            statut == 400 and str(server.FRAPPE_MAX) in refus.get("erreur", ""),
            preciser(statut == 400, f"statut {statut}, corps {refus}"),
        )

        statut, refus = requete("POST", "/terminal/frappe", {})
        verifier(
            "une frappe sans octets est refusée en disant ce qu'on attend",
            statut == 400 and "octets" in refus.get("erreur", ""),
            preciser(statut == 400, f"statut {statut}, corps {refus}"),
        )

        # -- 5. la taille -------------------------------------------------
        statut, refus = requete("POST", "/terminal/taille", {"lignes": "trente", "colonnes": 80})
        verifier(
            "une taille qui n'est pas deux entiers est refusée",
            statut == 400 and "entiers" in refus.get("erreur", ""),
            preciser(statut == 400, f"statut {statut}, corps {refus}"),
        )
        # La taille voyage dans un `struct.pack("HHHH", …)` : deux entiers non
        # signés de 16 bits. Au-delà, le pack lève et la route rendrait 500 au
        # lieu de nommer ce qu'elle refuse. Une borne écrite est donc due ici.
        statut, refus = requete("POST", "/terminal/taille", {"lignes": 70000, "colonnes": 80})
        verifier(
            "une taille plus grande que ce qu'un pty encode est refusée en donnant la borne",
            statut == 400 and str(server.terminal.TAILLE_MAX) in refus.get("erreur", ""),
            preciser(statut == 400, f"statut {statut}, corps {refus}"),
        )
        statut, refus = requete("POST", "/terminal/taille", {"lignes": 0, "colonnes": 80})
        verifier(
            "une taille nulle est refusée, pas rabattue en silence",
            statut == 400 and "de 1 à" in refus.get("erreur", ""),
            preciser(statut == 400, f"statut {statut}, corps {refus}"),
        )
        statut, refus = requete("POST", "/terminal/taille", {"lignes": True, "colonnes": 80})
        verifier(
            "un booléen n'est pas un entier pour une taille",
            statut == 400 and "entiers" in refus.get("erreur", ""),
            preciser(statut == 400, f"statut {statut}, corps {refus}"),
        )

        statut, taille = requete("POST", "/terminal/taille", {"lignes": 33, "colonnes": 101})
        verifier(
            "une taille valide est appliquée",
            statut == 200 and taille.get("lignes") == 33 and taille.get("colonnes") == 101,
            preciser(statut == 200, f"statut {statut}, corps {taille}"),
        )
        requete(
            "POST",
            "/terminal/frappe",
            {"octets": base64.b64encode(b"stty size\n").decode("ascii")},
        )
        texte, _ = lire_jusqua(flux, "33 101")
        verifier(
            "le shell a bien reçu la taille annoncée par la route",
            "33 101" in texte,
            preciser("33 101" in texte, f"lu : {texte[-120:]!r}"),
        )

        statut, refus = requete("GET", "/terminal/sortie?depuis=abc")
        verifier(
            "un curseur illisible est refusé en disant ce qu'on a lu",
            statut == 400 and "abc" in refus.get("erreur", ""),
            preciser(statut == 400, f"statut {statut}, corps {refus}"),
        )

        # -- 6. la fin est dite -------------------------------------------
        requete("POST", "/terminal/frappe", {"octets": base64.b64encode(b"exit 4\n").decode("ascii")})
        fini = None
        for _ in range(200):
            evenement = lire_evenement(flux)
            if evenement is None:
                break
            fini = evenement
            if evenement.get("fin"):
                break
        verifier(
            "le flux dit la fin, avec le code du shell",
            fini is not None and fini.get("fin") is True and fini.get("code") == 4,
            preciser(fini is not None and fini.get("fin") is True, f"dernier événement : {fini}"),
        )

        statut, etat = requete("GET", "/terminal")
        verifier(
            "après la mort du shell, l'état ne prétend pas qu'il est ouvert",
            statut == 200 and etat.get("ouvert") is False,
            preciser(etat.get("ouvert") is False, f"état {etat}"),
        )

        statut, refus = requete(
            "POST", "/terminal/frappe", {"octets": base64.b64encode(b"ls\n").decode("ascii")}
        )
        verifier(
            "piloter un terminal mort rend 404 et le dit",
            statut == 404 and "aucun terminal" in refus.get("erreur", ""),
            preciser(statut == 404, f"statut {statut}, corps {refus}"),
        )

        # Fermer un terminal déjà mort n'est pas une erreur : le shell est mort,
        # c'est exactement ce qu'on demande. Le 404 est pour un registre vide,
        # pas pour un mort qui traîne encore. Sans quoi, après un `exit`, le
        # bouton « Fermer » du tiroir ne ferme plus rien.
        statut, ferme = requete("POST", "/terminal/fermeture")
        verifier(
            "fermer un terminal mort le vide au lieu de refuser",
            statut == 200 and ferme.get("ferme") is True,
            preciser(statut == 200, f"statut {statut}, corps {ferme}"),
        )

        # -- 7. fermer ferme ----------------------------------------------
        statut, ouvert = requete("POST", "/terminal")
        verifier(
            "un terminal mort est remplacé à la demande",
            statut == 201 and ouvert.get("nouveau") is True,
            preciser(statut == 201, f"statut {statut}, corps {ouvert}"),
        )
        statut, ferme = requete("POST", "/terminal/fermeture")
        verifier(
            "fermer dit qu'il a fermé",
            statut == 200 and ferme.get("ferme") is True,
            preciser(statut == 200, f"statut {statut}, corps {ferme}"),
        )
        statut, ferme = requete("POST", "/terminal/fermeture")
        verifier(
            "fermer deux fois ne prétend pas avoir fermé deux fois",
            statut == 404,
            preciser(statut == 404, f"statut {statut} : piloter sans terminal ouvert devrait rendre 404"),
        )

        statut, etat = requete("GET", "/terminal")
        verifier(
            "après fermeture, plus rien n'est ouvert",
            statut == 200 and etat.get("ouvert") is False,
            preciser(etat.get("ouvert") is False, f"état {etat}"),
        )

        # -- 8. pas de pty sur la machine ----------------------------------
        # Le registre avec un pty simulé absent : la route répond nommée
        # (501, JSON), pas une panne (500) ni une connexion coupée.
        def fabrique_sans_pty():
            raise server.terminal.TerminalIndisponible(
                "le terminal demande un pseudo-terminal (pty) : absent sous Windows")

        registre = srv.dependances.terminaux
        registre._fabrique = fabrique_sans_pty
        statut, refus = requete("POST", "/terminal")
        verifier(
            "pty absent : le terminal se refuse nommé (501), en JSON",
            statut == 501 and "pty" in (refus.get("erreur") or ""),
            preciser(statut == 501, f"statut {statut}, corps {refus}"),
        )
    finally:
        for conn, reponse in flux_ouverts:
            try:
                reponse.close()
                conn.close()
            except Exception:  # noqa: BLE001 - fermer un flux déjà mort n'est pas un échec
                pass
        # Le terminal de la suite doit être tué, pas laissé à tourner sur la machine.
        try:
            requete("POST", "/terminal/fermeture")
        except Exception:  # noqa: BLE001 - le serveur peut déjà être arrêté
            pass
        srv.shutdown()
        srv.server_close()
        fil.join(timeout=5)
        shutil.rmtree(coffre, ignore_errors=True)
        shutil.rmtree(donnees, ignore_errors=True)

    vivant = fil.is_alive()
    verifier(
        "le serveur de la suite est arrêté, pas seulement muet",
        not vivant,
        preciser(not vivant, "le serveur tourne encore après shutdown"),
    )

    if ECHECS:
        print(f"\nÉCHECS ({len(ECHECS)}) : " + " ; ".join(ECHECS))
        return 1
    print("\nToutes les vérifications passent.")
    return 0


if __name__ == "__main__":
    issue = main()
    # Un `return` tôt dans main() — un critère en échec avant le bilan — sortait
    # en code 0 alors qu'un [ÉCHEC] était affiché : la CI croyait la suite
    # verte. Le code de sortie suit donc la liste des échecs.
    sys.exit(1 if ECHECS else (issue or 0))
