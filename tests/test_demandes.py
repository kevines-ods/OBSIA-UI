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
     part en `autonome` par défaut, et `dangereux`, retiré, est un niveau inconnu ;
     aucune demande, quelle que soit l'origine, ne dépasse `autonome`.
  4. **La file se lit** : `GET /demandes` et `GET /demandes/<id>` (état,
     dernier message, accord en attente) ; l'état se déduit de la session.
  5. **Les refus sont nommés** `{"erreur", "code"}` ; un refus de création
     de session garde son message et ne laisse **aucune** demande.
  6. **Rien ne s'écrit dans le coffre**, et la file survit à un redémarrage.
  7. **La file est bornée, et c'est l'écriture qui la purge** (T4-5) : au-delà
     de 30 jours une demande n'est plus lue, et disparaît du fichier au premier
     `POST` — sauf si son travail vit encore (session en attente, en cours ou
     introuvable) ; une lecture n'efface rien. Chaque demande déposée laisse
     **une ligne** au journal des demandes (`demandes-journal.jsonl`), lui aussi
     borné à 30 jours et lisible de son seul propriétaire (0600) ; une consigne
     peut contenir U+2028 sans couper la ligne. Ni la file ni le journal ne
     stockent l'état, qui se déduit de la session. Un `POST` ne lit la file
     qu'**une** fois.

