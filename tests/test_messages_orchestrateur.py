"""O6 — le niveau prudent (US-118, US-119) : un message proposé attend la personne,
part signé dans la conversation de son carnet, ou finit au journal.

Vrai serveur, vrai dépôt Git jetable, vrais tours ; un seul faux serveur de
modèles joue l'orchestrateur (schéma imposé) et les agents.

Usage : python3 tests/test_messages_orchestrateur.py
"""
import contextlib
import http.client
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time

RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [RACINE, os.path.join(RACINE, "tests")]
from cas_orchestrateur import FauxModele  # noqa: E402

ECHECS = []


def verifier(nom, condition, detail=""):
    print(f"[{'OK ' if condition else 'ÉCHEC'}] {nom}" + (f" — {detail}" if detail and not condition else ""))
    if not condition:
        ECHECS.append(nom)


def attendre(condition, delai=8.0):
    fin = time.monotonic() + delai
    while time.monotonic() < fin:
        if condition():
            return True
        time.sleep(0.03)
    return False


def principal():
    racine = tempfile.mkdtemp(prefix="obsia-o6-")
    coffre, donnees = os.path.join(racine, "coffre"), os.path.join(racine, "donnees")
    os.makedirs(os.path.join(coffre, "OBSIA", "IA", "agents"))
    os.makedirs(donnees)
    with open(os.path.join(coffre, "OBSIA", "IA", "agents", "assistant.md"), "w", encoding="utf-8") as f:
        f.write("---\nname: assistant\ndescription: a\nread_only: true\n---\n\nFiche.\n")
    faux = FauxModele()
    vises = []

    def repondre(corps):
        if "response_format" not in corps:
            return "Bien reçu."
        entree = json.loads(corps["messages"][-1]["content"])
        numeros = {f["titre"]: f["numero"] for f in entree["file"]}
        return json.dumps({"messages": [{"carnet": numeros[t], "texte": x, "cause": c} for t, x, c in vises]})
    faux.repondre = repondre

    def git(*a):
        subprocess.run(["git", "-C", coffre, "-c", "user.name=t", "-c", "user.email=t@t", "-c", "core.hooksPath=/dev/null", *a],
                       capture_output=True, check=True)

    def carnet(nom, etape, projet="suivi", statut="en cours"):
        chemin = f"PROJETS/{projet}/carnets/{nom}.md"
        os.makedirs(os.path.dirname(os.path.join(coffre, chemin)), exist_ok=True)
        with open(os.path.join(coffre, chemin), "w", encoding="utf-8") as f:
            f.write(f"---\ntitre: {nom}\nprojet: {projet}\nagent: assistant\nstatut: {statut}\n---\n\n**Étape en cours** : {etape}\n")
        git("add", "-A")
        git("commit", "-qm", nom)
        return chemin

    git("init", "-q")
    chemins = {n: carnet(n, "départ") for n in ("a", "b", "c", "d")}
    avant = dict(os.environ)
    os.environ.update({"OBSIA_UI_TOKEN": "j", "OBSIA_VAULT_PATH": coffre, "OBSIA_UI_HOST": "127.0.0.1", "OBSIA_UI_PORT": "0",
                       "OBSIA_UI_DATA": donnees, "HOME": racine, "OBSIA_UI_PAS_ORCHESTRATEUR": "0",
                       "OBSIA_UI_OPENAI_BASE_URL": faux.url, "OBSIA_UI_OPENAI_API_KEY": "bonne-cle"})
    from obsia_ui import config, messages_orchestrateur, orchestrateur, server
    with contextlib.redirect_stderr(io.StringIO()):
        srv = server.construire_serveur(config.charger())
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    guetteur, magasin = srv.dependances.orchestrateur, srv.dependances.magasin

    def appel(methode, chemin, corps=None):
        conn = http.client.HTTPConnection("127.0.0.1", srv.server_address[1], timeout=30)
        conn.request(methode, chemin, body=json.dumps(corps).encode() if corps is not None else None,
                     headers={"Content-Type": "application/json", "Authorization": "Bearer j"})
        r = conn.getresponse()
        brut = r.read().decode()
        conn.close()
        return r.status, json.loads(brut)

    def niveau(valeur, **plus):
        return appel("POST", "/projets/configuration", {"projet": "suivi", "niveau": valeur, **plus})[0]

    def en_attente():
        return appel("GET", "/orchestrateur")[1].get("messages") or []

    def trancher(*decisions):
        return appel("POST", "/orchestrateur/messages", {"decisions": [dict(zip(("id", "decision", "texte"), d)) for d in decisions]})

    compteur = [0]

    def proposer(*trio, point="d"):
        """Un point clé sur le carnet `point`, et la réponse du modèle ; rend le journal ajouté."""
        vises[:] = trio
        compteur[0] += 1
        carnet(point, f"étape {compteur[0]}")
        nb = len(guetteur.journal.lire())
        guetteur.passer()
        return guetteur.journal.lire()[nb:]

    def message_de(nom):
        return next((m for m in en_attente() if m["titre"] == nom), {})

    def tours(nom):
        return magasin.obtenir(sessions[nom].id).tours

    def finis(nom, n):
        return attendre(lambda: len(tours(nom)) == n and tours(nom)[-1].termine and not magasin.tours_en_vol(sessions[nom].id))

    try:
        verifier("1. le niveau prudent se règle", niveau("prudent") == 200)
        appel("POST", "/orchestrateur", {"outil": "openai_compat", "modele": "petit"})
        sessions = {n: magasin.creer("assistant", "openai_compat", "petit", chantier=chemins[n]) for n in ("a", "b", "c")}
        guetteur.passer()

        # -- un lot de trois ---------------------------------------------------------------
        lignes = proposer(("a", "Reprends A.", "Étape A commitée."), ("b", "Reprends B.", "Cause B."), ("c", "Reprends C.", "Cause C."))
        attendus = en_attente()
        verifier("2. trois messages proposés attendent, avec leur cause ; rien n'est parti ni journalisé",
                 [(m["titre"], m["texte"], m["cause"], m["statut"]) for m in attendus]
                 == [("a", "Reprends A.", "Étape A commitée.", "en_attente"), ("b", "Reprends B.", "Cause B.", "en_attente"), ("c", "Reprends C.", "Cause C.", "en_attente")]
                 and not lignes and not any(tours(n) for n in "abc"), f"{attendus} {lignes}")
        code, r = trancher(*[(m["id"], "envoyer") for m in attendus])
        verifier("2. le lot validé : trois résultats", code == 200 and [x["statut"] for x in r.get("resultats", [])] == ["valide"] * 3, f"{code} {r}")
        verifier("2. … trois tours, dans trois conversations", all([finis(n, 1) for n in "abc"]), str({n: len(tours(n)) for n in "abc"}))
        t = tours("a")[0] if tours("a") else None
        signe = ((t.reveil if t else None) or {}).get("orchestrateur") or {}
        verifier("2. … signés : le fil sait d'où ils viennent, et pourquoi",
                 (signe.get("texte"), signe.get("cause"), signe.get("evenement"), signe.get("corrige")) == ("Reprends A.", "Étape A commitée.", "etape", False), str(signe))
        recu = json.dumps([c for c in faux.corps if "response_format" not in c], ensure_ascii=False)
        verifier("2. … l'agent reçoit la signature, la cause et ce que vaut ce rôle",
                 all(x in recu for x in ("Message de l'orchestrateur", "ne vient pas de la personne", "Étape A commitée.", "Reprends A.", "jamais une demande nouvelle")), recu[-1500:])
        verifier("2. … et la réponse de l'agent est au fil", t is not None and t.reponse == "Bien reçu." and not t.erreur, str(t))
        verifier("2. … plus rien n'attend, trois lignes au journal", attendre(lambda: not en_attente())
                 and [l["statut"] for l in guetteur.journal.lire()][-3:] == ["envoye"] * 3, str(guetteur.journal.lire()[-3:]))

        # -- refuser, corriger ---------------------------------------------------------------
        proposer(("a", "Mauvaise idée.", "x"), ("b", "Brouillon B.", "x"))
        code, r = trancher((message_de("a").get("id"), "refuser"), (message_de("b").get("id"), "envoyer", "  Version corrigée B.  "))
        verifier("3. refusé et corrigé dans le même lot", code == 200 and [x["statut"] for x in r.get("resultats", [])] == ["refuse", "valide"], f"{code} {r}")
        verifier("3. … rien ne part pour le refusé, le corrigé part tel que corrigé",
                 finis("b", 2) and len(tours("a")) == 1 and "Version corrigée B." in tours("b")[1].instruction and "Brouillon B." not in tours("b")[1].instruction
                 and "réécrit" in tours("b")[1].instruction and tours("b")[1].reveil["orchestrateur"]["corrige"] is True)
        attendre(lambda: not en_attente())
        verifier("3. … les deux sont au journal, le texte proposé gardé",
                 {(l["statut"], l["texte"], l.get("texte_propose")) for l in guetteur.journal.lire()[-2:]}
                 == {("refuse", "Mauvaise idée.", None), ("envoye", "Version corrigée B.", "Brouillon B.")}, str(guetteur.journal.lire()[-2:]))
        nb = len(faux.corps)
        proposer()
        entree = json.loads(faux.corps[nb]["messages"][-1]["content"])
        verifier("3. le cycle suivant reçoit refus et corrections, pas les envois simples",
                 [(j["decision"], j["propose"], j.get("corrige")) for j in entree.get("refus_et_corrections", [])]
                 == [("refusé", "Mauvaise idée.", None), ("réécrit", "Brouillon B.", "Version corrigée B.")], str(entree.get("refus_et_corrections")))

        # -- ce que le code écarte ------------------------------------------------------------
        lignes = proposer(("d", "Reprends D.", "x"))
        verifier("4. un carnet sans conversation : écarté, dit au journal", [(l["statut"], l["titre"]) for l in lignes] == [("ecarte", "d")]
                 and "conversation" in lignes[0]["raison"] and not en_attente(), str(lignes))
        carte = magasin.demarrer_tour(sessions["a"], "carte")
        carte.permission = {"statut": "en_attente"}
        magasin.terminer_tour(sessions["a"], carte)
        occupe = magasin.demarrer_tour(sessions["b"], "travaille")
        lignes = proposer(("a", "Reprends A.", "x"), ("b", "Reprends B.", "x"))
        verifier("4. un carnet qui attend une décision, un agent qui travaille : écartés",
                 [(l["statut"], l["titre"]) for l in lignes if l["evenement"] == "etape"] == [("ecarte", "a"), ("ecarte", "b")] and not en_attente()
                 and "décision" in lignes[0]["raison"] and "travaille" in lignes[1]["raison"], str(lignes))
        carte.permission = {"statut": "accordee"}
        magasin.terminer_tour(sessions["b"], occupe)
        vises[:] = []
        guetteur.passer()
        vrai = guetteur.file_d_attente
        niveau("prudent", carnets_actifs_max=1)
        retrait = next(f["titre"] for f in guetteur.file_d_attente() if f["conversation"] and not f["actif"])
        lignes = proposer((retrait, "Reprends.", "x"))
        verifier("4. un carnet en retrait : écarté", [l["statut"] for l in lignes] == ["ecarte"] and "actif" in lignes[0]["raison"] and not en_attente(), str(lignes))
        niveau("prudent", carnets_actifs_max=None)

        def commence_pendant_le_cycle(*a, **k):
            # Première lecture : l'entrée du cycle. Ensuite, l'agent s'est mis au travail.
            file = vrai(*a, **k)
            if commence_pendant_le_cycle.lu:
                for f in file:
                    f["etat"] = "travaille"
            commence_pendant_le_cycle.lu = True
            return file
        commence_pendant_le_cycle.lu = False
        guetteur.file_d_attente = commence_pendant_le_cycle
        try:
            lignes = proposer(("a", "Reprends A.", "x"))
        finally:
            del guetteur.file_d_attente
        verifier("4. l'agent s'est remis au travail pendant que le modèle répondait : écarté", [l["statut"] for l in lignes] == ["ecarte"], str(lignes))

        # -- un message plus récent, un double clic, un lot vide -------------------------------
        proposer(("a", "Ancien.", "x"))
        ancien = message_de("a")["id"]
        lignes = proposer(("a", "Récent.", "x"))
        verifier("5. un message plus récent pour le même carnet remplace l'ancien, qui se journalise",
                 [m["texte"] for m in en_attente()] == ["Récent."] and [(l["statut"], l["texte"]) for l in lignes] == [("remplace", "Ancien.")], str(lignes))
        verifier("5. … l'ancien ne se valide plus", trancher((ancien, "envoyer"))[1]["resultats"][0]["statut"] == "deja_tranche")
        avant_a, m = len(tours("a")), message_de("a")["id"]
        rendus = []
        fils = [threading.Thread(target=lambda: rendus.append(trancher((m, "envoyer"))[1]["resultats"][0]["statut"])) for _ in range(4)]
        for f in fils:
            f.start()
        for f in fils:
            f.join()
        verifier("5. validé quatre fois à la fois : un seul départ", sorted(rendus) == ["deja_tranche"] * 3 + ["valide"] and finis("a", avant_a + 1), str(rendus))
        for nom, corps in (("lot vide", {"decisions": []}), ("pas de lot", {}), ("décision inconnue", {"decisions": [{"id": "x", "decision": "fusionner"}]}),
                           ("texte vide", {"decisions": [{"id": "x", "decision": "envoyer", "texte": "  "}]}),
                           ("texte trop long", {"decisions": [{"id": "x", "decision": "envoyer", "texte": "x" * 2001}]}),
                           ("deux fois le même", {"decisions": [{"id": "x", "decision": "envoyer"}, {"id": "x", "decision": "refuser"}]}),
                           ("sans identifiant", {"decisions": [{"decision": "envoyer"}]}), ("pas un objet", {"decisions": ["x"]})):
            code, r = appel("POST", "/orchestrateur/messages", corps)
            verifier(f"5. refusé : {nom} (400)", code == 400 and r.get("erreur"), f"{code} {r}")

        def a_valider():
            return appel("GET", "/sessions")[1].get("a_valider")

        # -- une conversation occupée -----------------------------------------------------------
        proposer(("a", "Après le tour.", "x"), ("b", "Jamais envoyé.", "x"), ("c", "Après l'arrêt.", "x"))
        ids, n = {x: message_de(x)["id"] for x in "abc"}, {x: len(tours(x)) for x in "abc"}
        occupes = {x: magasin.demarrer_tour(sessions[x], "travaille") for x in "abc"}
        trancher(*[(ids[x], "envoyer") for x in "abc"])
        time.sleep(0.8)
        verifier("6. validé vers une conversation occupée : il attend la fin du tour, et la page le dit",
                 all(len(tours(x)) == n[x] + 1 for x in "abc") and [m["statut"] for m in en_attente()] == ["valide"] * 3, str(en_attente()))
        verifier("6. … il ne compte plus parmi les messages à valider du menu", a_valider() == 0, str(a_valider()))
        verifier("6. … il ne se refuse plus", trancher((ids["a"], "refuser"))[1]["resultats"][0]["statut"] == "deja_tranche")
        magasin.terminer_tour(sessions["a"], occupes["a"])
        verifier("6. … puis part", finis("a", n["a"] + 2) and "Après le tour." in tours("a")[-1].instruction)
        srv.dependances.reveils.arrets[sessions["c"].id] = time.monotonic()
        magasin.terminer_tour(sessions["c"], occupes["c"])
        verifier("6. la personne arrête la conversation entre-temps : il revient à valider, et dit pourquoi",
                 attendre(lambda: message_de("c").get("statut") == "en_attente") and "arrêté" in message_de("c")["note"] and len(tours("c")) == n["c"] + 1, str(message_de("c")))
        appel("POST", "/orchestration", {"active": False})
        magasin.terminer_tour(sessions["b"], occupes["b"])
        verifier("6. orchestration éteinte pendant l'attente : rien ne part, il reste rangé",
                 attendre(lambda: message_de("b").get("statut") == "en_attente") and "éteinte" in message_de("b")["note"] and len(tours("b")) == n["b"] + 1, str(message_de("b")))
        verifier("6. éteinte, le menu n'annonce rien à valider", a_valider() == 0, str(a_valider()))
        r = trancher((ids["b"], "envoyer"))[1]["resultats"][0]
        verifier("6. éteinte, valider n'envoie rien et le dit", r["statut"] == "en_attente" and "éteinte" in r["raison"], str(r))
        appel("POST", "/orchestration", {"active": True})
        verifier("6. rallumée, le menu compte les deux messages revenus", a_valider() == 2, str(a_valider()))
        niveau("observateur")
        r = trancher((ids["b"], "envoyer"))[1]["resultats"][0]
        verifier("6. revenu à observateur, un message rangé ne part pas", r["statut"] == "en_attente" and "prudent" in r["raison"] and len(tours("b")) == n["b"] + 1, str(r))
        verifier("6. … mais se refuse", trancher((ids["b"], "refuser"))[1]["resultats"][0]["statut"] == "refuse")
        lignes = proposer(("b", "Pour voir.", "x"))
        verifier("6. à observateur, un message reste une proposition au journal", [l["statut"] for l in lignes] == ["propose"] and not message_de("b"), str(lignes))
        niveau("prudent")

        proposer(("b", "Après la carte.", "x"))
        carte = magasin.demarrer_tour(sessions["b"], "carte")
        carte.permission = {"statut": "en_attente"}
        magasin.terminer_tour(sessions["b"], carte)
        nb = len(tours("b"))
        trancher((message_de("b")["id"], "envoyer"))
        time.sleep(0.8)
        verifier("6. une carte posée entre-temps, son tour fini : le message attend que la personne la tranche",
                 len(tours("b")) == nb and message_de("b").get("statut") == "valide", str(message_de("b")))
        carte.permission = {"statut": "accordee"}
        verifier("6. … puis part", finis("b", nb + 1) and "Après la carte." in tours("b")[-1].instruction)

        # -- relecture de la #407 -----------------------------------------------------------------
        srv.dependances.reveils.arrets[sessions["b"].id] = time.monotonic()
        proposer(("b", "Après un vieil arrêt.", "x"))
        nb = len(tours("b"))
        trancher((message_de("b")["id"], "envoyer"))
        verifier("7a. un arrêt d'avant la validation n'empêche rien", finis("b", nb + 1))
        attendre(lambda: not message_de("b"))
        proposer(("b", "Arrêté au dernier moment.", "x"))
        nb, vraie = len(tours("b")), guetteur.occupee

        def arret_pendant(session):
            rendu = vraie(session)
            srv.dependances.reveils.arrets[session.id] = time.monotonic()
            return rendu
        guetteur.occupee = arret_pendant
        try:
            trancher((message_de("b")["id"], "envoyer"))
            attendre(lambda: message_de("b").get("note"))
        finally:
            del guetteur.occupee
        verifier("7a. un arrêt entre le premier regard et le départ retient le message",
                 "arrêté" in message_de("b").get("note", "") and len(tours("b")) == nb, str(message_de("b")))

        def disque_plein(*a, **k):
            raise OSError("disque plein")
        guetteur.journal.noter = disque_plein
        try:
            with contextlib.redirect_stderr(io.StringIO()):
                r = trancher((message_de("b")["id"], "refuser"))[1]["resultats"][0]
        finally:
            del guetteur.journal.noter
        verifier("7a. le journal ne s'écrit pas : le refus vaut, et la page le dit", r["statut"] == "refuse" and "journal" in r["raison"] and not message_de("b"), str(r))
        proposer(("b", "Parti, mal rangé.", "x"))
        nb, vrai_retrait = len(tours("b")), guetteur.messages.retirer
        guetteur.messages.retirer = disque_plein
        try:
            with contextlib.redirect_stderr(io.StringIO()):
                trancher((message_de("b")["id"], "envoyer"))
                finis("b", nb + 1)
        finally:
            del guetteur.messages.retirer
        proposer(("b", "Le suivant.", "x"))
        verifier("7a. un message parti mais resté au fichier ne bloque pas le suivant, et se journalise une fois",
                 message_de("b").get("texte") == "Le suivant."
                 and [l["statut"] for l in guetteur.journal.lire() if l.get("texte") == "Parti, mal rangé."] == ["envoye"], str(en_attente()))
        trancher((message_de("b")["id"], "refuser"))

        from obsia_ui.gestionnaire import Gestionnaire
        proposer(("b", "Tour qui casse.", "x"))
        vrai_tour, casses = Gestionnaire._executer_tour, []

        def tour_casse(self, session, tour, *a, **k):
            casses.append(tour)
            magasin.terminer_tour(session, tour, erreur="panne")
            raise RuntimeError("panne du tour")
        Gestionnaire._executer_tour = tour_casse
        vrai_solde = guetteur.solder

        def solde_casse(m):
            raise RuntimeError("panne du rangement")
        guetteur.solder = solde_casse
        try:
            with contextlib.redirect_stderr(io.StringIO()):
                trancher((message_de("b")["id"], "envoyer"))
                attendre(lambda: casses)
                time.sleep(0.2)
        finally:
            Gestionnaire._executer_tour, guetteur.solder = vrai_tour, vrai_solde
        verifier("7a. une panne après le départ ne remet pas le message à valider : il partirait deux fois",
                 len(casses) == 1 and message_de("b").get("statut") != "en_attente", str(message_de("b")))
        vises[:] = []
        guetteur.passer()

        # -- redémarrage ------------------------------------------------------------------------
        guetteur.passer()
        proposer(("a", "Coupé.", "x"), ("b", "Déjà parti.", "x"))
        file = messages_orchestrateur.Messages(donnees)
        for x in "ab":
            file.valider(message_de(x)["id"], None)
        faux_tour = magasin.demarrer_tour(sessions["b"], "x", reveil={"orchestrateur": {"id": message_de("b")["id"]}})
        magasin.terminer_tour(sessions["b"], faux_tour)
        vrai_obtenir = magasin.obtenir

        def obtenir(identifiant):
            if identifiant == sessions["a"].id:
                raise ValueError("conversation au fichier tronqué")
            return vrai_obtenir(identifiant)
        magasin.obtenir = obtenir
        try:
            with contextlib.redirect_stderr(io.StringIO()):
                orchestrateur.Guetteur(srv.dependances).demarrer()
        except ValueError:
            verifier("7. une conversation abîmée n'empêche pas le démarrage", False)
        finally:
            del magasin.obtenir
        orchestrateur.Guetteur(srv.dependances).demarrer()
        verifier("7. l'interface redémarre pendant un envoi : à valider de nouveau, jamais envoyé seul ni deux fois",
                 [(m["titre"], m["statut"]) for m in en_attente() if m["titre"] in "ab"] == [("a", "en_attente")] and "redémarr" in message_de("a")["note"], str(en_attente()))

        # -- conversation ou carnet disparus ------------------------------------------------------
        carnet("a", "clos", statut="clos")
        r = trancher((message_de("a")["id"], "envoyer"))[1]["resultats"][0]
        verifier("8. son carnet s'est clos : rien ne part", r["statut"] == "en_attente" and "en cours" in r["raison"], str(r))
        magasin.supprimer(sessions["c"].id)
        r = trancher((message_de("c")["id"], "envoyer"))[1]["resultats"][0]
        verifier("8. sa conversation est supprimée : non remis, dit et journalisé",
                 r["statut"] == "non_remis" and "conversation" in r["raison"] and not message_de("c") and guetteur.journal.lire()[-1]["statut"] == "non_remis", str(r))

        # -- le fichier ------------------------------------------------------------------------------
        chemin = os.path.join(donnees, messages_orchestrateur.FICHIER)
        verifier("9. le fichier n'appartient qu'à son propriétaire", oct(os.stat(chemin).st_mode)[-3:] == "600")
        with open(chemin, "w", encoding="utf-8") as f:
            f.write("{ cassé")
        code, r = appel("GET", "/orchestrateur")
        verifier("9. illisible : la page répond, le fichier est mis de côté, jamais écrasé",
                 code == 200 and r["messages"] == [] and any(n.startswith(messages_orchestrateur.FICHIER + ".illisible") for n in os.listdir(donnees)), str(os.listdir(donnees)))
        with open(chemin, "w", encoding="utf-8") as f:
            f.write('[{"id": "x"}]')
        verifier("9. une entrée incomplète : mise de côté aussi", appel("GET", "/orchestrateur")[1]["messages"] == [] and not os.path.exists(chemin))
        cle = "sk-" + "aB3dE5fG7hJ9kL1mN3pQ5rS7tU9vW1xY"
        proposer(("b", "Reprends B.", "x"))
        nb = len(tours("b"))
        trancher((message_de("b")["id"], "envoyer", f"Avec {cle}"))
        verifier("9. une valeur à forme de secret écrite en corrigeant est masquée, au fil comme au journal",
                 finis("b", nb + 1) and cle not in tours("b")[-1].instruction and attendre(lambda: guetteur.journal.lire()[-1]["statut"] == "envoye")
                 and cle not in json.dumps(guetteur.journal.lire()))
        verifier("9. rien n'est écrit dans le coffre",
                 not subprocess.run(["git", "-C", coffre, "status", "--porcelain"], capture_output=True, text=True).stdout)
    finally:
        srv.shutdown()
        srv.server_close()
        faux.serveur.shutdown()
        os.environ.clear()
        os.environ.update(avant)
        shutil.rmtree(racine, ignore_errors=True)


if __name__ == "__main__":
    principal()
    print(f"\n{len(ECHECS)} échec(s)")
    sys.exit(1 if ECHECS else 0)
