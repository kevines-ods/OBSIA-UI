"""La section « Tests » côté interface — l'unité des suites, lue depuis l'écran
(cadrage du menu « Tests », M4).

Un **faux systemctl** rend l'environnement et l'état de l'unité des suites ; le
dossier de données et la trace sont jetables. Jamais la vraie unité.

  1. l'environnement de l'unité se lit variable par variable, déséchappé ;
  2. les gestes se grisent, avec la raison : systemctl absent, service absent,
     OBSIA_UI_CLONE_TESTS, OBSIA_UI_TRACE_TESTS ou OBSIA_UI_DATA_TESTS absents ;
  3. le dernier passage se lit de la trace (testé/échec/passage sauté) ;
  4. la demande : écrite de façon atomique (identifiant, date), puis
     `systemctl --user start --no-block <tests>.service` ;
  5. la ligne de trace qui porte **son** identifiant ;
  6. routes : la garde commune (confirmation, GET refusé), 409 sans voie,
     GET ?demande=<id> rend sa ligne ou « en attente ».

Usage : python3 tests/test_tests_suites.py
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


def faux_systemctl(racine, environnement, service="loaded", timer_active=True):
    """Rend l'Environment de l'unité des suites, le LoadState de son service, et
    l'état de son timer ; journalise chaque appel."""
    actif = "enabled\nactive" if timer_active else "disabled\ninactive"
    return ecrire(os.path.join(racine, "systemctl"), f"""#!/usr/bin/env bash
printf '%s\\n' "$*" >> {racine}/systemctl.log
case "$*" in
  *"-p Environment --value"*) printf '%s\\n' '{environnement}' ;;
  *"-p LoadState --value"*) echo '{service}' ;;
  *"-p UnitFileState --value"*) printf '%s\\n' "$(printf '%s\\n' '{actif}' | sed -n '1p')" ;;
  *"-p ActiveState --value"*) printf '%s\\n' "$(printf '%s\\n' '{actif}' | sed -n '2p')" ;;
esac
exit 0
""", True)