Usage : python3 tests/test_demandes.py
"""
from __future__ import annotations

import contextlib
import io
import json
import os
import shutil
import stat
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request

RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, RACINE)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import fake_ntfy  # noqa: E402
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


def ecrire(dossier, nom, contenu):
    os.makedirs(dossier, exist_ok=True)
    chemin = os.path.join(dossier, nom)
    with open(chemin, "w", encoding="utf-8") as f:
        f.write(contenu)
    return chemin


def contenu(chemin):
    with open(chemin, encoding="utf-8") as f:
        return json.load(f)


def lignes(chemin):
    with open(chemin, encoding="utf-8") as f:
        return [l for l in f.read().splitlines() if l.strip()]


def tester_la_retention():
    """La file ne montre que la fenêtre de 30 jours, et c'est l'écriture qui purge."""
    from obsia_ui import demandes

    dossier = tempfile.mkdtemp(prefix="obsia-retention-")
    horloge = demandes.horloge
    maintenant = 1_800_000_000.0
    demandes.horloge = lambda: maintenant
    try:
        def entree(identifiant, age):
            return {"id": identifiant, "session": "s-" + identifiant, "instruction": "dictée",
                    "agent": "assistant", "niveau": "autonome", "origine": "voix",
                    "cree_le": maintenant - age}

        chemin = ecrire(dossier, "demandes.json", json.dumps([
            entree("perimee", (demandes.RETENTION_JOURS + 1) * 86400),
            entree("recente", 60),
            entree("du-futur", -3600),
        ]))
        fichier = demandes.File(dossier)
        verifier("rétention : 30 jours", demandes.RETENTION_JOURS == 30, demandes.RETENTION_JOURS)
        verifier("lire ne montre que la fenêtre",
                 [d["id"] for d in fichier.lister()] == ["recente", "du-futur"],
                 [d.get("id") for d in fichier.lister()])
        verifier("lire n'efface rien — c'est l'écriture qui purge",
                 [d["id"] for d in contenu(chemin)] == ["perimee", "recente", "du-futur"],
                 [d.get("id") for d in contenu(chemin)])
        neuve = fichier.ajouter("s-neuve", "neuve", "assistant", "autonome", "voix")
        verifier("écrire purge les demandes hors fenêtre",
                 [d["id"] for d in contenu(chemin)] == ["recente", "du-futur", neuve["id"]],
                 [d.get("id") for d in contenu(chemin)])
        verifier("la file ne stocke pas l'état (il se déduit de la session)",
                 all("etat" not in d for d in contenu(chemin)),
                 sorted({cle for d in contenu(chemin) for cle in d}))
        verifier("l'idempotence lit la liste déjà lue (une lecture par POST)",
                 (fichier.recente("neuve", "voix", "assistant", "autonome", fichier.lister()) or {}).get("id")
                 == neuve["id"])
    finally:
        demandes.horloge = horloge
        shutil.rmtree(dossier, ignore_errors=True)


def tester_le_journal():
    """Une ligne par demande déposée, bornée à 30 jours, sans état."""
    from obsia_ui import demandes

    dossier = tempfile.mkdtemp(prefix="obsia-journal-")
    horloge = demandes.horloge
    maintenant = 1_800_000_000.0
    demandes.horloge = lambda: maintenant
    try:
        chemin = ecrire(dossier, "demandes-journal.jsonl", "\n".join([
            json.dumps({"demande": "perimee", "session": "s0", "instant":
                        maintenant - (demandes.RETENTION_JOURS + 1) * 86400,
                        "instruction": "vieille dictée", "agent": "assistant",
                        "niveau": "autonome", "origine": "voix"}),
            json.dumps({"demande": "du-futur", "session": "s1", "instant": maintenant + 3600,
                        "instruction": "dictée en avance", "agent": "assistant",
                        "niveau": "autonome", "origine": "voix"}),
            "pas du json",
        ]) + "\n")
        demandes.Journal(dossier).noter({
            "id": "d1", "session": "s2", "instruction": "clone le dépôt", "agent": "assistant",
            "niveau": "autonome", "origine": "voix", "cree_le": maintenant})
        brutes = lignes(chemin)
        verifier("une ligne illisible du journal n'est pas détruite",
                 "pas du json" in brutes, brutes)
        ecrites = [json.loads(l) for l in brutes if l != "pas du json"]
        verifier("le journal reçoit une ligne par demande déposée", len(ecrites) == 2, ecrites)
        verifier("la ligne périmée est purgée",
                 [l.get("demande") for l in ecrites] == ["du-futur", "d1"],
                 [l.get("demande") for l in ecrites])
        verifier("la ligne dit l'instant, la consigne, l'origine, le rôle, le niveau et les identifiants",
                 ecrites[-1] == {"demande": "d1", "session": "s2", "instant": maintenant,
                                 "instruction": "clone le dépôt", "agent": "assistant",
                                 "niveau": "autonome", "origine": "voix"}, ecrites[-1])
        verifier("l'état n'entre pas dans le journal",
                 all("etat" not in l for l in ecrites), ecrites)
    finally:
        demandes.horloge = horloge
        shutil.rmtree(dossier, ignore_errors=True)


def tester_journal_une_ligne_par_demande():
    """Une consigne peut contenir U+2028, U+2029, U+0085 : `ensure_ascii=False`
    les laisse passer, et `splitlines()` coupe dessus. La lecture du journal ne
    doit couper que sur le saut de ligne qu'on a écrit."""
    from obsia_ui import demandes

    dossier = tempfile.mkdtemp(prefix="obsia-journal-lignes-")
    try:
        consigne = "copie\u2028ce fichier\u2029puis\u0085relis-le"
        journal = demandes.Journal(dossier)
        for identifiant in ("a", "b"):
            journal.noter({"id": identifiant, "session": "s-" + identifiant,
                           "instruction": consigne, "agent": "assistant",
                           "niveau": "autonome", "origine": "voix",
                           "cree_le": demandes.horloge()})
        chemin = os.path.join(dossier, "demandes-journal.jsonl")
        with open(chemin, encoding="utf-8") as f:
            ecrites = [l for l in f.read().split("\n") if l.strip()]
        verifier("une consigne pleine de séparateurs reste une ligne de journal chacune",
                 len(ecrites) == 2, f"{len(ecrites)} lignes")
        lues = []
        for ligne in ecrites:
            try:
                lues.append(json.loads(ligne))
            except ValueError:
                lues.append(None)
        verifier("chaque ligne du journal est un JSON valide",
                 [l["demande"] if l else None for l in lues] == ["a", "b"],
                 [l[:60] for l in ecrites])
        verifier("la consigne est rendue telle quelle",
                 bool(lues[-1]) and lues[-1]["instruction"] == consigne,
                 lues[-1] and lues[-1]["instruction"])
    finally:
        shutil.rmtree(dossier, ignore_errors=True)


class MagasinFactice:
    """Ce que la purge demande au magasin : `obtenir(id)`, rien de plus."""

    def __init__(self, sessions):
        self.sessions = sessions

    def obtenir(self, identifiant):
        return self.sessions.get(identifiant)


class TourFactice:
    def __init__(self, permission=None, termine=True, erreur=None, arrete=False, reponse=""):
        self.permission = permission
        self.termine = termine
        self.erreur = erreur
        self.arrete = arrete
        self.reponse = reponse


class SessionFactice:
    def __init__(self, tours):
        self.tours = tours


