#!/usr/bin/env python3
"""T4-2 — déposer une demande (`POST /demandes`), suivre la file.

Ce que cette suite doit prouver :

  1. **Une demande crée une session par le chemin de `POST /sessions`** et y
     poste le premier tour ; la réponse part **tout de suite** (< 2 s), sans
     attendre la fin du tour : `{"demande", "session", "etat": "lancee"}`.
  2. **Idempotence** : même instruction et même origine dans les 10 s → la
     même demande, aucune seconde session ; passé la fenêtre, ou d'une autre
     origine, une nouvelle.
  3. **Le niveau est plafonné côté serveur** : une demande d'origine `voix`
     part en `autonome` par défaut, et `dangereux` demandé donne `autonome` ;
     aucune demande, quelle que soit l'origine, ne dépasse `autonome`.
  4. **La file se lit** : `GET /demandes` et `GET /demandes/<id>` (état,
     dernier message, accord en attente) ; l'état se déduit de la session.
  5. **Les refus sont nommés** `{"erreur", "code"}` ; un refus de création
     de session garde son message et ne laisse **aucune** demande.
  6. **Rien ne s'écrit dans le coffre**, et la file survit à un redémarrage.

Usage : python3 tests/test_demandes.py
"""
from __future__ import annotations

import contextlib
import io
import json
import os
import shutil
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request

RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, RACINE)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import fake_openai  # noqa: E402

ECHECS = []
AGENT_MD = "---\nname: {nom}\ndescription: Un agent de test.\nread_only: false\n---\n\n# {nom}\n"


def verifier(nom, condition, detail=""):
    marque = "OK " if condition else "ÉCHEC"
    print(f"[{marque}] {nom}" + (f" — {detail}" if detail else ""))
    if not condition:
        ECHECS.append(nom)
    return condition


