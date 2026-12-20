"""Chantier « le menu Conversations », tranche M2 (US-101 à US-103) — les
symboles d'état du module Conversations, relevés dans un vrai Chromium, au
bureau (1280 px) et au téléphone (390 px, mouvement réduit).

  1. Chaque conversation montre, à gauche de son nom, le symbole de son état :
     sa forme (DESIGN, « Un symbole d'état, une forme »), sa couleur, un nom
     accessible (`role="img"`, `aria-label` et `title`) ; 14 px.
  2. Au repos, la place reste réservée (14 px), sans symbole ni nom
     accessible : les noms restent alignés.
  3. La ligne d'un projet montre le plus urgent de ses carnets, même quand le
     plus récent est moins urgent (US-103) ; chaque carnet, celui de sa
     conversation (M3).
  4. Ouvrir une conversation « nouvelle » la marque lue : son symbole part du
     menu, et le serveur la dit au repos pour les autres appareils (US-102) ;
     rechargée au téléphone, elle reste au repos.
  5. Une attente posée pendant que la page est ouverte se voit sans geste, en
     moins de 30 s.
  6. Le symbole « travaille » tourne ; sous `prefers-reduced-motion`, il est
     immobile.
  7. Le symbole se tient sur la première ligne du nom.
  8. Sous un chantier, la place du symbole ne casse pas un nom court, et ne
     rejette pas les gestes sous le nom.

Usage : python3 tests/test_etats_du_menu_page.py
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

RACINE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
ICI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, RACINE)
sys.path.insert(0, ICI)

ECHECS = []

#: M3 : une conversation par carnet — deux carnets du projet alpha, chacun
#: avec la sienne ; leur ligne porte le titre du carnet.
CARNET_ALPHA_1 = "PROJETS/alpha/carnets/2026-10-25-alpha-1.md"
CARNET_ALPHA_2 = "PROJETS/alpha/carnets/2026-10-25-alpha-2.md"

#: L'état voulu de chaque conversation sans chantier, et ce que son symbole dit.
ATTENDUS = {
    "attend": ("attend", "warn"),
    "echec": ("echec", "error"),
    "travaille": ("travaille", "accent"),
    "nouvelle": ("nouvelle", "accent"),
}


def verifier(nom, condition, detail=""):
    print(f"[{'OK ' if condition else 'ÉCHEC'}] {nom}" + (f" — {detail}" if detail else ""))
    if not condition:
        ECHECS.append(nom)
    return condition


def fabriquer_coffre():
    coffre = tempfile.mkdtemp(prefix="obsia-m2-etats-coffre-")
    os.makedirs(os.path.join(coffre, "OBSIA", "IA", "agents"))
    with open(os.path.join(coffre, "OBSIA", "IA", "agents", "assistant.md"), "w", encoding="utf-8") as f:
        f.write("---\nname: assistant\ndescription: un agent\nread_only: true\n---\n\nBonjour.\n")
    os.makedirs(os.path.join(coffre, os.path.dirname(CARNET_ALPHA_1)))
    for chemin, titre in ((CARNET_ALPHA_1, "alpha-1"), (CARNET_ALPHA_2, "alpha-2")):
        with open(os.path.join(coffre, chemin), "w", encoding="utf-8") as f:
            f.write(f"---\ntitre: {titre}\nprojet: alpha\nagent: assistant\nstatut: en cours\n---\n\n# Carnet — {titre}\n")
    return coffre


def preparer(port, magasin):
    """Une conversation par état, créées dans l'ordre : la plus ancienne (au
    repos, vide) est celle que la page ouvre d'elle-même."""
    def appel(methode, chemin, corps=None):
        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=30)
        data = json.dumps(corps).encode() if corps is not None else None
        conn.request(methode, f"{chemin}?token=j", body=data,
                     headers={"Content-Type": "application/json"} if data else {})
        r = conn.getresponse()
        brut = r.read().decode("utf-8", "replace")
        conn.close()
        return json.loads(brut) if brut.startswith("{") else {}

    def creer(nom, chantier=""):
        corps = {"agent": "assistant", "fournisseur": "openai_compat", "modele": "test-model", "nom": nom}
        if chantier:
            corps = {"chantier": chantier, "fournisseur": "openai_compat", "modele": "test-model", "nom": nom}
        sid = appel("POST", "/sessions", corps)["id"]
        appel("POST", f"/sessions/{sid}/nom", {"nom": nom})
        time.sleep(0.02)  # des `cree` distincts : l'ordre de la liste est celui de création
        return sid

    def tour(sid, **champs):
        session = magasin.obtenir(sid)
        t = magasin.demarrer_tour(session, "Bonjour.")
        magasin.finaliser_reponse(session, t, "Réponse.")
        magasin.terminer_tour(session, t, erreur=champs.pop("erreur", None))
        for cle, valeur in champs.items():
            setattr(t, cle, valeur)
        magasin._sauvegarder(session)
        return t.id

    ids = {nom: creer(nom) for nom in ("repos", "attend", "echec", "travaille", "nouvelle", "tardive")}
    tour(ids["attend"], permission={"id": "p", "statut": "en_attente", "titre": "écrire"})
    tour(ids["echec"], erreur="Le modèle est injoignable.")
    lu = tour(ids["travaille"], sous_agent={"statut": "en_cours"})
    appel("POST", f"/sessions/{ids['travaille']}/lu", {"tour": lu})
    tour(ids["nouvelle"])
    # US-103 : la plus urgente est la plus ancienne des deux.
    ids["alpha-1"] = creer("alpha-1", CARNET_ALPHA_1)
    tour(ids["alpha-1"], permission={"id": "q", "statut": "en_attente", "titre": "écrire"})
    ids["alpha-2"] = creer("alpha-2", CARNET_ALPHA_2)
    tour(ids["alpha-2"])
    return ids