def tester_la_purge_respecte_le_travail_en_cours():
    """Hors fenêtre, on ne purge que ce qui est fini : une session vivante non
    terminale retient sa demande ; une session disparue ne retient rien."""
    from obsia_ui import demandes

    dossier = tempfile.mkdtemp(prefix="obsia-purge-")
    horloge = demandes.horloge
    maintenant = 1_800_000_000.0
    demandes.horloge = lambda: maintenant
    try:
        def entree(identifiant, age=(demandes.RETENTION_JOURS + 1) * 86400):
            return {"id": identifiant, "session": "s-" + identifiant, "instruction": "dictée",
                    "agent": "assistant", "niveau": "autonome", "origine": "voix",
                    "cree_le": maintenant - age}

        chemin = ecrire(dossier, "demandes.json", json.dumps([
            entree("attend"), entree("lancee"), entree("finie"),
            entree("orpheline"), entree("recente", 60)]))
        magasin = MagasinFactice({
            "s-attend": SessionFactice([TourFactice(permission={"statut": "en_attente"}, termine=False)]),
            "s-lancee": SessionFactice([TourFactice(termine=False)]),
            "s-finie": SessionFactice([TourFactice()]),
        })
        fichier = demandes.File(dossier, magasin)
        verifier("lire ne montre que la fenêtre, plus ce qui vit encore",
                 [d["id"] for d in fichier.lister()] == ["attend", "lancee", "recente"],
                 [d["id"] for d in fichier.lister()])
        neuve = fichier.ajouter("s-neuve", "neuve", "assistant", "autonome", "voix")
        verifier("écrire purge la demande finie et l'orpheline, garde celles qui vivent",
                 [d["id"] for d in contenu(chemin)]
                 == ["attend", "lancee", "recente", neuve["id"]],
                 [d["id"] for d in contenu(chemin)])
    finally:
        demandes.horloge = horloge
        shutil.rmtree(dossier, ignore_errors=True)


def tester_le_journal_est_prive():
    """Le journal porte les consignes : il n'appartient qu'à son propriétaire."""
    from obsia_ui import demandes

    dossier = tempfile.mkdtemp(prefix="obsia-journal-droits-")
    try:
        chemin = ecrire(dossier, "demandes-journal.jsonl", "")
        os.chmod(chemin, 0o644)
        demande = {"id": "d1", "session": "s1", "instruction": "clone le dépôt",
                   "agent": "assistant", "niveau": "autonome", "origine": "voix",
                   "cree_le": demandes.horloge()}
        journal = demandes.Journal(dossier)
        journal.noter(demande)
        mode = stat.S_IMODE(os.stat(chemin).st_mode)
        verifier("le journal est créé et réécrit en 0600", mode == 0o600, oct(mode))
        journal.noter({**demande, "id": "d2"})
        mode = stat.S_IMODE(os.stat(chemin).st_mode)
        verifier("le journal reste en 0600 à la réécriture", mode == 0o600, oct(mode))
    finally:
        shutil.rmtree(dossier, ignore_errors=True)


def tester_la_file_est_privee():
    """La file porte les mêmes consignes que le journal : mêmes droits."""
    from obsia_ui import demandes

    dossier = tempfile.mkdtemp(prefix="obsia-file-droits-")
    try:
        chemin = ecrire(dossier, "demandes.json", "[]")
        os.chmod(chemin, 0o644)
        fichier = demandes.File(dossier)
        fichier.ajouter("s", "clone le dépôt", "assistant", "autonome", "voix")
        mode = stat.S_IMODE(os.stat(chemin).st_mode)
        verifier("la file est créée et réécrite en 0600", mode == 0o600, oct(mode))
        fichier.ajouter("s", "relis le dépôt", "assistant", "autonome", "voix")
        mode = stat.S_IMODE(os.stat(chemin).st_mode)
        verifier("la file reste en 0600 à la réécriture", mode == 0o600, oct(mode))
    finally:
        shutil.rmtree(dossier, ignore_errors=True)


def tester_une_session_illisible_ne_casse_pas_la_file():
    """Une session qu'on ne sait pas relire — un tour portant une clé d'une
    autre version du code — ne doit ni faire échouer la lecture de la file ni
    empêcher sa purge : invérifiable vaut pas vivante."""
    from obsia_ui import demandes, session as module_session

    dossier = tempfile.mkdtemp(prefix="obsia-session-illisible-")
    horloge = demandes.horloge
    maintenant = 1_800_000_000.0
    demandes.horloge = lambda: maintenant
    try:
        identifiant = "0123456789abcdef0123456789abcdef"
        with open(os.path.join(dossier, identifiant + ".json"), "w", encoding="utf-8") as f:
            json.dump({"id": identifiant, "agent": "assistant", "fournisseur": "openai",
                       "modele": "m", "tours": [{"horodatage": maintenant - 60,
                                                 "cle_d_une_autre_version": 1}]}, f)

        def entree(cle, age=(demandes.RETENTION_JOURS + 1) * 86400):
            return {"id": cle, "session": identifiant if cle == "illisible" else "s-recente",
                    "instruction": "dictée", "agent": "assistant", "niveau": "autonome",
                    "origine": "voix", "cree_le": maintenant - age}

        chemin = ecrire(dossier, "demandes.json", json.dumps([entree("illisible"),
                                                             entree("recente", 60)]))
        fichier = demandes.File(dossier, module_session.MagasinDeSessions(dossier))
        verifier("une session illisible ne fait pas échouer la lecture de la file",
                 [d["id"] for d in fichier.lister()] == ["recente"],
                 [d["id"] for d in fichier.lister()])
        neuve = fichier.ajouter("s-neuve", "neuve", "assistant", "autonome", "voix")
        verifier("une session illisible ne retient pas sa demande à l'écriture",
                 [d["id"] for d in contenu(chemin)] == ["recente", neuve["id"]],
                 [d["id"] for d in contenu(chemin)])
    finally:
        demandes.horloge = horloge
        shutil.rmtree(dossier, ignore_errors=True)


