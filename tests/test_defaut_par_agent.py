"""Défaut par agent (2026-12-10, cadrage des versions d'agent) : chaque agent
peut avoir sa version de départ, devant la version par défaut commune.

Serveur : `POST /versions/defaut-agent` {agent, version} la fixe ("" la
retire) et refuse une version inconnue, d'un autre agent ou de sous-agent ;
`GET /versions` la rend (`defauts_agents`) ; elle survit aux autres écritures
du registre et le quitte quand sa version est supprimée ou change d'agent ;
une conversation de chantier part sur elle (`_version_pour_agent`).

Page (Chromium) : l'étoile du panneau Agents la fixe et la retire, garde le
focus, mesure 44 px ; « Nouvelle session » part sur elle."""
import contextlib
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import urllib.error
import urllib.request

ICI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(ICI))
sys.path.insert(0, ICI)

echecs = 0


def verifier(libelle, condition, detail=""):
    global echecs
    print(f"[{'OK ' if condition else 'ÉCHEC'}] {libelle}" + (f" — {detail}" if detail and not condition else ""))
    echecs += 0 if condition else 1


coffre = tempfile.mkdtemp(prefix="obsia-defaut-agent-coffre-")
donnees = tempfile.mkdtemp(prefix="obsia-defaut-agent-donnees-")
os.makedirs(os.path.join(coffre, "OBSIA", "IA", "agents"))
for nom in ("assistant", "batisseur", "visionnaire"):
    with open(os.path.join(coffre, "OBSIA", "IA", "agents", f"{nom}.md"), "w", encoding="utf-8") as f:
        f.write(f"---\nname: {nom}\ndescription: un agent\nread_only: true\n---\n\nBonjour.\n")
carnet = "PROJETS/alpha/carnets/2026-12-10-alpha.md"
os.makedirs(os.path.join(coffre, os.path.dirname(carnet)))
with open(os.path.join(coffre, carnet), "w", encoding="utf-8") as f:
    f.write("---\nprojet: Alpha\nagent: batisseur\nstatut: en cours\n---\n\n# Carnet\n")

avant = dict(os.environ)
os.environ.update({"OBSIA_UI_TOKEN": "j", "OBSIA_VAULT_PATH": coffre, "OBSIA_UI_HOST": "127.0.0.1",
                   "OBSIA_UI_PORT": "0", "OBSIA_UI_DATA": donnees,
                   "OBSIA_UI_OPENAI_BASE_URL": "http://127.0.0.1:1", "OBSIA_UI_OPENAI_API_KEY": "bonne-cle"})
from obsia_ui import config, server  # noqa: E402

try:
    with contextlib.redirect_stderr(io.StringIO()):
        srv = server.construire_serveur(config.charger())
finally:
    os.environ.clear()
    os.environ.update(avant)
threading.Thread(target=srv.serve_forever, daemon=True).start()
base = f"http://127.0.0.1:{srv.server_address[1]}"


