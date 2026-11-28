"""Tranche U3 — côté interface : le mode et « Mettre à jour » (cadrage M2, M3).

Un **faux systemctl** rend l'environnement des unités ; le fichier de
réglages, les données et la trace sont jetables. Jamais le vrai déployeur.

  1. l'environnement de l'unité du déployeur se lit variable par variable,
     déséchappé (un chemin peut porter une espace) ;
  2. les gestes se grisent, avec la raison : systemctl absent, timer absent,
     OBSIA_UI_TRACE ou OBSIA_UI_DATA absents, réglages de l'interface
     inconnus, fichier résolu du déployeur différent — les replis du
     déployeur comptent (sans OBSIA_UI_ENV, il prend le .env du clone) ;
  3. écriture du mode : atomique, sur la cible résolue (un lien reste un
     lien), droits gardés, une seule ligne changée, copie datée en 0600,
     relecture de contrôle, commande de restauration ;
  4. refus si le fichier porte encore OBSIA_UI_TOKEN : ni copie, ni écriture ;
  5. la demande : écrite de façon atomique (identifiant, date), puis
     `systemctl --user start --no-block <déployeur>.service` ;
  6. la ligne de trace qui porte **son** identifiant ;
  7. routes : la garde unique d'U2 (confirmation, GET refusé), 409 sans
     voie, GET ?demande=<id> rend sa ligne ou « en attente ».

Usage : python3 tests/test_mise_a_jour_deploiement.py
"""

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

ICI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(ICI))

ECHECS = []


def verifier(nom, condition, detail=""):
    print(f"[{'OK ' if condition else 'ÉCHEC'}] {nom}" + (f" — {detail}" if detail and not condition else ""))
    if not condition:
        ECHECS.append(nom)


def ecrire(chemin, texte, executable=False):
    with open(chemin, "w", encoding="utf-8") as f:
        f.write(texte)
    if executable:
        os.chmod(chemin, 0o755)
    return chemin


def faux_systemctl(racine, environnement, timer="loaded", repertoire="/nulle-part"):
    """Rend `--value` l'Environment de l'unité du déployeur, son
    WorkingDirectory, et le LoadState du timer ; journalise chaque appel."""
    return ecrire(os.path.join(racine, "systemctl"), f"""#!/usr/bin/env bash
printf '%s\\n' "$*" >> {racine}/systemctl.log
case "$*" in
  *"-p Environment --value"*) printf '%s\\n' '{environnement}' ;;
  *"-p WorkingDirectory --value"*) echo '{repertoire}' ;;
  *"-p LoadState --value"*) echo '{timer}' ;;
esac
exit 0
""", True)


