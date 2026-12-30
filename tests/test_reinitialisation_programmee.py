"""La réinitialisation programmée (O3b ; US-114, US-115).

Au-delà du seuil réglé pour le projet, au premier commit du carnet portant
« Étape en cours » qui suit, une fois le tour fini, l'agent repart dans une
session neuve qui ne reçoit que le bloc carnet. Le fil reste, une ligne marque
la coupure avec le commit. Faux pont ACP, vrai dépôt Git jetable.

Usage : python3 tests/test_reinitialisation_programmee.py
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

os.environ.setdefault("OBSIA_UI_ENV_AGENTS", "FAKE_ACP_*")
ICI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(ICI))

ECHECS = []
CARNET = "PROJETS/essai/carnets/2026-12-28-essai.md"
FENETRE = 200000


def verifier(nom, condition, detail=""):
    print(f"[{'OK ' if condition else 'ÉCHEC'}] {nom}" + (f" — {detail}" if detail and not condition else ""))
    if not condition:
        ECHECS.append(nom)


def main():
    racine = tempfile.mkdtemp(prefix="obsia-o3b-")
    coffre, donnees, binaires = (os.path.join(racine, d) for d in ("coffre", "donnees", "bin"))
    evenements, conduite = os.path.join(racine, "evenements.jsonl"), os.path.join(racine, "conduite.json")
    for d in (os.path.join(coffre, "OBSIA", "IA", "agents"), os.path.join(coffre, os.path.dirname(CARNET)), donnees, binaires):
        os.makedirs(d)
    with open(os.path.join(coffre, "OBSIA", "IA", "agents", "assistant.md"), "w", encoding="utf-8") as f:
        f.write("---\nname: assistant\ndescription: l'agent\nread_only: true\n---\n\nFiche.\n")

    def git(*a):
        return subprocess.run(["git", "-C", coffre, "-c", "user.name=t", "-c", "user.email=t@t", "-c", "core.hooksPath=/dev/null", *a],
                              capture_output=True, text=True, check=True).stdout.strip()

    def commiter(texte, etape=True, statut="en cours"):
        with open(os.path.join(coffre, CARNET), "w", encoding="utf-8") as f:
            f.write(f"---\ntitre: Essai\nprojet: essai\nagent: assistant\nstatut: {statut}\n---\n\n# Essai\n\n"
                    + (f"**Étape en cours** : {texte}\n" if etape else f"{texte}\n"))
        git("add", "-A")
        git("commit", "-qm", "carnet")
        return git("rev-parse", "HEAD")

    def conduire(part, lent=0):
        with open(conduite, "w", encoding="utf-8") as f:
            json.dump({"used": FENETRE * part // 100, "lent": lent}, f)

    git("init", "-q")
    commiter("ÉTAPE-DE-DÉPART")
    conduire(10)
    with open(os.path.join(binaires, "opencode"), "w", encoding="utf-8") as f:
        f.write(f"#!{sys.executable}\nimport os, sys\nos.environ['FAKE_ACP_EVENEMENTS'] = {evenements!r}\n"
                f"os.environ['FAKE_ACP_CONDUITE'] = {conduite!r}\nsys.path.insert(0, {ICI!r})\nimport fake_agent_acp\nfake_agent_acp.main()\n")
    os.chmod(os.path.join(binaires, "opencode"), 0o755)
    os.environ.update({"OBSIA_UI_TOKEN": "j", "OBSIA_VAULT_PATH": coffre, "OBSIA_UI_HOST": "127.0.0.1", "OBSIA_UI_PORT": "0",
                       "OBSIA_UI_DATA": donnees, "HOME": racine, "PATH": binaires + os.pathsep + "/usr/bin:/bin",
                       "OBSIA_UI_OPENAI_BASE_URL": "http://127.0.0.1:1", "OBSIA_UI_OPENAI_API_KEY": "x"})
    from obsia_ui import config, reinitialisation, server, session as module_session
    with contextlib.redirect_stderr(io.StringIO()):
        srv = server.construire_serveur(config.charger())
    threading.Thread(target=srv.serve_forever, daemon=True).start()

    def appel(methode, chemin, corps=None):
        conn = http.client.HTTPConnection("127.0.0.1", srv.server_address[1], timeout=30)
        conn.request(methode, chemin, body=json.dumps(corps).encode() if corps is not None else None,
                     headers={"Content-Type": "application/json", "Authorization": "Bearer j"})
        r = conn.getresponse()
        brut = r.read().decode("utf-8", "replace")
        conn.close()
        return r.status, (json.loads(brut) if brut.startswith("{") else {})

    def etat(sid):
        return appel("GET", f"/sessions/{sid}")[1]

    def lancer(sid, texte):
        avant = len(etat(sid)["tours"])
        appel("POST", f"/sessions/{sid}/tours", {"instruction": texte})
        return avant

    def attendre(sid, avant):
        fin = time.monotonic() + 20
        while time.monotonic() < fin:
            t = etat(sid)["tours"]
            if len(t) > avant and t[-1]["termine"]:
                return t[-1]
            time.sleep(0.03)
        return {}

    def tour(sid, texte):
        return attendre(sid, lancer(sid, texte))

    def lus(nature):
        with open(evenements, encoding="utf-8") as f:
            return [e for e in map(json.loads, filter(str.strip, f)) if e["nature"] == nature]

    def dernier_message():
        return lus("session/prompt")[-1]["texte"]

    def seuil(valeur):
        return appel("POST", "/projets/configuration", {"projet": "essai", "seuil_reinitialisation": valeur})

    def seconde_suivante():
        # Git date ses commits à la seconde : « après le franchissement » se lit à la seconde suivante.
        time.sleep(1.05 - time.time() % 1)

    def coupures(sid):
        return [t["coupure"] for t in etat(sid)["tours"] if t.get("coupure")]

    try:
        _, v = appel("POST", "/versions", {"nom": "assistant (oc)", "agent": "assistant", "outil": "acp:opencode", "modele": ""})
        _, s = appel("POST", "/sessions", {"version": v["id"], "chantier": CARNET})
        sid = s["id"]

        # -- sans seuil, puis sous le seuil ------------------------------------------
        conduire(90)
        tour(sid, "PREMIER-MESSAGE")
        seconde_suivante()
        commiter("ÉTAPE-SANS-SEUIL")
        tour(sid, "Suite.")
        verifier("aucun seuil réglé : rien, même à 90 %", not coupures(sid))
        code, r = seuil(50)
        verifier("le seuil se règle par projet", code == 200 and r.get("seuil_reinitialisation") == 50, f"{code} {r}")
        conduire(10)
        tour(sid, "Sous le seuil.")
        seconde_suivante()
        commiter("ÉTAPE-SOUS-LE-SEUIL")
        tour(sid, "Encore dessous.")
        verifier("sous le seuil, un commit ne coupe rien", not coupures(sid))

        # -- au-dessus : le commit d'avant ne compte pas, ni un commit sans étape ------
        conduire(60)
        tour(sid, "Au-dessus.")
        tour(sid, "Toujours au-dessus.")
        verifier("au-dessus sans commit nouveau : rien (celui d'avant le franchissement ne compte pas)", not coupures(sid))
        verifier("… et la page reçoit le seuil du projet, pour l'alerte", etat(sid)["usage_contexte"].get("seuil_projet") == 50,
                 str(etat(sid)["usage_contexte"]))
        seconde_suivante()
        commiter("Un carnet sans son étape.", etape=False)
        tour(sid, "Commit sans étape.")
        verifier("un commit du carnet sans « Étape en cours » : rien", not coupures(sid))

        # -- l'interrupteur de l'orchestration (O4a, US-123) -----------------------------
        appel("POST", "/orchestration", {"active": False})
        seconde_suivante()
        commiter("ÉTAPE-INTERRUPTEUR-ÉTEINT")
        tour(sid, "Interrupteur éteint.")
        verifier("interrupteur éteint : aucune coupure, et la jauge n'en annonce pas",
                 not coupures(sid) and etat(sid)["usage_contexte"].get("seuil_projet") is None, f"{coupures(sid)} {etat(sid)['usage_contexte']}")
        verifier("… le seuil du projet reste réglé",
                 appel("GET", "/projets/configuration?projet=essai")[1].get("seuil_reinitialisation") == 50)
        appel("POST", "/orchestration", {"active": True})
        tour(sid, "Interrupteur rallumé.")
        verifier("rallumé : le commit fait pendant la coupure ne compte pas, le contexte étant pourtant au-dessus",
                 not coupures(sid) and etat(sid)["usage_contexte"].get("seuil_projet") == 50 and etat(sid)["tours"][-1]["tokens"] == FENETRE * 60 // 100,
                 f"{coupures(sid)} {etat(sid)['usage_contexte']}")
        seconde_suivante()
        conduire(60, lent=2.2)
        avant = lancer(sid, "Éteint en cours de tour.")
        commiter("ÉTAPE-ÉTEINT-PENDANT-LE-TOUR")
        appel("POST", "/orchestration", {"active": False})
        en_vol = not etat(sid)["tours"][-1]["termine"]
        attendre(sid, avant)
        verifier("éteint pendant un tour, après le commit : ce tour ne coupe rien", en_vol and not coupures(sid), f"{en_vol} {coupures(sid)}")
        conduire(60)
        tour(sid, "Un tour entier éteint : le franchissement s'oublie.")
        appel("POST", "/orchestration", {"active": True})
        tour(sid, "Rallumé de nouveau.")
        seconde_suivante()

        # -- la coupure ----------------------------------------------------------------
        commiter("ÉTAPE-INTERMÉDIAIRE")
        sha = commiter("ÉTAPE EXACTE : « au mot près », 100 %.")
        ouvertures, nb = len(lus("session/new")), len(etat(sid)["tours"])
        t = tour(sid, "Le tour qui finit.")
        verifier("deux commits rapprochés : une seule coupure, au dernier, sur le tour fini",
                 coupures(sid) == [t.get("coupure")] and sha[:8] in (t.get("coupure") or ""), str(coupures(sid)))
        verifier("le tour lui-même est complet, sans erreur", t.get("reponse") and not t.get("erreur"), str(t))
        verifier("la jauge repart de la coupure", etat(sid)["usage_contexte"]["tours"] == 0, str(etat(sid)["usage_contexte"]))
        verifier("rien ne part tout seul après la coupure", len(etat(sid)["tours"]) == nb + 1)
        conduire(5)
        t = tour(sid, "MESSAGE-NEUF")
        p = dernier_message()
        verifier("le message suivant ouvre une session neuve", len(lus("session/new")) == ouvertures + 1, str(len(lus("session/new"))))
        verifier("… avec l'étape du carnet au mot près et son chemin", "ÉTAPE EXACTE : « au mot près », 100 %." in p and f"`{CARNET}`" in p, p)
        verifier("… sans aucune transcription", "PREMIER-MESSAGE" not in p and "Le tour qui finit" not in p and "MESSAGE-NEUF" in p, p)
        verifier("… et le fil ne dit ni « relais » ni « sans le contexte »",
                 "relais" not in " ".join(t["avis"]).lower() and "sans le contexte" not in " ".join(t["avis"]), str(t["avis"]))
        verifier("… il dit la vraie raison, pas un redémarrage",
                 "redémarré" not in " ".join(t["avis"]) and "réinitialisé" in " ".join(t["avis"]) and "carnet" in " ".join(t["avis"]), str(t["avis"]))
        verifier("le fil reste entier", etat(sid)["tours"][0]["instruction"] == "PREMIER-MESSAGE")
        tour(sid, "Après.")
        verifier("le bloc carnet ne part qu'une fois", "ÉTAPE EXACTE" not in dernier_message(), dernier_message())

        # -- seuil très bas : une coupure par commit, pas par tour -----------------------
        seuil(1)
        tour(sid, "Seuil bas.")
        tour(sid, "Seuil bas, suite.")
        verifier("seuil déjà dépassé à la reprise : pas de coupure sans commit neuf", len(coupures(sid)) == 1, str(coupures(sid)))

        # -- le contexte redescend (compaction) : on repart de zéro ------------------------
        seuil(50)
        conduire(60)
        tour(sid, "Franchi.")
        conduire(10)
        tour(sid, "Compacté.")
        seconde_suivante()
        commiter("ÉTAPE-APRÈS-COMPACTION")
        seconde_suivante()
        conduire(60)
        tour(sid, "Franchi de nouveau.")
        verifier("redescendu sous le seuil : un commit d'avant le nouveau franchissement ne compte pas", len(coupures(sid)) == 1, str(coupures(sid)))

        # -- le commit tombe pendant le tour ---------------------------------------------
        seuil(50)
        conduire(5)
        tour(sid, "Redescendu.")
        conduire(70, lent=2.6)
        avant = lancer(sid, "Un tour long.")
        fin = time.monotonic() + 10
        while time.monotonic() < fin and etat(sid)["tours"][-1].get("tokens") != FENETRE * 70 // 100:
            time.sleep(0.03)
        seconde_suivante()
        sha = commiter("ÉTAPE-PENDANT-LE-TOUR")
        en_vol = etat(sid)["tours"][-1]
        verifier("jamais au milieu d'un tour", not en_vol["termine"] and not en_vol.get("coupure"), str(en_vol))
        t = attendre(sid, avant)
        verifier("… mais à la fin de celui-ci", sha[:8] in (t.get("coupure") or ""), str(t))

        # -- changer de version entre la coupure et le message suivant : « continuer » garde le bloc
        _, v2 = appel("POST", "/versions", {"nom": "assistant (oc2)", "agent": "assistant", "outil": "acp:opencode", "modele": ""})
        code, r = appel("POST", f"/sessions/{sid}/version", {"version": v2["id"], "reprise": "continuer"})
        conduire(5)
        tour(sid, "AUTRE-VERSION")
        p = dernier_message()
        verifier("autre version, « continuer » : le bloc carnet part quand même, seul",
                 code == 200 and "ÉTAPE-PENDANT-LE-TOUR" in p and "Un tour long." not in p, f"{code} {r.get('erreur')} {p}")

        # -- carnet clos, dépôt absent, modèle sans fenêtre --------------------------------
        conduire(5)
        tour(sid, "Neuf.")
        conduire(80)
        tour(sid, "Au-dessus, encore.")
        seconde_suivante()
        commiter("ÉTAPE-CLOSE", statut="clos")
        tour(sid, "Carnet clos.")
        verifier("un carnet clos ne coupe rien", len(coupures(sid)) == 2, str(coupures(sid)))
        verifier("une fenêtre inconnue ne dépasse jamais", not reinitialisation.depasse(10 ** 9, None, 1)
                 and not reinitialisation.depasse(None, FENETRE, 1) and not reinitialisation.depasse(FENETRE, FENETRE, None))
        verifier("la part exacte compte", reinitialisation.depasse(100000, FENETRE, 50) and not reinitialisation.depasse(99999, FENETRE, 50))
        nu = os.path.join(racine, "nu")
        os.makedirs(nu)
        verifier("un coffre hors dépôt Git : aucun commit, aucune erreur", reinitialisation.commit_d_etape(nu, CARNET, 0) == "")

        # -- un second tour en vol (délégation) ----------------------------------------------
        magasin = module_session.MagasinDeSessions(os.path.join(racine, "autre"))
        s2 = magasin.creer("assistant", "acp", "opencode")
        t1, t2 = magasin.demarrer_tour(s2, "un"), magasin.demarrer_tour(s2, "deux")
        magasin.noter_seuil(s2, True)
        verifier("un autre tour en vol : pas de coupure", not magasin.repartir_au_carnet(s2, t1, "r", "a", "c")
                 and not t1.coupure and not s2.relais_en_attente and s2.seuil_franchi)
        magasin.terminer_tour(s2, t2)
        verifier("seul en vol : la coupure prend, et le franchissement s'oublie",
                 magasin.repartir_au_carnet(s2, t1, "r", "a", "c") and t1.coupure == "c" and s2.debut_contexte == 2 and not s2.seuil_franchi)

        # -- redémarrage ---------------------------------------------------------------
        with open(next(os.path.join(d, f) for d, _, fs in os.walk(donnees) for f in fs if sid in f and f.endswith(".json")), encoding="utf-8") as f:
            relue = module_session.Session.depuis_dict(json.load(f))
        verifier("le franchissement et les coupures survivent à un redémarrage",
                 relue.seuil_franchi > 0 and len([t for t in relue.tours if t.coupure]) == 2, str(relue.seuil_franchi))
    finally:
        with contextlib.suppress(Exception):
            srv.shutdown()
            srv.server_close()
        if os.path.exists(evenements):
            for pid in {e["pid"] for e in lus("session/prompt")}:
                with contextlib.suppress(OSError):
                    os.kill(pid, 9)
        shutil.rmtree(racine, ignore_errors=True)
    print(f"\n{len(ECHECS)} échec(s) : {ECHECS}" if ECHECS else "\nToutes les vérifications passent.")


if __name__ == "__main__":
    main()
    sys.exit(1 if ECHECS else 0)