def appel(methode, chemin, corps=None):
    requete = urllib.request.Request(f"{base}{chemin}?token=j", method=methode,
                                     data=json.dumps(corps).encode() if corps is not None else None,
                                     headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(requete) as r:
            return r.status, json.load(r)
    except urllib.error.HTTPError as exc:
        return exc.code, json.load(exc)


def version(nom, agent, modele, catalogue="agent"):
    return appel("POST", "/versions", {"nom": nom, "agent": agent, "outil": "openai_compat", "modele": modele,
                                       "niveau": "prudent", "catalogue": catalogue})[1]


try:
    vb = version("batisseur (b)", "batisseur", "modele-b")
    vc = version("batisseur (c)", "batisseur", "modele-c")
    vv = version("visionnaire (v)", "visionnaire", "modele-v")
    vs = version("batisseur (sous)", "batisseur", "modele-s", catalogue="sous-agent")
    appel("POST", "/versions/defaut", {"version": vc["id"]})

    code, r = appel("GET", "/versions")
    verifier("GET /versions rend un défaut par agent vide au départ", code == 200 and r.get("defauts_agents") == {}, str(r.get("defauts_agents")))

    code, r = appel("POST", "/versions/defaut-agent", {"agent": "batisseur", "version": vb["id"]})
    verifier("fixer la version de départ de batisseur", code == 200 and r.get("defauts_agents") == {"batisseur": vb["id"]}, f"{code} {r}")
    verifier("GET /versions la rend, et la version par défaut commune reste",
             appel("GET", "/versions")[1].get("defauts_agents") == {"batisseur": vb["id"]}
             and appel("GET", "/versions")[1].get("defaut") == vc["id"])

    for libelle, corps in (("une version d'un autre agent", {"agent": "batisseur", "version": vv["id"]}),
                           ("une version inconnue", {"agent": "batisseur", "version": "inconnue"}),
                           ("une version de sous-agent", {"agent": "batisseur", "version": vs["id"]}),
                           ("un agent absent", {"version": vb["id"]}),
                           ("une version qui n'est pas un texte", {"agent": "batisseur", "version": None})):
        code, r = appel("POST", "/versions/defaut-agent", corps)
        verifier(f"refus : {libelle} (400, rien ne change)",
                 code == 400 and r.get("erreur") and appel("GET", "/versions")[1]["defauts_agents"] == {"batisseur": vb["id"]},
                 f"{code} {r}")

    # Survit aux autres écritures du registre (`_ecrire` sans défaut nommé).
    code_r, _ = appel("POST", f"/versions/{vc['id']}/renommage", {"nom": "batisseur (c)"})
    code_e, _ = appel("POST", f"/versions/{vb['id']}/effort", {"effort": "faible"})
    appel("POST", "/versions/defaut", {"version": vc["id"]})
    verifier("le défaut de l'agent survit à un renommage, un effort et au choix du défaut commun",
             code_r == 200 and code_e == 200
             and appel("GET", "/versions")[1]["defauts_agents"] == {"batisseur": vb["id"]}, f"{code_r} {code_e}")

    # Une conversation de chantier de batisseur part sur sa version de départ,
    # pas sur la version par défaut commune (qui est aussi à batisseur).
    code, s = appel("POST", "/sessions", {"chantier": carnet})
    verifier("une conversation de chantier part sur la version de départ de son agent",
             code in (200, 201) and s.get("version_id") == vb["id"], f"{code} {s.get('version_id')} {s.get('erreur', '')}")

    # M3 (US-104) : une conversation par carnet — la suivante sur ce carnet
    # serait redirigée vers celle-ci ; elle est supprimée.
    appel("POST", f"/sessions/{s.get('id')}/suppression", {})
    code, r = appel("POST", "/versions/defaut-agent", {"agent": "batisseur", "version": ""})
    verifier("retirer (version vide)", code == 200 and r.get("defauts_agents") == {}, f"{code} {r}")
    code, s = appel("POST", "/sessions", {"chantier": carnet})
    verifier("sans elle, la conversation de chantier retombe sur la version par défaut commune",
             code in (200, 201) and s.get("version_id") == vc["id"], f"{code} {s.get('version_id')}")

    # Une version supprimée, ou passée à un autre agent, quitte le défaut.
    appel("POST", "/versions/defaut-agent", {"agent": "visionnaire", "version": vv["id"]})
    code, _ = appel("POST", f"/versions/{vv['id']}/suppression", {})
    verifier("une version supprimée quitte le défaut de son agent",
             code == 200 and appel("GET", "/versions")[1]["defauts_agents"] == {}, f"{code} {appel('GET', '/versions')[1]['defauts_agents']}")
    # Une version passée à un autre agent quitte le défaut de l'ancien.
    vw = version("visionnaire (w)", "visionnaire", "modele-w")
    appel("POST", "/versions/defaut-agent", {"agent": "visionnaire", "version": vw["id"]})
    code, r = appel("POST", f"/versions/{vw['id']}/edition", {"nom": "visionnaire (w)", "agent": "batisseur",
                                                               "outil": "openai_compat", "modele": "modele-w",
                                                               "niveau": "prudent", "catalogue": "agent"})
    verifier("une version passée à un autre agent quitte le défaut de l'ancien",
             code == 200 and appel("GET", "/versions")[1]["defauts_agents"] == {}, f"{code} {r}")
    appel("POST", f"/versions/{vw['id']}/suppression", {})
    # Ce que la page ne propose pas, le serveur le refuse : sans outil, orpheline.
    vx = version("visionnaire (sans outil)", "visionnaire", "modele-x")
    vo = version("visionnaire (orpheline)", "visionnaire", "modele-o")
    chemin = os.path.join(donnees, "versions.json")
    with open(chemin, encoding="utf-8") as f:
        registre = json.load(f)
    for v in registre["versions"]:
        if v["id"] == vx["id"]:
            v["outil"] = "acp:absent"
        if v["id"] == vo["id"]:
            v["agent"] = "parti"
    with open(chemin, "w", encoding="utf-8") as f:
        json.dump(registre, f)
    code, r = appel("POST", "/versions/defaut-agent", {"agent": "visionnaire", "version": vx["id"]})
    verifier("refus : une version dont l'outil a quitté la machine", code == 400 and "outil" in r.get("erreur", ""), f"{code} {r}")
    code, r = appel("POST", "/versions/defaut-agent", {"agent": "parti", "version": vo["id"]})
    verifier("refus : une version orpheline (agent hors du coffre)", code == 400 and "déclaré" in r.get("erreur", ""), f"{code} {r}")
    appel("POST", f"/versions/{vx['id']}/suppression", {})
    appel("POST", f"/versions/{vo['id']}/suppression", {})
    # Un fichier écrit à la main : une paire incohérente est ignorée à la lecture.
    with open(chemin, encoding="utf-8") as f:
        registre = json.load(f)
    registre["defauts_agents"] = {"visionnaire": vb["id"], "batisseur": vs["id"], "assistant": 3}
    with open(chemin, "w", encoding="utf-8") as f:
        json.dump(registre, f)
    verifier("une paire écrite à la main incohérente est ignorée à la lecture",
             appel("GET", "/versions")[1]["defauts_agents"] == {})

    # Pour la page : batisseur sans défaut propre, commun = (c).
    with open(chemin, encoding="utf-8") as f:
        registre = json.load(f)
    registre.pop("defauts_agents")
    with open(chemin, "w", encoding="utf-8") as f:
        json.dump(registre, f)

    # Une version de visionnaire, pour un second groupe déplié dans la page.
    version("visionnaire (z)", "visionnaire", "modele-z")
    node = shutil.which("node")
    verifier("node est là (requis pour l'épreuve de page)", bool(node))
    if node:
        sortie = subprocess.run([node, os.path.join(ICI, "defaut_par_agent.mjs"), f"{base}/?token=j", vb["id"]],
                                capture_output=True, text=True, timeout=240)
        m = {x["scenario"]: x for x in (json.loads(l) for l in sortie.stdout.splitlines() if l.startswith("{"))}
        verifier("le navigateur a rendu ses mesures", sortie.returncode == 0 and bool(m), sortie.stderr.strip()[-300:])
        av, ap, fo, re_, fr = (m.get(k, {}) for k in ("avant", "apres", "formulaire", "retrait", "formulaire-retrait"))
        tel = m.get("telephone", {})
        verifier("page : une étoile par version d'agent, aucune pour la version de sous-agent, aucune pressée",
                 av.get("etoiles") == 3 and av.get("pressees") == [], str(av))
        verifier("page : chaque étoile mesure au moins 44 px au bureau", av.get("taillesMin", [0, 0])[0] >= 44 and av.get("taillesMin", [0, 0])[1] >= 44, str(av.get("taillesMin")))
        verifier("page : et au téléphone, sans faire déborder le panneau",
                 tel.get("etoiles") == 3 and tel.get("taillesMin", [0, 0])[0] >= 44 and tel.get("taillesMin", [0, 0])[1] >= 44
                 and tel.get("deborde") is False, str(tel))
        verifier("page : le libellé nomme l'agent et la version", av.get("libelle") == "Version de départ de batisseur : batisseur (b)", str(av.get("libelle")))
        verifier("page : un appui la fixe — la ligne de (b) pressée, ★, et le serveur l'a",
                 ap.get("pressees") == [vb["id"]] and ap.get("texte") == "★" and ap.get("serveur") == {"batisseur": vb["id"]}, str(ap))
        verifier("page : le libellé ne change pas avec l'état", ap.get("libelle") == av.get("libelle"), str(ap.get("libelle")))
        verifier("page : le focus reste sur l'étoile de (b)", ap.get("focus") == vb["id"], str(ap))
        verifier("page : un groupe déplié le reste après l'appui", ap.get("deplies") == ["batisseur", "visionnaire"], f"{ap.get('deplies')} avant={av.get('deplies')}")
        verifier("page : « Nouvelle session » part sur la version de départ de l'agent, pas sur le défaut commun",
                 fo.get("version") == vb["id"] and fo.get("resume") == "· batisseur (b) · modele-b", str(fo))
        verifier("page : un second appui la retire", re_.get("pressees") == [] and re_.get("serveur") == {}, str(re_))
        verifier("page : au retrait, le focus reste sur l'étoile de (b)", re_.get("focus") == vb["id"], str(re_))
        verifier("page : sans elle, « Nouvelle session » retombe sur le défaut commun",
                 fr.get("version") == vc["id"], str(fr))
        verifier("page : aucune promesse rejetée sans être traitée", not m.get("erreurs", {}).get("liste"), str(m.get("erreurs")))
finally:
    srv.shutdown()
    srv.server_close()
    shutil.rmtree(coffre, ignore_errors=True)
    shutil.rmtree(donnees, ignore_errors=True)

sys.exit(1 if echecs else 0)