def appeler(methode, url, corps=None):
    donnees = json.dumps(corps).encode() if corps is not None else None
    req = urllib.request.Request(url, data=donnees, method=methode,
                                 headers={"Authorization": "Bearer j", "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            return r.status, json.loads(r.read().decode())
    except urllib.error.HTTPError as exc:
        return exc.code, json.loads(exc.read().decode())


def attendre(condition, delai=10.0):
    fin = time.monotonic() + delai
    while time.monotonic() < fin:
        valeur = condition()
        if valeur:
            return valeur
        time.sleep(0.05)
    return condition()


def tester_l_etat():
    """L'état d'une demande se déduit de sa session, sans rien stocker."""
    from obsia_ui import demandes
    from obsia_ui.session import Session, Tour

    def session(*tours):
        return Session(id="s", agent="assistant", fournisseur="openai_compat", modele="m", tours=list(tours))

    cas = [
        ("session disparue", None, "echouee"),
        ("tour en vol", session(Tour(instruction="x")), "lancee"),
        ("accord en attente", session(Tour(instruction="x", permission={"id": "p", "statut": "en_attente"})),
         "attend_accord"),
        ("tour fini", session(Tour(instruction="x", reponse="fait", termine=True)), "terminee"),
        ("tour en erreur", session(Tour(instruction="x", termine=True, erreur="injoignable")), "echouee"),
        ("accord refusé", session(Tour(instruction="x", termine=True, reponse="je m'arrête",
                                       permission={"id": "p", "statut": "refusee"})), "refusee"),
        ("délégation encore en vol", session(Tour(instruction="x", termine=True), Tour(instruction="y")), "lancee"),
    ]
    for nom, s, attendu in cas:
        rendu = demandes.etat(s)
        verifier(f"état : {nom} → {attendu}", rendu == attendu, rendu)


def main():
    tester_l_etat()
    tmp = tempfile.mkdtemp(prefix="obsia-demandes-")
    faux, port = fake_openai.demarrer()
    try:
        coffre = os.path.join(tmp, "coffre")
        donnees = os.path.join(tmp, "donnees")
        for nom in ("assistant", "administrateur"):
            chemin = os.path.join(coffre, "OBSIA", "IA", "agents", f"{nom}.md")
            os.makedirs(os.path.dirname(chemin), exist_ok=True)
            with open(chemin, "w", encoding="utf-8") as f:
                f.write(AGENT_MD.format(nom=nom))
        os.environ.update({
            "OBSIA_UI_TOKEN": "j", "OBSIA_VAULT_PATH": coffre, "OBSIA_UI_HOST": "127.0.0.1",
            "OBSIA_UI_PORT": "0", "OBSIA_UI_DATA": donnees,
            "OBSIA_UI_OPENAI_BASE_URL": f"http://127.0.0.1:{port}", "OBSIA_UI_OPENAI_API_KEY": "bonne-cle",
        })
        avant_coffre = sorted(os.walk(coffre))
        from obsia_ui import config, demandes, server

        def demarrer_serveur():
            srv = server.construire_serveur(config.charger())
            threading.Thread(target=srv.serve_forever, daemon=True).start()
            return srv, f"http://127.0.0.1:{srv.server_address[1]}"

        srv, base = demarrer_serveur()
        try:
            # --- 1. déposer ----------------------------------------------------
            # Le temps de réponse se prouve plus bas, sur un modèle qui boucle
            # (relecture, point 1) : avec ce modèle-ci, qui répond en un éclat,
            # « la réponse part en moins de 2 s » ne pouvait pas échouer.
            statut, rendu = appeler("POST", base + "/demandes", {
                "instruction": "clone le dépôt sur la VM", "origine": "voix", "agent": "administrateur",
                "fournisseur": "openai_compat", "modele": "modele-de-test"})
            verifier("POST /demandes : 201, la demande, la session, « lancee »",
                     statut == 201 and set(rendu) == {"demande", "session", "etat"} and rendu.get("etat") == "lancee",
                     f"{statut} {rendu!r}")
            id_d, id_s = rendu.get("demande"), rendu.get("session")
            statut, s = appeler("GET", f"{base}/sessions/{id_s}")
            verifier("la session porte l'agent, l'origine et le premier tour",
                     statut == 200 and s.get("agent") == "administrateur" and s.get("origine") == "voix"
                     and [t["instruction"] for t in s.get("tours", [])][:1] == ["clone le dépôt sur la VM"],
                     f"{statut} {s!r}"[:300])
            verifier("origine voix : niveau autonome par défaut", s.get("niveau") == "autonome", s.get("niveau"))

            # --- 4. suivre -----------------------------------------------------
            fiche = attendre(lambda: (lambda r: r[1] if r[1].get("etat") == "terminee" else None)(
                appeler("GET", f"{base}/demandes/{id_d}")))
            verifier("GET /demandes/<id> : terminée, avec le dernier message de l'agent",
                     bool(fiche) and fiche.get("dernier_message") == "Réponse de l'API compatible OpenAI."
                     and fiche.get("accord") is None and fiche.get("session") == id_s, repr(fiche))
            statut, file_ = appeler("GET", base + "/demandes")
            verifier("GET /demandes : la file, avec les champs promis",
                     statut == 200 and len(file_.get("demandes", [])) == 1
                     and set(file_["demandes"][0]) >= {"id", "session", "instruction", "agent", "niveau",
                                                       "origine", "etat", "cree_le"},
                     f"{statut} {file_!r}"[:300])
            statut, rendu = appeler("GET", base + "/demandes/inconnue")
            verifier("demande inconnue : 404 nommé", statut == 404 and rendu.get("code") == "demande_inconnue",
                     f"{statut} {rendu!r}")

            # --- 2. idempotence ------------------------------------------------
            corps = {"instruction": "télécharge le modèle", "origine": "voix"}
            _, premiere = appeler("POST", base + "/demandes", corps)
            statut, seconde = appeler("POST", base + "/demandes", corps)
            verifier("la même phrase dictée deux fois : la même demande, pas de seconde session",
                     statut == 200 and seconde.get("demande") == premiere.get("demande")
                     and seconde.get("session") == premiere.get("session"), f"{statut} {seconde!r}")
            _, autre = appeler("POST", base + "/demandes", {**corps, "origine": "ecran"})
            verifier("d'une autre origine : une autre demande", autre.get("demande") != premiere.get("demande"))
            verifier("agent par défaut : assistant",
                     appeler("GET", f"{base}/sessions/{premiere['session']}")[1].get("agent") == "assistant")
            horloge = demandes.horloge
            demandes.horloge = lambda: horloge() + demandes.FENETRE_IDEMPOTENCE + 1
            try:
                _, tardive = appeler("POST", base + "/demandes", corps)
            finally:
                demandes.horloge = horloge
            verifier("passé la fenêtre de 10 s : une nouvelle demande", tardive.get("demande") != premiere.get("demande"))

            # Clé élargie à l'agent et au niveau (décision de Kev, 2026-11-08) :
            # la même phrase dictée à deux rôles n'est pas la même demande.
            corps_role = {"instruction": "résume mes notes", "origine": "ecran"}
            _, pour_ecran = appeler("POST", base + "/demandes", corps_role)
            _, pour_admin = appeler("POST", base + "/demandes", {**corps_role, "agent": "administrateur"})
            verifier("même phrase, autre agent : une autre demande",
                     pour_admin.get("demande") != pour_ecran.get("demande"),
                     f"{pour_ecran.get('demande')} {pour_admin.get('demande')}")
            _, pour_prudent = appeler("POST", base + "/demandes", corps_role)
            _, pour_autonome = appeler("POST", base + "/demandes", {**corps_role, "niveau": "autonome"})
            verifier("même phrase, autre niveau : une autre demande",
                     pour_autonome.get("demande") != pour_prudent.get("demande")
                     and pour_prudent.get("demande") == pour_ecran.get("demande"),
                     f"{pour_prudent.get('demande')} {pour_autonome.get('demande')}")
            # Un horodatage dans le futur (écart d'horloge négatif) n'absorbe
            # rien : la fenêtre ne regarde que le passé (même décision).
            corps_futur = {"instruction": "réveille-toi à l'heure", "origine": "voix"}
            demandes.horloge = lambda: horloge() + 3600
            try:
                _, du_futur = appeler("POST", base + "/demandes", corps_futur)
            finally:
                demandes.horloge = horloge
            _, apres_futur = appeler("POST", base + "/demandes", corps_futur)
            verifier("horodatage futur : la demande suivante n'est pas absorbée",
                     apres_futur.get("demande") != du_futur.get("demande"),
                     f"{du_futur.get('demande')} {apres_futur.get('demande')}")

            # --- 3. plafond ----------------------------------------------------
            for origine, niveau, attendu in (("voix", "dangereux", "autonome"), ("ecran", "dangereux", "autonome"),
                                             ("ecran", None, "prudent"), ("voix", "confiance", "confiance")):
                c = {"instruction": f"plafond {origine} {niveau}", "origine": origine}
                if niveau:
                    c["niveau"] = niveau
                _, d = appeler("POST", base + "/demandes", c)
                rendu_niveau = appeler("GET", f"{base}/sessions/{d.get('session')}")[1].get("niveau")
                verifier(f"origine {origine}, niveau demandé {niveau} → {attendu}", rendu_niveau == attendu, rendu_niveau)

            # --- 5. refus ------------------------------------------------------
            nb = len(appeler("GET", base + "/demandes")[1]["demandes"])
            for nom, c, code_http, code in [
                ("sans instruction", {"origine": "voix"}, 400, "instruction_manquante"),
                ("instruction vide", {"instruction": "  ", "origine": "voix"}, 400, "instruction_manquante"),
                ("sans origine", {"instruction": "x"}, 400, "origine_manquante"),
                ("origine inconnue", {"instruction": "range mes notes", "origine": "radio"}, 400,
                 "origine_inconnue"),
                ("niveau inconnu", {"instruction": "x", "origine": "voix", "niveau": "total"}, 400, "niveau_inconnu"),
                ("agent absent", {"instruction": "x", "origine": "voix", "agent": "personne"}, 400, "session_refusee"),
                ("fournisseur Ollama", {"instruction": "x", "origine": "voix", "fournisseur": "ollama"}, 400,
                 "session_refusee"),
                ("fournisseur qui n'est pas une chaîne", {"instruction": "x", "origine": "voix", "fournisseur": 5},
                 400, "fournisseur_invalide"),
                ("agent qui n'est pas une chaîne", {"instruction": "x", "origine": "voix", "agent": 5}, 400,
                 "agent_invalide"),
                ("modèle qui n'est pas une chaîne", {"instruction": "x", "origine": "voix", "modele": 5}, 400,
                 "modele_invalide"),
            ]:
                statut, rendu = appeler("POST", base + "/demandes", c)
                verifier(f"refus nommé : {nom}", statut == code_http and rendu.get("code") == code
                         and rendu.get("erreur"), f"{statut} {rendu!r}")
            verifier("un refus ne laisse aucune demande",
                     len(appeler("GET", base + "/demandes")[1]["demandes"]) == nb)

            # --- 6. création tout ou rien --------------------------------------
            # Un échec au milieu de la préparation (ici le niveau) ne doit
            # laisser ni session orpheline, ni demande qui dirait « lancee »
            # sans tour derrière (relecture, point 2).
            magasin = srv.dependances.magasin
            regler_vrai = magasin.regler_niveau

            def regler_casse(session, niveau):
                raise OSError("disque plein")

            avant = (len(appeler("GET", base + "/sessions")[1]["sessions"]),
                     len(appeler("GET", base + "/demandes")[1]["demandes"]))
            magasin.regler_niveau = regler_casse
            try:
                try:
                    statut, casse = appeler("POST", base + "/demandes", {
                        "instruction": "écris un fichier de trop", "origine": "voix"})
                except Exception as exc:  # le gestionnaire n'a même pas répondu
                    statut, casse = 0, {"erreur": repr(exc)}
            finally:
                magasin.regler_niveau = regler_vrai
            verifier("échec de préparation : 500 et un code stable",
                     statut == 500 and casse.get("code") == "creation_impossible",
                     f"{statut} {casse!r}"[:300])
            verifier("aucune session ni demande orpheline après l'échec",
                     (len(appeler("GET", base + "/sessions")[1]["sessions"]),
                      len(appeler("GET", base + "/demandes")[1]["demandes"])) == avant)

            # --- 6 bis. échec de l'écriture de la file -------------------------
            # Le tour est déjà en vol quand `ajouter` échoue : `gestionnaire`
            # doit le clore avant de supprimer la session, sinon `supprimer`
            # lève FilOccupe, l'exception est avalée et la session reste
            # bloquée à jamais (2e relecture, point A).
            fichier = srv.dependances.file_demandes
            ajouter_vrai = fichier.ajouter

            def ajouter_casse(*args, **kwargs):
                raise OSError("disque plein")

            avant = (len(appeler("GET", base + "/sessions")[1]["sessions"]),
                     len(appeler("GET", base + "/demandes")[1]["demandes"]))
            fichier.ajouter = ajouter_casse
            try:
                try:
                    statut, casse = appeler("POST", base + "/demandes", {
                        "instruction": "écris dans une file pleine", "origine": "voix"})
                except Exception as exc:
                    statut, casse = 0, {"erreur": repr(exc)}
            finally:
                fichier.ajouter = ajouter_vrai
            verifier("échec d'écriture de la file : 500 et un code stable",
                     statut == 500 and casse.get("code") == "creation_impossible",
                     f"{statut} {casse!r}"[:300])
            verifier("échec d'écriture de la file : ni session ni demande restantes",
                     (len(appeler("GET", base + "/sessions")[1]["sessions"]),
                      len(appeler("GET", base + "/demandes")[1]["demandes"])) == avant)
            # Un 500 sans trace ne se diagnostique pas dans le journal
            # (2e relecture, point B) : la pile doit partir sur stderr.
            journal = io.StringIO()
            fichier.ajouter = ajouter_casse
            try:
                with contextlib.redirect_stderr(journal):
                    try:
                        appeler("POST", base + "/demandes", {
                            "instruction": "encore une file pleine", "origine": "voix"})
                    except Exception:
                        pass
            finally:
                fichier.ajouter = ajouter_vrai
            verifier("l'échec laisse une trace sur stderr",
                     "OSError" in journal.getvalue(), journal.getvalue()[-200:])

            # --- 7. la réponse ne dépend pas du tour ---------------------------
            # Le faux modèle « boucle » (fake_openai) génère pendant 30 s : si
            # la route déposait le 201 après `_lancer_tour`, cet appel-ci
            # attendrait ces 30 s. C'est la preuve que la première version ne
            # pouvait pas porter (relecture, point 1).
            debut = time.monotonic()
            try:
                statut, boucle = appeler("POST", base + "/demandes", {
                    "instruction": "une boucle sans fin", "origine": "voix", "modele": "boucle"})
            except Exception as exc:  # délai d'appel dépassé : la route a attendu le tour
                statut, boucle = 0, {"erreur": repr(exc)}
            duree = time.monotonic() - debut
            verifier("201 « lancee » en moins de 2 s sur un modèle qui boucle",
                     statut == 201 and boucle.get("etat") == "lancee" and duree < 2,
                     f"{statut} {duree:.2f} s {boucle!r}"[:300])
            # On coupe le tour : le faux serveur est mono-thread, il doit
            # redevenir libre pour la suite. L'entrée d'arrêt peut arriver une
            # nuance après le 201, d'où l'attente.
            arret = attendre(lambda: (lambda r: r if r[0] == 200 else None)(
                appeler("POST", f"{base}/sessions/{boucle.get('session')}/arret", {}))) or (0, None)
            verifier("le tour qui boucle s'arrête sur demande", arret[0] == 200, arret[0])
        finally:
            srv.shutdown()

        # --- 8. redémarrage, coffre intact -----------------------------------
        srv, base = demarrer_serveur()
        try:
            statut, rendu = appeler("GET", f"{base}/demandes/{id_d}")
            verifier("la file survit à un redémarrage", statut == 200 and rendu.get("etat") == "terminee",
                     f"{statut} {rendu!r}")
        finally:
            srv.shutdown()
        verifier("rien ne s'écrit dans le coffre", sorted(os.walk(coffre)) == avant_coffre)
    finally:
        faux.shutdown()
        shutil.rmtree(tmp, ignore_errors=True)
    return 0


if __name__ == "__main__":
    issue = main()
    sys.exit(1 if ECHECS else (issue or 0))
