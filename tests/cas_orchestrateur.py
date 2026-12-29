"""Les cas du cycle de l'orchestrateur (O4b ; US-116, US-117, US-123), lancés par
`test_registre_impose.py` : vrai serveur de l'interface, vrai dépôt Git jetable,
faux serveur de modèles dont chaque réponse est écrite ici. Le fil de fond est
éteint : chaque passe est appelée à la main."""

import contextlib
import http.client
import io
import json
import os
import shutil
import subprocess
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


class FauxModele:
    """`repondre(corps)` rend un texte, ou un entier : le code HTTP du refus."""

    def __init__(self):
        self.corps, self.repondre, self.ensemble, self.pic = [], lambda c: '{"messages": []}', 0, 0
        faux, verrou = self, threading.Lock()

        class G(BaseHTTPRequestHandler):
            def do_GET(self):
                brut = json.dumps({"data": [{"id": "petit"}, {"id": "grand"}]}).encode()
                self.send_response(200)
                self.send_header("Content-Length", str(len(brut)))
                self.end_headers()
                self.wfile.write(brut)

            def do_POST(self):
                corps = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                with verrou:
                    faux.corps.append(corps)
                    faux.ensemble += 1
                    faux.pic = max(faux.pic, faux.ensemble)
                try:
                    r = faux.repondre(corps)
                finally:
                    with verrou:
                        faux.ensemble -= 1
                self.send_response(r if isinstance(r, int) else 200)
                self.end_headers()
                if isinstance(r, int):
                    self.wfile.write(b'{"error": {"message": "format inconnu"}}')
                    return
                with contextlib.suppress(OSError):
                    for i in range(0, len(r), 500):
                        self.wfile.write(b"data: " + json.dumps({"choices": [{"delta": {"content": r[i:i + 500]}}]}).encode() + b"\n\n")
                    self.wfile.write(b"data: [DONE]\n\n")

            def log_message(self, *a):
                pass

        self.serveur = ThreadingHTTPServer(("127.0.0.1", 0), G)
        threading.Thread(target=self.serveur.serve_forever, daemon=True).start()
        self.url = f"http://127.0.0.1:{self.serveur.server_address[1]}/v1"


def message(n=1, texte="Reprends l'étape.", cause="Étape commitée."):
    return json.dumps({"messages": [{"carnet": n, "texte": texte, "cause": cause}]})