def main():
    from obsia_ui import tests_suites

    racine = tempfile.mkdtemp(prefix="obsia-tests-interface-")
    try:
        clone = os.path.join(racine, "clone de tests")
        donnees = os.path.join(racine, "données")
        trace = os.path.join(racine, "trace.md")
        for d in (donnees,):
            os.makedirs(d)
        ecrire(trace, "")
        env_unite = (f'"OBSIA_UI_CLONE_TESTS={clone}" OBSIA_UI_TRACE_TESTS={trace} '
                     f'"OBSIA_UI_DATA_TESTS={donnees}" PATH=/usr/bin')
        sc = faux_systemctl(racine, env_unite)

        t = tests_suites.Tests(systemctl=sc, unite="obsia-ui-essai-tests", environ={})
        lu = t.environnement_unite()
        verifier("l'environnement de l'unité se lit variable par variable, déséchappé",
                 lu.get("OBSIA_UI_CLONE_TESTS") == clone and lu.get("OBSIA_UI_TRACE_TESTS") == trace
                 and lu.get("OBSIA_UI_DATA_TESTS") == donnees, str(lu))
        e = t.etat()
        verifier("tout est en place : Lancer les tests est offert, et le suivi est automatique",
                 e["disponible"] is True and e["automatique"] is True and e["raisons"] == [], str(e))
        verifier("… sans demande, la commande d'installation ne se montre pas",
                 e.get("commande_installation") is None)

        def raisons(**kw):
            sc2 = faux_systemctl(os.path.join(racine, kw.pop("dossier")), kw.pop("env", env_unite), **kw)
            return tests_suites.Tests(systemctl=sc2, unite="u", environ={}).etat()["raisons"]

        for dossier in ("t1", "t2", "t3", "t4"):
            os.makedirs(os.path.join(racine, dossier))
        verifier("pas de service installé : grisé, « service-absent »",
                 raisons(dossier="t1", service="not-found") == ["service-absent"])
        verifier("OBSIA_UI_CLONE_TESTS absent : « clone-absent »",
                 raisons(dossier="t2", env=f'OBSIA_UI_TRACE_TESTS={trace} "OBSIA_UI_DATA_TESTS={donnees}"')
                 == ["clone-absent"])
        verifier("OBSIA_UI_TRACE_TESTS absent : « trace-absente »",
                 raisons(dossier="t3", env=f'"OBSIA_UI_CLONE_TESTS={clone}" "OBSIA_UI_DATA_TESTS={donnees}"')
                 == ["trace-absente"])
        verifier("OBSIA_UI_DATA_TESTS absent : « donnees-absentes »",
                 raisons(dossier="t4", env=f'"OBSIA_UI_CLONE_TESTS={clone}" OBSIA_UI_TRACE_TESTS={trace}')
                 == ["donnees-absentes"])
        sans_sc = tests_suites.Tests(systemctl="", unite="u", environ={}).etat()
        verifier("systemctl absent : « systemctl-introuvable »", sans_sc["raisons"] == ["systemctl-introuvable"], str(sans_sc))

        # 3. Le dernier passage, lu de la trace, sans demande.
        sc_t = faux_systemctl(os.path.join(racine, "t1"), env_unite)
        t_trace = tests_suites.Tests(systemctl=sc_t, unite="u", environ={})
        verifier("sans trace, pas de dernier passage", t_trace.dernier_passage() is None)
        ecrire(trace, "2026-11-28 10:00:00 passage sauté : un autre passage tourne déjà\n"
                      "2026-11-28 10:05:00 testé abcdef0 → 1234567 : Toutes les suites ont réussi (42)\n")
        verifier("le dernier passage est le dernier verdict « testé »",
                 "testé abcdef0" in t_trace.dernier_passage(), str(t_trace.dernier_passage()))

        # 4. La demande.
        identifiant = t.demander()
        with open(os.path.join(donnees, "demande-de-tests"), encoding="utf-8") as f:
            contenu = f.read()
        verifier("la demande est écrite : identifiant et date",
                 contenu.startswith(f"id={identifiant}\ndate=") and len(identifiant) >= 8, contenu)
        verifier("… en 0600", stat.S_IMODE(os.stat(os.path.join(donnees, "demande-de-tests")).st_mode) == 0o600)
        time.sleep(0.2)
        with open(os.path.join(racine, "systemctl.log"), encoding="utf-8") as f:
            verifier("… puis systemctl --user start --no-block <tests>.service",
                     "--user start --no-block obsia-ui-essai-tests.service" in f.read())

        # 5. La ligne de trace de cette demande, et pas d'une autre.
        verifier("sans ligne, la demande est en attente", t.ligne_de_trace(identifiant) is None)
        ecrire(trace, "2026-11-28 10:00:00 demande autre123 : déjà au sommet\n"
                      "2026-11-28 10:01:00 testé a → b : Toutes les suites ont réussi (42)\n"
                      f"2026-11-28 10:01:00 demande {identifiant} : réussi : Toutes les suites ont réussi (42)\n")
        verifier("la ligne de trace qui porte son identifiant",
                 t.ligne_de_trace(identifiant) == f"2026-11-28 10:01:00 demande {identifiant} : réussi : Toutes les suites ont réussi (42)",
                 str(t.ligne_de_trace(identifiant)))

        # 6. Les routes.
        coffre = os.path.join(racine, "coffre")
        os.makedirs(os.path.join(coffre, "OBSIA", "IA", "agents"))
        ecrire(os.path.join(coffre, "OBSIA", "IA", "agents", "assistant.md"),
               "---\nname: assistant\ndescription: a\nread_only: false\n---\n\nFICHE.\n")
        os.environ.update({"OBSIA_UI_TOKEN": "jeton-tests", "OBSIA_VAULT_PATH": coffre, "OBSIA_UI_HOST": "127.0.0.1",
                           "OBSIA_UI_PORT": "0", "OBSIA_UI_DATA": os.path.join(racine, "donnees-ui"),
                           "OBSIA_UI_TERMINAL": ""})
        from obsia_ui import config, server
        with contextlib.redirect_stderr(io.StringIO()):
            srv = server.construire_serveur(config.charger())
        srv.dependances.tests = t
        fil = threading.Thread(target=srv.serve_forever, daemon=True)
        fil.start()
        base = f"http://127.0.0.1:{srv.server_address[1]}"

        def requete(methode, chemin, corps=None):
            req = urllib.request.Request(base + chemin, method=methode,
                                         data=json.dumps(corps).encode() if corps is not None else None,
                                         headers={"Authorization": "Bearer jeton-tests", "Content-Type": "application/json"})
            try:
                with urllib.request.urlopen(req, timeout=10) as r:
                    return r.status, json.loads(r.read() or b"{}")
            except urllib.error.HTTPError as exc:
                return exc.code, json.loads(exc.read() or b"{}")

        try:
            st, c = requete("GET", "/tests")
            verifier("le GET de la section porte l'état des suites",
                     st == 200 and c.get("disponible") is True and c.get("automatique") is True
                     and c.get("unite") == "obsia-ui-essai-tests", str(c))
            st, _ = requete("GET", "/tests/passer")
            verifier("GET /tests/passer est refusé (405)", st == 405, st)
            st, c = requete("POST", "/tests/passer", {})
            verifier("Lancer les tests sans confirmation est refusé (la garde commune)",
                     st == 400 and c.get("code") == "confirmation", (st, c))
            st, c = requete("POST", "/tests/passer", {"confirmation": "lancer-les-tests"})
            ident = c.get("id", "")
            verifier("Lancer les tests confirmé : 202, l'identifiant, « en attente »",
                     st == 202 and ident and c.get("etat") == "en-attente", (st, c))
            st, c = requete("GET", f"/tests?demande={ident}")
            verifier("GET ?demande=<id> : en attente tant que la trace ne dit rien",
                     c.get("demande", {}).get("en_attente") is True and c["demande"]["ligne"] is None, str(c.get("demande")))
            with open(trace, "a", encoding="utf-8") as f:
                f.write(f"2026-11-28 10:05:00 demande {ident} : échec : 1 suite en échec\n")
            st, c = requete("GET", f"/tests?demande={ident}")
            verifier("… puis rend la ligne qui porte son identifiant",
                     c["demande"]["en_attente"] is False and "échec" in c["demande"]["ligne"], str(c.get("demande")))
            st, c = requete("GET", "/tests?demande=../../etc")
            verifier("un identifiant mal formé ne se cherche pas", "demande" not in c or c["demande"] is None,
                     str(c.get("demande")))
            srv.dependances.tests = tests_suites.Tests(systemctl="", unite="u", environ={})
            st, c = requete("POST", "/tests/passer", {"confirmation": "lancer-les-tests"})
            verifier("sans voie, Lancer les tests est refusé (409) avec les raisons",
                     st == 409 and c.get("code") == "tests-indisponible" and "systemctl-introuvable" in c.get("raisons", []),
                     (st, c))
        finally:
            srv.shutdown()
            srv.server_close()
            fil.join(timeout=5)
    finally:
        shutil.rmtree(racine, ignore_errors=True)


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        verifier("l'épreuve s'exécute", False, repr(exc))
    print(f"\n{len(ECHECS)} échec(s)" if ECHECS else "\nTout est vert.")
    sys.exit(1 if ECHECS else 0)