def main():
    from obsia_ui import deploiement

    racine = tempfile.mkdtemp(prefix="obsia-u3-interface-")
    try:
        reglages = ecrire(os.path.join(racine, "mon reglage.env"), "OBSIA_UI_HOST=127.0.0.1\n# un commentaire\n")
        os.chmod(reglages, 0o640)
        donnees = os.path.join(racine, "données")
        os.makedirs(donnees)
        trace = ecrire(os.path.join(racine, "trace.md"), "")
        env_unite = (f'"OBSIA_UI_ENV={reglages}" "OBSIA_UI_DATA={donnees}" OBSIA_UI_TRACE={trace} '
                     'PATH=/usr/bin')
        sc = faux_systemctl(racine, env_unite)
        environ = {"OBSIA_UI_ENV": reglages}

        d = deploiement.Deploiement(systemctl=sc, unite="obsia-ui-essai-u3-deploiement", environ=environ)
        lu = d.environnement_unite()
        verifier("l'environnement de l'unité se lit variable par variable, déséchappé",
                 lu.get("OBSIA_UI_ENV") == reglages and lu.get("OBSIA_UI_DATA") == donnees and lu.get("PATH") == "/usr/bin",
                 str(lu))
        e = d.etat()
        verifier("tout est en place : Mettre à jour et le mode sont offerts",
                 e["disponible"] is True and e["mode_modifiable"] is True and e["mode"] == "auto", str(e))

        def raisons(**kw):
            sc2 = faux_systemctl(os.path.join(racine, kw.pop("dossier")), kw.pop("env", env_unite), **kw)
            return deploiement.Deploiement(systemctl=sc2, unite="u", environ=environ).etat()["raisons"]

        for dossier in ("t1", "t2", "t3", "t4", "t5"):
            os.makedirs(os.path.join(racine, dossier))
        verifier("pas de timer installé : grisé, « timer-absent »", raisons(dossier="t1", timer="not-found") == ["timer-absent"])
        verifier("OBSIA_UI_TRACE absent de l'unité : « trace-absente »",
                 raisons(dossier="t2", env=f'"OBSIA_UI_ENV={reglages}" "OBSIA_UI_DATA={donnees}"') == ["trace-absente"])
        verifier("OBSIA_UI_DATA absent : « donnees-absentes »",
                 raisons(dossier="t3", env=f'"OBSIA_UI_ENV={reglages}" OBSIA_UI_TRACE={trace}') == ["donnees-absentes"])
        autre = ecrire(os.path.join(racine, "autre.env"), "")
        verifier("le fichier de réglages résolu du déployeur diffère : « reglages-divergents »",
                 raisons(dossier="t4", env=f'OBSIA_UI_ENV={autre} "OBSIA_UI_DATA={donnees}" OBSIA_UI_TRACE={trace}')
                 == ["reglages-divergents"])
        # Les replis du déployeur : sans OBSIA_UI_ENV, le .env de son clone.
        clone = os.path.join(racine, "clone")
        os.makedirs(clone)
        os.symlink(reglages, os.path.join(clone, ".env"))
        xdg_vide = os.path.join(racine, "xdg-vide")
        os.makedirs(xdg_vide)
        sc5 = faux_systemctl(os.path.join(racine, "t5"),
                             f'"OBSIA_UI_DATA={donnees}" OBSIA_UI_TRACE={trace} XDG_CONFIG_HOME={xdg_vide}',
                             repertoire=clone)
        verifier("sans OBSIA_UI_ENV, le repli du déployeur (.env de son clone) est résolu, pas ignoré",
                 deploiement.Deploiement(systemctl=sc5, unite="u", environ=environ).etat()["raisons"] == [])
        verifier("réglages de l'interface inconnus : « reglages-inconnus »",
                 deploiement.Deploiement(systemctl=sc, unite="u", environ={}).etat()["raisons"] == ["reglages-inconnus"])
        sans_sc = deploiement.Deploiement(systemctl="", unite="u", environ=environ).etat()
        verifier("systemctl absent : « systemctl-introuvable »", sans_sc["raisons"] == ["systemctl-introuvable"], str(sans_sc))
        verifier("… et le mode n'est pas proposé sans fichier comparable", sans_sc["mode_modifiable"] is False, str(sans_sc))

        # 3. Écriture atomique du mode, par un lien.
        lien = os.path.join(racine, "lien.env")
        os.symlink(reglages, lien)
        copie, commande = deploiement.ecrire_mode(lien, "manuel")
        verifier("le mode s'écrit sur la cible résolue : le lien reste un lien",
                 os.path.islink(lien) and deploiement.lire_mode(reglages) == "manuel")
        with open(reglages, encoding="utf-8") as f:
            apres = f.read()
        verifier("une seule ligne change, le reste est intact",
                 apres == "OBSIA_UI_HOST=127.0.0.1\n# un commentaire\nOBSIA_UI_MISE_A_JOUR=manuel\n", repr(apres))
        verifier("les droits du fichier sont gardés", stat.S_IMODE(os.stat(reglages).st_mode) == 0o640,
                 oct(os.stat(reglages).st_mode))
        verifier("la copie datée est à côté, en 0600, avec l'ancien contenu",
                 os.path.dirname(copie) == racine and stat.S_IMODE(os.stat(copie).st_mode) == 0o600
                 and open(copie, encoding="utf-8").read() == "OBSIA_UI_HOST=127.0.0.1\n# un commentaire\n", copie)
        verifier("la commande de restauration se fait à la main, sans l'interface",
                 commande.startswith("cp ") and copie in commande and reglages in commande, commande)
        deploiement.ecrire_mode(reglages, "auto")
        verifier("changer encore remplace la ligne, sans en ajouter",
                 open(reglages, encoding="utf-8").read().count("OBSIA_UI_MISE_A_JOUR=") == 1
                 and deploiement.lire_mode(reglages) == "auto")
        restes = [n for n in os.listdir(racine) if n.startswith(".obsia-mode-")]
        verifier("aucun fichier temporaire ne reste", not restes, str(restes))

        # 4. Refus si un secret y est encore.
        secret = ecrire(os.path.join(racine, "secret.env"), "OBSIA_UI_TOKEN=abc123\n")
        avant = set(os.listdir(racine))
        try:
            deploiement.ecrire_mode(secret, "manuel")
            refuse = False
        except deploiement.RefusMode as exc:
            refuse = exc.code == "secret-non-migre"
        verifier("un fichier qui porte OBSIA_UI_TOKEN : refus, ni copie ni écriture",
                 refuse and set(os.listdir(racine)) == avant and open(secret).read() == "OBSIA_UI_TOKEN=abc123\n")
        sc_s = faux_systemctl(os.path.join(racine, "t1"), f'"OBSIA_UI_ENV={secret}" "OBSIA_UI_DATA={donnees}" OBSIA_UI_TRACE={trace}')
        e = deploiement.Deploiement(systemctl=sc_s, unite="u", environ={"OBSIA_UI_ENV": secret}).etat()
        verifier("… et le mode n'est pas proposé, Mettre à jour l'est toujours",
                 e["disponible"] and not e["mode_modifiable"] and "secret-non-migre" in e["raisons_mode"], str(e))

        # --- Relecture de #301 -------------------------------------------
        # C. Le mode ne dépend que du fichier de réglages ; la commande d'installation se dit.
        sc_c = faux_systemctl(os.path.join(racine, "t2"), f'"OBSIA_UI_ENV={reglages}" OBSIA_UI_TRACE={trace}')
        e = deploiement.Deploiement(systemctl=sc_c, unite="u", environ=environ).etat()
        verifier("un déployeur sans OBSIA_UI_DATA grise Mettre à jour, pas le mode",
                 e["disponible"] is False and e["mode_modifiable"] is True and e["raisons_mode"] == [], str(e))
        attendue = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(deploiement.__file__))),
                                "deploiement", "deployer.sh") + " installer-timer"
        verifier("une raison qui se règle en réinstallant le timer affiche la commande",
                 e.get("commande_installation") == attendue, str(e.get("commande_installation")))
        verifier("tout en place : aucune commande à afficher", d.etat().get("commande_installation") is None)
        e = deploiement.Deploiement(systemctl=sc, unite="u", environ={}).etat()
        verifier("réglages inconnus : une raison du mode aussi (le fichier)", e["raisons_mode"] == ["reglages-inconnus"], str(e))

        # E. Un fichier de réglages illisible : une raison nommée.
        illisible = ecrire(os.path.join(racine, "illisible.env"), "OBSIA_UI_MISE_A_JOUR=auto\n")
        os.chmod(illisible, 0)
        sc_e = faux_systemctl(os.path.join(racine, "t3"), f'"OBSIA_UI_ENV={illisible}" "OBSIA_UI_DATA={donnees}" OBSIA_UI_TRACE={trace}')
        e = deploiement.Deploiement(systemctl=sc_e, unite="u", environ={"OBSIA_UI_ENV": illisible}).etat()
        verifier("un fichier de réglages illisible : « reglages-illisibles », mode non lu",
                 "reglages-illisibles" in e["raisons_mode"] and e["mode"] is None and not e["mode_modifiable"], str(e))

        # F. Le même mode : rien à faire.
        deploiement.ecrire_mode(reglages, "manuel")
        avant = sorted(os.listdir(racine))
        retour = deploiement.ecrire_mode(reglages, "manuel")
        verifier("écrire le mode déjà écrit : ni copie ni écriture, « déjà »",
                 retour == (None, None) and sorted(os.listdir(racine)) == avant, str(retour))
        deploiement.ecrire_mode(reglages, "auto")

        # 5. La demande.
        identifiant = d.demander()
        with open(os.path.join(donnees, "demande-de-mise-a-jour"), encoding="utf-8") as f:
            contenu = f.read()
        verifier("la demande est écrite : identifiant et date",
                 contenu.startswith(f"id={identifiant}\ndate=") and len(identifiant) >= 8, contenu)
        verifier("… en 0600", stat.S_IMODE(os.stat(os.path.join(donnees, "demande-de-mise-a-jour")).st_mode) == 0o600)
        time.sleep(0.2)
        with open(os.path.join(racine, "systemctl.log"), encoding="utf-8") as f:
            verifier("… puis systemctl --user start --no-block <déployeur>.service",
                     "--user start --no-block obsia-ui-essai-u3-deploiement.service" in f.read())

        # 6. La ligne de trace de cette demande, et pas d'une autre.
        verifier("sans ligne, la demande est en attente", d.ligne_de_trace(identifiant) is None)
        ecrire(trace, f"2026-11-28 10:00:00 demande autre123 : déjà à jour\n"
                      f"2026-11-28 10:01:00 déployé a → b (1 commit(s) franchi(s), dépendances intactes)\n"
                      f"2026-11-28 10:01:00 demande {identifiant} : déployé a → b (1 commit(s))\n")
        verifier("la ligne de trace qui porte son identifiant",
                 d.ligne_de_trace(identifiant) == f"2026-11-28 10:01:00 demande {identifiant} : déployé a → b (1 commit(s))",
                 str(d.ligne_de_trace(identifiant)))

        # 7. Les routes.
        coffre = os.path.join(racine, "coffre")
        os.makedirs(os.path.join(coffre, "OBSIA", "IA", "agents"))
        ecrire(os.path.join(coffre, "OBSIA", "IA", "agents", "assistant.md"),
               "---\nname: assistant\ndescription: a\nread_only: false\n---\n\nFICHE.\n")
        os.environ.update({"OBSIA_UI_TOKEN": "jeton-u3", "OBSIA_VAULT_PATH": coffre, "OBSIA_UI_HOST": "127.0.0.1",
                           "OBSIA_UI_PORT": "0", "OBSIA_UI_DATA": os.path.join(racine, "donnees-ui"),
                           "OBSIA_UI_TERMINAL": ""})
        from obsia_ui import config, server
        with contextlib.redirect_stderr(io.StringIO()):
            srv = server.construire_serveur(config.charger())
        srv.dependances.deploiement = d
        fil = threading.Thread(target=srv.serve_forever, daemon=True)
        fil.start()
        base = f"http://127.0.0.1:{srv.server_address[1]}"

        def requete(methode, chemin, corps=None):
            req = urllib.request.Request(base + chemin, method=methode,
                                         data=json.dumps(corps).encode() if corps is not None else None,
                                         headers={"Authorization": "Bearer jeton-u3", "Content-Type": "application/json"})
            try:
                with urllib.request.urlopen(req, timeout=10) as r:
                    return r.status, json.loads(r.read() or b"{}")
            except urllib.error.HTTPError as exc:
                return exc.code, json.loads(exc.read() or b"{}")

        try:
            st, c = requete("GET", "/mise-a-jour")
            verifier("le GET de la section porte l'état du déploiement",
                     st == 200 and c.get("deploiement", {}).get("disponible") is True and c["deploiement"]["mode"] == "auto",
                     str(c.get("deploiement")))
            for route in ("mode", "demande"):
                st, _ = requete("GET", f"/mise-a-jour/{route}")
                verifier(f"GET /mise-a-jour/{route} est refusé (405)", st == 405, st)
            st, c = requete("POST", "/mise-a-jour/mode", {"mode": "manuel"})
            verifier("le mode sans confirmation est refusé (la garde d'U2)", st == 400 and c.get("code") == "confirmation", (st, c))
            st, c = requete("POST", "/mise-a-jour/mode", {"confirmation": "changer-de-mode", "mode": "plus-tard"})
            verifier("un mode inconnu est refusé", st == 400, (st, c))
            st, c = requete("POST", "/mise-a-jour/mode", {"confirmation": "changer-de-mode", "mode": "manuel"})
            verifier("le mode confirmé s'écrit, la restauration est rendue",
                     st == 200 and c.get("mode") == "manuel" and c.get("restauration", "").startswith("cp ")
                     and deploiement.lire_mode(reglages) == "manuel", (st, c))
            st, c = requete("POST", "/mise-a-jour/mode", {"confirmation": "changer-de-mode", "mode": "manuel"})
            verifier("le même mode : 200, « déjà manuel », sans copie",
                     st == 200 and c.get("deja") is True and c.get("message") == "déjà manuel" and "copie" not in c, (st, c))
            srv.dependances.deploiement = deploiement.Deploiement(systemctl=sc_e, unite="u", environ={"OBSIA_UI_ENV": illisible})
            st, c = requete("POST", "/mise-a-jour/mode", {"confirmation": "changer-de-mode", "mode": "auto"})
            verifier("un fichier illisible : 409 « reglages-illisibles », jamais 500",
                     st == 409 and "reglages-illisibles" in c.get("raisons", []), (st, c))
            st, c = requete("GET", "/mise-a-jour")
            verifier("… et la section se lit (200)", st == 200, st)
            srv.dependances.deploiement = d
            st, c = requete("POST", "/mise-a-jour/demande", {})
            verifier("Mettre à jour sans confirmation est refusé", st == 400, (st, c))
            st, c = requete("POST", "/mise-a-jour/demande", {"confirmation": "mettre-a-jour"})
            ident = c.get("id", "")
            verifier("Mettre à jour confirmé : 202, l'identifiant, « en attente »",
                     st == 202 and ident and c.get("etat") == "en-attente", (st, c))
            st, c = requete("GET", f"/mise-a-jour?demande={ident}")
            verifier("GET ?demande=<id> : en attente tant que la trace ne dit rien",
                     c.get("demande", {}).get("en_attente") is True and c["demande"]["ligne"] is None, str(c.get("demande")))
            with open(trace, "a", encoding="utf-8") as f:
                f.write(f"2026-11-28 10:05:00 demande {ident} : retour arrière x → y (vérification de service échouée)\n")
            st, c = requete("GET", f"/mise-a-jour?demande={ident}")
            verifier("… puis rend la ligne qui porte son identifiant",
                     c["demande"]["en_attente"] is False and "retour arrière" in c["demande"]["ligne"], str(c.get("demande")))
            st, c = requete("GET", "/mise-a-jour?demande=../../etc")
            verifier("un identifiant mal formé ne se cherche pas", "demande" not in c or c["demande"] is None, str(c.get("demande")))
            srv.dependances.deploiement = deploiement.Deploiement(systemctl=sc, unite="u", environ={})
            st, c = requete("POST", "/mise-a-jour/demande", {"confirmation": "mettre-a-jour"})
            verifier("sans voie, Mettre à jour est refusé (409) avec les raisons",
                     st == 409 and c.get("raisons") == ["reglages-inconnus"], (st, c))
            st, c = requete("POST", "/mise-a-jour/mode", {"confirmation": "changer-de-mode", "mode": "auto"})
            verifier("sans voie, le mode est refusé (409)", st == 409, (st, c))
        finally:
            srv.shutdown()
            srv.server_close()
            fil.join(timeout=5)
    finally:
        for nom in ("illisible.env",):
            if os.path.exists(os.path.join(racine, nom)):
                os.chmod(os.path.join(racine, nom), 0o600)
        shutil.rmtree(racine, ignore_errors=True)


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:  # le code d'avant n'a pas le module : c'est un échec, pas un arrêt muet
        verifier("l'épreuve s'exécute", False, repr(exc))
    print(f"\n{len(ECHECS)} échec(s)" if ECHECS else "\nTout est vert.")
    sys.exit(1 if ECHECS else 0)