def main():
    tester_l_etat()
    tester_la_retention()
    tester_le_journal()
    tester_journal_une_ligne_par_demande()
    tester_la_purge_respecte_le_travail_en_cours()
    tester_le_journal_est_prive()
    tester_la_file_est_privee()
    tester_une_session_illisible_ne_casse_pas_la_file()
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
        ntfy_faux = fake_ntfy.demarrer()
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

            # T4-3 : un tour qui se termine prévient le téléphone, hors du
            # chemin du tour.
            avis = ntfy_faux.attendre("tour terminé")
            verifier("T4-3 : la fin d'un tour prévient le téléphone",
                     bool(avis) and "clone le dépôt" in avis["corps"].get("message", ""),
                     avis and avis["corps"])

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
            for origine, niveau, attendu in (("voix", "autonome", "autonome"), ("ecran", "autonome", "autonome"),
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
                ("ancien Dangereux", {"instruction": "x", "origine": "voix", "niveau": "dangereux"}, 400, "niveau_inconnu"),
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

            # --- 8. journal et une seule lecture de la file (T4-5) --------------
            journal_chemin = os.path.join(donnees, "demandes-journal.jsonl")
            ecrites = [json.loads(l) for l in lignes(journal_chemin)]
            verifier("chaque demande déposée laisse une ligne au journal",
                     any(l.get("demande") == id_d and l.get("session") == id_s for l in ecrites),
                     ecrites[:1])
            verifier("le journal ne stocke pas l'état", all("etat" not in l for l in ecrites))
            avant = len(ecrites)
            corps_journal = {"instruction": "note au journal", "origine": "voix"}
            _, dictee = appeler("POST", base + "/demandes", corps_journal)
            _, repetee = appeler("POST", base + "/demandes", corps_journal)
            apres = [json.loads(l) for l in lignes(journal_chemin)]
            verifier("une dictée répétée n'ajoute pas de ligne : c'est la même demande",
                     repetee.get("demande") == dictee.get("demande") and len(apres) == avant + 1,
                     f"{avant} → {len(apres)}")

            fichier = srv.dependances.file_demandes
            lire_vrai, lectures = fichier._lire, []

            def lire_compte():
                lectures.append(1)
                return lire_vrai()

            fichier._lire = lire_compte
            try:
                appeler("POST", base + "/demandes", {"instruction": "une seule lecture", "origine": "voix"})
            finally:
                fichier._lire = lire_vrai
            verifier("un POST ne lit la file qu'une fois", len(lectures) == 1, len(lectures))

            # Le journal est une trace, pas l'état : s'il échoue, la demande
            # déposée reste — mais la pile part sur stderr, jamais en silence.
            journal_ = srv.dependances.journal_demandes
            noter_vrai = journal_.noter

            def noter_casse(demande):
                raise OSError("disque plein")

            trace = io.StringIO()
            journal_.noter = noter_casse
            try:
                with contextlib.redirect_stderr(trace):
                    statut, sans_journal = appeler("POST", base + "/demandes", {
                        "instruction": "une demande que le journal perd", "origine": "voix"})
            finally:
                journal_.noter = noter_vrai
            verifier("journal en échec : la demande est déposée quand même",
                     statut == 201 and appeler("GET", f"{base}/demandes/{sans_journal.get('demande')}")[0] == 200,
                     f"{statut} {sans_journal!r}"[:300])
            verifier("journal en échec : la pile part sur stderr",
                     "OSError" in trace.getvalue(), trace.getvalue()[-200:])
        finally:
            srv.shutdown()

        # --- 9. redémarrage, coffre intact -----------------------------------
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
        ntfy_faux.arreter()
        shutil.rmtree(tmp, ignore_errors=True)
    return 0


if __name__ == "__main__":
    issue = main()
    sys.exit(1 if ECHECS else (issue or 0))