def lancer(verifier):
    racine = tempfile.mkdtemp(prefix="obsia-o4b-")
    coffre, donnees = os.path.join(racine, "coffre"), os.path.join(racine, "donnees")
    os.makedirs(os.path.join(coffre, "OBSIA", "IA", "agents"))
    os.makedirs(donnees)
    with open(os.path.join(coffre, "OBSIA", "IA", "agents", "assistant.md"), "w", encoding="utf-8") as f:
        f.write("---\nname: assistant\ndescription: a\nread_only: true\n---\n\nFiche.\n")
    faux = FauxModele()

    def git(*a):
        subprocess.run(["git", "-C", coffre, "-c", "user.name=t", "-c", "user.email=t@t", "-c", "core.hooksPath=/dev/null", *a],
                       capture_output=True, check=True)

    def carnet(projet, nom, etape="", statut="en cours", journal=""):
        chemin = f"PROJETS/{projet}/carnets/{nom}.md"
        os.makedirs(os.path.dirname(os.path.join(coffre, chemin)), exist_ok=True)
        with open(os.path.join(coffre, chemin), "w", encoding="utf-8") as f:
            f.write(f"---\ntitre: Titre {nom}\nprojet: {projet}\nagent: assistant\nstatut: {statut}\n---\n\n{journal}\n\n"
                    + (f"**Étape en cours** : {etape}\n" if etape else "Rien.\n"))
        git("add", "-A")
        git("commit", "-qm", nom)
        return chemin

    git("init", "-q")
    A = carnet("suivi", "a", "ÉTAPE-A0")
    B = carnet("suivi", "b", "ÉTAPE-B0")
    carnet("autre", "z", "ÉTAPE-Z0")
    avant = dict(os.environ)
    os.environ.update({"OBSIA_UI_TOKEN": "j", "OBSIA_VAULT_PATH": coffre, "OBSIA_UI_HOST": "127.0.0.1", "OBSIA_UI_PORT": "0",
                       "OBSIA_UI_DATA": donnees, "HOME": racine, "OBSIA_UI_PAS_ORCHESTRATEUR": "0",
                       "OBSIA_UI_OPENAI_BASE_URL": faux.url, "OBSIA_UI_OPENAI_API_KEY": "bonne-cle"})
    from obsia_ui import config, configuration_projets, orchestrateur, orchestration, server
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

    def passe():
        """Une passe ; rend les lignes de journal qu'elle a ajoutées, dans l'ordre."""
        nb, vus = len(guetteur.journal.lire()), len(faux.corps)
        guetteur.passer()
        return guetteur.journal.lire()[nb:], faux.corps[vus:]

    def niveau(projet, valeur, **plus):
        return appel("POST", "/projets/configuration", {"projet": projet, "niveau": valeur, **plus})[0]

    try:
        # -- le choix du modèle ------------------------------------------------------
        code, r = appel("GET", "/orchestrateur")
        verifier("O4b. aucun modèle par défaut, les fournisseurs directs proposés, aucun pont ACP",
                 code == 200 and r["moteur"]["outil"] == "" and [o["id"] for o in r["outils"]] == ["openai_compat"], str(r))
        niveau("suivi", "observateur")
        carnet("suivi", "a", "ÉTAPE-SANS-MODÈLE")
        verifier("O4b. sans modèle choisi : aucun cycle", passe() == ([], []))
        st, f = appel("POST", "/fournisseurs", {"nom": "Lointain", "adresse": "https://modeles.example.org/v1", "cle": "x" * 20})
        lointain = "enregistre:" + str((f.get("fournisseur") or f).get("id", ""))
        r = appel("GET", "/orchestrateur")[1]
        verifier("O4b. un fournisseur enregistré s'y ajoute, dit en ligne ; le local non",
                 {o["id"]: o["en_ligne"] for o in r["outils"]} in ({"openai_compat": False, lointain: True}, {"openai_compat": False}), f"{st} {f} {r['outils']}")
        for mauvais in ({}, {"outil": "acp:claude", "modele": "x"}, {"outil": "inconnu", "modele": "x"}, {"outil": "openai_compat", "modele": " "},
                        {"outil": "openai_compat", "modele": 3}, {"outil": ["openai_compat"], "modele": "x"}, {"outil": "openai_compat", "modele": "x" * 201}):
            code, r = appel("POST", "/orchestrateur", mauvais)
            verifier(f"O4b. modèle refusé : {str(mauvais)[:60]} (400)", code == 400 and r.get("erreur"), f"{code} {r}")
        code, r = appel("POST", "/orchestrateur", {"outil": "openai_compat", "modele": "petit"})
        verifier("O4b. le modèle se choisit et se garde", code == 200 and (r["moteur"]["outil"], r["moteur"]["modele"]) == ("openai_compat", "petit"), str(r))
        appel("POST", "/orchestration", {"active": False})
        appel("POST", "/orchestration", {"active": True})
        verifier("O4b. l'interrupteur ne l'efface pas", appel("GET", "/orchestrateur")[1]["moteur"]["modele"] == "petit")

        # -- la première passe pose le point de départ ---------------------------------
        verifier("O4b. première passe : rien n'est rejoué du passé", passe() == ([], []))

        # -- un commit, un cycle -------------------------------------------------------
        sa = magasin.creer("assistant", "openai_compat", "petit", chantier=A)
        faux.repondre = lambda c: message()
        faux_cle = "sk-" + "aB3dE5fG7hJ9kL1mN3pQ5rS7tU9vW1xY"
        carnet("suivi", "a", "ÉTAPE-A1", journal=f"- 2026-12-27 — vieux.\n- 2026-12-28 — DERNIÈRE-ENTRÉE clé {faux_cle}")
        lignes, corps = passe()
        verifier("O4b. un commit portant une étape : un cycle, un message, une ligne",
                 len(corps) == 1 and [(l["statut"], l["evenement"], l["carnet"], l["conversation"], l["texte"], l["cause"], l["niveau"], l["modele"]) for l in lignes]
                 == [("propose", "etape", A, sa.id, "Reprends l'étape.", "Étape commitée.", "observateur", "petit")], f"{len(corps)} {lignes}")
        envoi = json.dumps(corps[0], ensure_ascii=False) if corps else ""
        verifier("O4b. l'entrée porte l'étape, la dernière entrée et la file, rien du projet non suivi",
                 all(x in envoi for x in ("ÉTAPE-A1", "DERNIÈRE-ENTRÉE", "ÉTAPE-B0")) and "ÉTAPE-Z0" not in envoi and "vieux" not in envoi, envoi[:1500])
        verifier("O4b. … le schéma est imposé, sans outil ni historique",
                 corps and corps[0].get("response_format", {}).get("type") == "json_schema" and "tools" not in corps[0] and len(corps[0]["messages"]) == 2)
        verifier("O4b. … une valeur à forme de secret est masquée", faux_cle not in envoi)
        verifier("O4b. aucune conversation ne reçoit de tour", all(not s.tours for s in magasin.lister()))
        verifier("O4b. le même commit revu : rien", passe() == ([], []))
        carnet("suivi", "a", "")
        verifier("O4b. un commit sans étape : rien", passe() == ([], []))
        carnet("autre", "z", "ÉTAPE-Z1")
        verifier("O4b. un projet non suivi : rien", passe() == ([], []))
        N = carnet("suivi", "neuf", "ÉTAPE-NEUVE")
        lignes, _ = passe()
        verifier("O4b. un carnet né dans un projet suivi compte", [l["evenement"] for l in lignes] == ["etape"] and "carnet" in lignes[0], str(lignes))
        carnet("suivi", "neuf", "ÉTAPE-NEUVE", statut="clos")
        faux.repondre = lambda c: '{"messages": []}'
        lignes, _ = passe()
        verifier("O4b. carnet clos : un cycle ; aucun message à envoyer se dit aussi",
                 [(l["evenement"], l["statut"], l["carnet"]) for l in lignes] == [("carnet_clos", "aucun", N)], str(lignes))
        verifier("O4b. … une seule fois", passe() == ([], []))

        # -- deux points clés, jamais en parallèle -------------------------------------
        def lent(c):
            time.sleep(0.2)
            return '{"messages": []}'
        faux.repondre, faux.pic = lent, 0
        carnet("suivi", "a", "ÉTAPE-A2")
        carnet("suivi", "b", "ÉTAPE-B2")
        nb = len(faux.corps)
        fils = [threading.Thread(target=guetteur.passer) for _ in range(3)]
        for f in fils:
            f.start()
        for f in fils:
            f.join()
        verifier("O4b. deux points clés, trois passes à la fois : deux cycles, l'un après l'autre",
                 len(faux.corps) - nb == 2 and faux.pic == 1, f"{len(faux.corps) - nb} cycles, {faux.pic} à la fois")

        # -- l'agent travaille : l'étape attend -----------------------------------------
        t = magasin.demarrer_tour(sa, "travaille")
        carnet("suivi", "a", "ÉTAPE-A3")
        verifier("O4b. commit pendant un tour : le cycle attend la fin du tour", passe() == ([], []))
        magasin.terminer_tour(sa, t, erreur="panne")
        lignes, corps = passe()
        verifier("O4b. … puis part ; une conversation en erreur est un point clé",
                 sorted(l["evenement"] for l in lignes) == ["erreur", "etape"] and len(corps) == 2, str(lignes))
        verifier("O4b. … une seule fois", passe() == ([], []))
        t = magasin.demarrer_tour(sa, "carte")
        t.permission = {"statut": "en_attente"}
        magasin.terminer_tour(sa, t)
        lignes, _ = passe()
        verifier("O4b. une carte qui attend est un point clé", [l["evenement"] for l in lignes] == ["attente"], str(lignes))
        t.permission = {"statut": "accordee"}
        verifier("O4b. la carte tranchée : rien", passe() == ([], []))
        t.permission = {"statut": "en_attente"}
        lignes, _ = passe()
        verifier("O4b. une seconde carte du même tour est un nouveau point clé", [l["evenement"] for l in lignes] == ["attente"], str(lignes))
        t.permission = {"statut": "accordee"}
        passe()

        # -- l'agent finit son tour par une question (O5) ----------------------------------
        def tour(reponse, **plus):
            t = magasin.demarrer_tour(sa, "suite")
            t.reponse = reponse
            magasin.terminer_tour(sa, t, **plus)
        tour("Tout est vert.")
        verifier("O5. un tour fini sans question : rien", passe() == ([], []))
        tour("DÉBUT-ANCIEN " + "x" * 900 + f"\n\nLa PR est ouverte, clé {faux_cle}. Je lance la relecture ?")
        faux.repondre = lambda c: message()
        lignes, corps = passe()
        envoi = json.dumps(corps, ensure_ascii=False)
        verifier("O5. une question en fin de tour est un point clé", [l["evenement"] for l in lignes] == ["question"], str(lignes))
        verifier("O5. … l'entrée porte la fin de la réponse, bornée et masquée",
                 "Je lance la relecture ?" in envoi and "DÉBUT-ANCIEN" not in envoi and faux_cle not in envoi, envoi[-1500:])
        verifier("O5. … et les accords permanents de départ", all(a in envoi for a in orchestration.ACCORDS_DEFAUT), envoi[-1500:])
        verifier("O5. … une seule fois", passe() == ([], []))
        verifier("O5. … redémarrage compris", orchestrateur.Guetteur(srv.dependances)._observer() == [])
        tour("On garde le bleu ? " + "x" * 900)
        verifier("O5. une question loin de la fin n'en est pas une", passe() == ([], []))
        tour("Voir https://exemple.org/?page=2 et `a ? b : c`.")
        verifier("O5. un « ? » d'adresse ou de code non plus", passe() == ([], []))
        tour("```\n" + "x = 1\n" * 150 + "```\nLe code est prêt, je le teste ?")
        faux.repondre = lambda c: '{"messages": []}'
        lignes, _ = passe()
        verifier("O5. une question après un long bloc de code est vue", [l["evenement"] for l in lignes] == ["question"], str(lignes))
        faux.repondre = lambda c: message()
        tour("Je continue ?")
        carnet("suivi", "a", "ÉTAPE-ET-QUESTION")
        lignes, corps = passe()
        verifier("O5. étape commitée et question du même tour : un seul cycle, qui porte la question",
                 [l["evenement"] for l in lignes] == ["question"] and "Je continue ?" in json.dumps(corps, ensure_ascii=False) and passe() == ([], []), str(lignes))
        tour("Arrêté ?", arrete=True)
        verifier("O5. un tour que la personne a arrêté n'attend pas de réponse", passe() == ([], []))
        with open(os.path.join(donnees, orchestrateur.VUS), encoding="utf-8") as f:
            ancien = json.load(f)
        ancien["carnets"][A].pop("question", None)
        tour("Ancienne question ?")
        with open(os.path.join(donnees, orchestrateur.VUS), "w", encoding="utf-8") as f:
            json.dump(ancien, f)
        verifier("O5. un « déjà vu » d'avant O5 ne rejoue pas les vieilles questions", passe() == ([], []))

        # -- les accords permanents ---------------------------------------------------------
        r = appel("GET", "/orchestrateur")[1]
        verifier("O5. la page reçoit les accords", r.get("accords") == list(orchestration.ACCORDS_DEFAUT), str(r.get("accords")))
        code, r = appel("POST", "/orchestrateur", {"accords": ["  Lancer les tests.  ", ""]})
        verifier("O5. les accords se règlent, sans toucher au modèle",
                 code == 200 and r["accords"] == ["Lancer les tests."] and r["moteur"]["modele"] == "petit", str(r)[:300])
        appel("POST", "/orchestrateur", {"outil": "openai_compat", "modele": "petit"})
        appel("POST", "/orchestration", {"active": True})
        verifier("O5. … et le modèle, l'interrupteur ne les effacent pas", appel("GET", "/orchestrateur")[1]["accords"] == ["Lancer les tests."])
        tour("Je lance les tests ?")
        _, corps = passe()
        envoi = json.dumps(corps, ensure_ascii=False)
        verifier("O5. le cycle suit les accords réglés, eux seuls", "Lancer les tests." in envoi and orchestration.ACCORDS_DEFAUT[0] not in envoi, envoi[-900:])
        for mauvais in ("x", [3], ["x" * 201], ["x"] * 11, ["deux\nlignes"], None):
            code, _ = appel("POST", "/orchestrateur", {"accords": mauvais})
            verifier(f"O5. accords refusés : {str(mauvais)[:30]} (400)", code == 400 and appel("GET", "/orchestrateur")[1]["accords"] == ["Lancer les tests."])
        verifier("O5. aucun accord : la liste peut être vide", appel("POST", "/orchestrateur", {"accords": []})[1].get("accords") == [])
        appel("POST", "/orchestrateur", {"accords": list(orchestration.ACCORDS_DEFAUT)})
        neuf = orchestration.Interrupteur(os.path.join(donnees, "installation-neuve"))
        neuf.regler(True)
        verifier("O5. sur une installation neuve, l'interrupteur garde les accords de départ", neuf.accords() == list(orchestration.ACCORDS_DEFAUT), str(neuf.accords()))
        reglage = guetteur.interrupteur.chemin
        with open(reglage, encoding="utf-8") as f:
            bon = f.read()
        for nom, reparer in (("l'interrupteur", lambda: guetteur.interrupteur.regler(True)),
                             ("le modèle", lambda: guetteur.interrupteur.regler_moteur("openai_compat", "petit"))):
            with open(reglage, "w", encoding="utf-8") as f:
                f.write("{cassé")
            reparer()
            verifier(f"O5. un réglage illisible réparé par {nom} ne rend aucun accord de lui-même", guetteur.interrupteur.accords() == [], str(guetteur.interrupteur.accords()))
        with open(reglage, "w", encoding="utf-8") as f:
            f.write(bon)

        # -- un carnet illisible un instant, sans commit ----------------------------------
        with open(os.path.join(coffre, B), encoding="utf-8") as f:
            intact = f.read()
        with open(os.path.join(coffre, B), "w", encoding="utf-8") as f:
            f.write("")
        verifier("O4b. un carnet à moitié écrit : rien", passe() == ([], []))
        with open(os.path.join(coffre, B), "w", encoding="utf-8") as f:
            f.write(intact)
        verifier("O4b. … ni à son retour, faute de commit", passe() == ([], []))

        # -- un fournisseur interdit, écrit à la main dans le fichier ----------------------
        from obsia_ui.gestionnaire import commun
        from obsia_ui.providers.base import FournisseurMalConfigure
        construits, vrai = [], commun._construire_fournisseur

        def espion(config_, outil, *a, **k):
            construits.append(outil)
            raise FournisseurMalConfigure("espion")
        commun._construire_fournisseur = espion
        try:
            for interdit in ("acp", "acp:claude"):
                guetteur.interrupteur.regler_moteur(interdit, "claude")
                carnet("suivi", "b", f"ÉTAPE-{interdit}")
                lignes, _ = passe()
                verifier(f"O4b. un agent en ligne de commande réglé à la main ({interdit}) n'est jamais lancé, et se dit",
                         not construits and [l["statut"] for l in lignes] == ["echec"], f"{construits} {lignes}")
        finally:
            commun._construire_fournisseur = vrai
        # Écrit tel que le panneau le range : y passer demanderait `sops` pour la clé.
        with open(os.path.join(donnees, "fournisseurs.json"), "w", encoding="utf-8") as f:
            json.dump({"fournisseurs": [{"id": "panneau", "nom": "Du panneau", "adresse": faux.url}]}, f)
        code, r = appel("POST", "/orchestrateur", {"outil": "enregistre:panneau", "modele": "grand"})
        faux.repondre = lambda c: message()
        carnet("suivi", "b", "ÉTAPE-PANNEAU")
        lignes, corps = passe()
        verifier("O4c. un fournisseur enregistré au panneau fait tourner un cycle entier",
                 code == 200 and [c["model"] for c in corps] == ["grand"] and [l["statut"] for l in lignes] == ["propose"], f"{code} {r.get('erreur')} {lignes}")
        guetteur.interrupteur.regler_moteur("openai_compat", "petit")

        # -- ce que le modèle rend de travers -------------------------------------------
        def essai(nom, reponse, n=[10]):
            n[0] += 1
            faux.repondre = reponse if callable(reponse) else lambda c: reponse
            carnet("suivi", "b", f"ÉTAPE-B{n[0]}")
            return passe()

        for nom, reponse in (("du texte", "Je propose de relancer."), ("un objet sans messages", "{}"), ("un tableau", "[]"),
                             ("un carnet inconnu", message(99)), ("un carnet booléen", message(True)), ("un texte vide", message(texte="  ")),
                             ("un texte trop long", message(texte="x" * 2001)), ("un champ de trop", '{"messages": [{"carnet": 1, "texte": "a", "cause": "b", "envoyer": true}]}'),
                             ("onze messages", json.dumps({"messages": [{"carnet": 1, "texte": "a", "cause": "b"}] * 11})),
                             ("une réponse sans fin", "x" * 60000)):
            lignes, _ = essai(nom, reponse)
            verifier(f"O4b. hors schéma ({nom}) : cycle en échec, dit, aucun message",
                     [l["statut"] for l in lignes] == ["echec"] and lignes[0]["cause"] and not lignes[0]["texte"], str(lignes)[:300])
        lignes, corps = essai("schéma refusé", lambda c: 400 if "response_format" in c else "```json\n" + message() + "\n```")
        verifier("O4b. un fournisseur qui refuse le schéma : redemandé sans, la réponse reste vérifiée",
                 len(corps) == 2 and "response_format" not in corps[1] and [l["statut"] for l in lignes] == ["propose"], f"{len(corps)} {lignes}")
        lignes, corps = essai("panne", 500)
        verifier("O4b. modèle en panne : échec dit, sans insister", len(corps) == 1 and [l["statut"] for l in lignes] == ["echec"], str(lignes))
        verifier("O4b. … ni à la passe suivante", passe() == ([], []))

        # -- la file d'attente ------------------------------------------------------------
        C = carnet("urgent", "c", "ÉTAPE-C")
        niveau("urgent", "observateur", priorite=9)
        niveau("suivi", "observateur", priorite=2, carnets_actifs_max=1)
        file = guetteur.file_d_attente()
        verifier("O4b. la file suit la priorité du projet, puis l'urgence", [f["carnet"] for f in file][0] == C and {f["carnet"] for f in file} == {A, B, C}, str(file))
        verifier("O4b. … et le nombre de carnets actifs au plus", [f["actif"] for f in file if f["projet"] == "suivi"] == [True, False], str(file))

        code, r = appel("GET", "/orchestrateur")
        verifier("O4c. la page reçoit les projets suivis, la plus haute priorité d'abord, et eux seuls",
                 code == 200 and r.get("projets") == [{"projet": "urgent", "niveau": "observateur", "priorite": 9, "carnets_actifs_max": None},
                                                      {"projet": "suivi", "niveau": "observateur", "priorite": 2, "carnets_actifs_max": 1}]
                 and r.get("projets_erreur") == "", str(r.get("projets")))
        verifier("O4c. … et la file du cycle, dans le même ordre, avec ce que le modèle en reçoit au plus",
                 r.get("file") == file and r.get("file_max") == orchestrateur.FILE_MAX, str(r.get("file")))
        appel("POST", "/orchestration", {"active": False})
        nb = len(faux.corps)
        verifier("O4c. … même éteint : la file se regarde sans qu'un cycle parte",
                 appel("GET", "/orchestrateur")[1].get("file") == file and len(faux.corps) == nb)
        lectures, vrai = [], guetteur.projets.suivis

        def une_fois():
            lectures.append(1)
            if len(lectures) > 1:
                raise configuration_projets.ConfigurationIllisible("illisible à la seconde lecture")
            return vrai()
        guetteur.projets.suivis = une_fois
        try:
            r = appel("GET", "/orchestrateur")[1]
        finally:
            guetteur.projets.suivis = vrai
        verifier("O4c. … projets et file viennent d'une seule lecture : ils ne se contredisent pas",
                 len(lectures) == 1 and len(r.get("projets") or []) == 2 and r.get("file") == file, f"{len(lectures)} {r.get('file')}")

        def casse(session):
            raise RuntimeError("état cassé")
        guetteur._etat, sa_chantier = casse, magasin.creer("assistant", "openai_compat", "petit", chantier=C)
        try:
            with contextlib.redirect_stderr(io.StringIO()):
                code, r = appel("GET", "/orchestrateur")
        finally:
            del guetteur._etat
            magasin.supprimer(sa_chantier.id)
        verifier("O4c. une file qui ne se calcule pas se dit, et laisse le modèle et le journal accessibles",
                 code == 200 and r["moteur"]["modele"] == "petit" and r["journal"] and r["file"] == [] and r.get("file_erreur"), f"{code} {str(r)[:300]}")
        appel("POST", "/orchestration", {"active": True})

        # -- interrupteur et niveau pendant un cycle -----------------------------------------
        passe()

        def eteindre(c):
            appel("POST", "/orchestration", {"active": False})
            return message()
        faux.repondre = eteindre
        carnet("suivi", "a", "ÉTAPE-A8")
        carnet("suivi", "b", "ÉTAPE-B8")
        lignes, corps = passe()
        verifier("O4b. éteint pendant un cycle : il finit, le suivant ne part pas", len(corps) == 1 and len(lignes) == 1, f"{len(corps)} {lignes}")
        verifier("O4b. éteint : aucun cycle", passe() == ([], []))
        appel("POST", "/orchestration", {"active": True})

        def changer(c):
            niveau("suivi", "non_suivi")
            return message()
        faux.repondre = changer
        lignes, corps = passe()
        verifier("O4b. rallumé, il reprend ce qui attendait ; le cycle garde le niveau lu à son entrée",
                 len(corps) == 1 and [l["niveau"] for l in lignes] == ["observateur"], f"{len(corps)} {lignes}")
        verifier("O4b. plus suivi : plus rien", passe() == ([], []))
        niveau("suivi", "observateur")
        faux.repondre = lambda c: '{"messages": []}'
        verifier("O4b. suivi de nouveau : on repart de maintenant", passe() == ([], []))

        # -- redémarrage, rafale, journal ---------------------------------------------------
        autre = orchestrateur.Guetteur(srv.dependances)
        carnet("suivi", "a", "ÉTAPE-A9")
        nb = len(faux.corps)
        passe()
        autre.passer()
        verifier("O4b. ce qui est vu survit à un redémarrage", len(faux.corps) - nb == 1, str(len(faux.corps) - nb))
        for i in range(50):
            carnet("suivi", "a", f"RAFALE-{i}")
        lignes, corps = passe()
        verifier("O4b. cinquante commits d'un carnet : un cycle, sur le dernier", len(corps) == 1 and "RAFALE-49" in json.dumps(corps[0]), str(len(corps)))
        r = appel("GET", "/orchestrateur")[1]
        verifier("O4b. la page reçoit le journal, le plus récent d'abord", r["journal"] and r["journal"][0]["instant"] >= r["journal"][-1]["instant"] and len(r["journal"]) <= 50)
        with open(guetteur.journal.chemin, "a", encoding="utf-8") as f:
            f.write("{ cassé\n")
        verifier("O4b. une ligne de journal cassée n'empêche rien", appel("GET", "/orchestrateur")[0] == 200)
        with open(guetteur.journal.chemin, "w", encoding="utf-8") as f:
            f.write('{"statut": "aucun"}\n' * (orchestrateur.LIGNES_MAX + 5))
        guetteur.journal.noter([{"instant": 9.0, "statut": "echec"}])
        verifier("O4b. le journal est borné, la dernière ligne gardée", len(guetteur.journal.lire()) == orchestrateur.LIGNES_MAX and guetteur.journal.lire()[-1]["statut"] == "echec")
        verifier("O4b. … et n'appartient qu'à son propriétaire", oct(os.stat(guetteur.journal.chemin).st_mode)[-3:] == "600")
        with open(os.path.join(donnees, orchestrateur.VUS), "w", encoding="utf-8") as f:
            f.write("{ cassé")
        carnet("suivi", "a", "ÉTAPE-VUS-CASSÉ")
        verifier("O4b. « déjà vu » illisible : on repart de maintenant, sans rejouer le passé", passe() == ([], []))
        carnet("suivi", "a", "ÉTAPE-VUS-REPRIS")
        verifier("O4b. … et le commit suivant compte", len(passe()[1]) == 1)
        with open(os.path.join(donnees, "configuration-projets.json"), "w", encoding="utf-8") as f:
            f.write("{ cassé")
        verifier("O4b. une configuration illisible : aucun cycle, aucune erreur", passe() == ([], []))
        code, r = appel("GET", "/orchestrateur")
        verifier("O4c. … que la page dit, au lieu d'annoncer « aucun projet suivi »",
                 code == 200 and r.get("projets") == [] and r.get("file") == [] and "illisible" in r.get("projets_erreur", ""), str(r)[:400])
        verifier("O4b. rien n'est écrit dans le coffre",
                 not subprocess.run(["git", "-C", coffre, "status", "--porcelain"], capture_output=True, text=True).stdout)
    finally:
        srv.shutdown()
        srv.server_close()
        faux.serveur.shutdown()
        os.environ.clear()
        os.environ.update(avant)
        shutil.rmtree(racine, ignore_errors=True)