def derouler(node, coffre):
    donnees = tempfile.mkdtemp(prefix="obsia-m2-etats-donnees-")
    import fake_openai
    serveur_openai, port_openai = fake_openai.demarrer()
    avant = dict(os.environ)
    os.environ.update({
        "OBSIA_UI_TOKEN": "j", "OBSIA_VAULT_PATH": coffre, "OBSIA_UI_HOST": "127.0.0.1",
        "OBSIA_UI_PORT": "0", "OBSIA_UI_DATA": donnees,
        "OBSIA_UI_OPENAI_BASE_URL": f"http://127.0.0.1:{port_openai}", "OBSIA_UI_OPENAI_API_KEY": "bonne-cle",
    })
    from obsia_ui import config, server
    try:
        with contextlib.redirect_stderr(io.StringIO()):
            srv = server.construire_serveur(config.charger())
    finally:
        os.environ.clear()
        os.environ.update(avant)
    fil = threading.Thread(target=srv.serve_forever, daemon=True)
    fil.start()
    magasin = srv.dependances.magasin
    vu, sortie_brute, erreurs, code = {}, [], "", None
    try:
        ids = preparer(srv.server_address[1], magasin)
        proc = subprocess.Popen(
            [node, os.path.join(ICI, "etats_du_menu.mjs"), f"http://127.0.0.1:{srv.server_address[1]}/?token=j"],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        minuterie = threading.Timer(240, proc.kill)
        minuterie.start()
        for ligne in proc.stdout:
            sortie_brute.append(ligne)
            try:
                o = json.loads(ligne)
            except ValueError:
                continue
            vu[o.get("scenario")] = o
            if o.get("scenario") == "pret":
                session = magasin.obtenir(ids["tardive"])
                t = magasin.demarrer_tour(session, "Écris.")
                t.permission = {"id": "r", "statut": "en_attente", "titre": "écrire"}
                magasin._sauvegarder(session)
                proc.stdin.write("pose\n")
                proc.stdin.flush()
        erreurs = proc.stderr.read()
        code = proc.wait()
        minuterie.cancel()
    finally:
        srv.shutdown()
        srv.server_close()
        fil.join(timeout=5)
        serveur_openai.shutdown()
        shutil.rmtree(donnees, ignore_errors=True)
    return vu, code, "".join(sortie_brute), erreurs


def controler(largeur, m, mouvement_reduit):
    releve, couleurs = m.get("releve") or {}, m.get("couleurs") or {}
    for nom, (etat, couleur) in ATTENDUS.items():
        if largeur == "téléphone" and nom == "nouvelle":
            continue  # lue au bureau : contrôlée au 4.
        r = releve.get(nom) or {}
        verifier(f"1. {largeur} : « {nom} » porte le symbole {etat}, à gauche du nom (US-101)",
                 r.get("etat") == etat and r.get("forme") == etat and r.get("avant"), f"{r}")
        verifier(f"1. {largeur} : « {nom} » — couleur --{couleur}, nom accessible, 14 px",
                 r.get("couleur") == couleurs.get(couleur) and r.get("role") == "img"
                 and r.get("label") and r.get("titre") == r.get("label") and r.get("largeur") == 14,
                 f"couleur={r.get('couleur')} attendue={couleurs.get(couleur)}, role={r.get('role')}, "
                 f"label={r.get('label')}, titre={r.get('titre')}, largeur={r.get('largeur')}")
        if r.get("ligneHaut") is not None:
            verifier(f"7. {largeur} : le symbole de « {nom} » se tient sur la première ligne du nom",
                     r["ligneHaut"] - 2 <= r["centre"] <= r["ligneBas"] + 2,
                     f"centre={r.get('centre')}, ligne={r.get('ligneHaut')}–{r.get('ligneBas')}")
    labels = {(releve.get(n) or {}).get("label") for n in ATTENDUS if largeur != "téléphone" or n != "nouvelle"}
    verifier(f"1. {largeur} : chaque état a son propre nom accessible", None not in labels and len(labels) == (4 if largeur != "téléphone" else 3), f"{labels}")
    r = releve.get("repos") or {}
    verifier(f"2. {largeur} : au repos, place réservée sans symbole ni nom accessible",
             r.get("etat") == "repos" and r.get("largeur") == 14 and not r.get("forme")
             and not r.get("label") and r.get("cache") == "true", f"{r}")
    alpha = releve.get("alpha") or {}
    verifier(f"3. {largeur} : la ligne du chantier montre le plus urgent de ses conversations (US-103)",
             alpha.get("etat") == "attend" and alpha.get("forme") == "attend", f"{alpha}")
    verifier(f"3. {largeur} : chaque conversation garde le symbole de sa conversation",
             (releve.get("alpha-1") or {}).get("etat") == "attend" and (releve.get("alpha-2") or {}).get("etat") == "nouvelle",
             f"alpha-1={releve.get('alpha-1')}, alpha-2={releve.get('alpha-2')}")
    courts = {n: (releve.get(n) or {}).get("lignes") for n in ("alpha-1", "alpha-2")}
    verifier(f"8. {largeur} : sous un chantier, le symbole ne casse pas un nom court",
             all(v == 1 for v in courts.values()), f"lignes={courts}")
    rejets = {n: (releve.get(n) or {}).get("gestesSousLeNom") for n in ("alpha-1", "alpha-2")}
    verifier(f"8. {largeur} : sous un chantier, les gestes restent à hauteur du nom",
             all(v is False for v in rejets.values()), f"rejetés={rejets}")
    anim = (releve.get("travaille") or {}).get("animation")
    if mouvement_reduit:
        verifier(f"6. {largeur} : sous mouvement réduit, « travaille » est immobile", anim == "none", f"animation={anim}")
    else:
        verifier(f"6. {largeur} : « travaille » tourne", bool(anim) and anim != "none", f"animation={anim}")


def main():
    node = shutil.which("node")
    coffre = fabriquer_coffre()
    try:
        if not verifier("node est disponible pour l'épreuve de la page", bool(node)):
            return
        vu, code, sortie, erreurs = derouler(node, coffre)
        if code != 0 or "telephone" not in vu:
            print(sortie[-3000:])
            print(erreurs[-3000:])
        verifier("la page s'est déroulée jusqu'au bout", code == 0 and "telephone" in vu, f"code={code}")
        controler("bureau", vu.get("bureau", {}), False)
        o = vu.get("ouverte", {})
        verifier("4. ouvrir « nouvelle » retire son symbole du menu (US-102)", o.get("menu") == "repos", f"{o}")
        verifier("4. le serveur la dit au repos pour les autres appareils (US-102)", o.get("serveur") == "repos", f"{o}")
        t = vu.get("tardive", {})
        verifier("5. une attente posée page ouverte se voit sans geste, en moins de 30 s",
                 t.get("etat") == "attend", f"{t}")
        tel = vu.get("telephone", {})
        controler("téléphone", tel, True)
        n = (tel.get("releve") or {}).get("nouvelle") or {}
        verifier("4. rechargée au téléphone, « nouvelle » reste au repos", n.get("etat") == "repos", f"{n}")
    finally:
        shutil.rmtree(coffre, ignore_errors=True)

    print()
    if ECHECS:
        print(f"{len(ECHECS)} ÉCHEC(S) :")
        for e in ECHECS:
            print(f"  - {e}")
        return 1
    print("Tout est vert.")
    return 0


if __name__ == "__main__":
    issue = main()
    sys.exit(1 if ECHECS else (issue or 0))
