"""Chantier « le menu Conversations », tranche M3 (US-104) — « Chantiers en
cours » range une ligne par carnet sous son projet, relevé dans un vrai
Chromium, au bureau (1280 px) et au téléphone (390 px).

  1. Chaque projet est une ligne de titre — son nom, « N carnet(s) ouvert(s) »,
     le symbole le plus urgent de ses carnets, replié ou non.
  2. Sous lui, une ligne par carnet ouvert : son titre, « agent · date » de sa
     conversation, ou « agent · aucune session ».
  3. Chaque carnet porte une icône « lire le carnet » (cible de 44 px au
     téléphone) ; renommer et supprimer seulement s'il a sa conversation.
  4. Le symbole d'un carnet est celui de sa conversation.
  5. Plus de bouton « carnets » à déplier.
  6. Une conversation sans carnet reste dans « Sessions » ; celle dont le
     carnet est clos va dans « Conversations closes » (M6, US-107).
  7. Clic sur un carnet qui a sa conversation → elle s'ouvre ; rien n'est créé
     ni envoyé.
  8. Ouvrir le carnet sans connaître sa conversation (« Ouvrir » du module
     coffre) → l'existante, sans amorce envoyée (redirection, US-104).
  9. Clic sur un carnet sans conversation → elle naît, l'amorce part.
 10. L'icône ouvre la lecture du carnet.
 11. US-110 : la ligne d'un projet est un bouton à chevron (▸ replié, ▾
     déplié, `aria-expanded`, cible de 44 px au téléphone) ; tout projet est
     replié par défaut, ses carnets cachés.
 12. Un clic le déplie et le serveur le retient : rechargé au téléphone, Alpha
     reste déplié, Beta replié ; un clic au téléphone le replie pour tous,
     et le tiroir reste ouvert : le geste ne renvoie pas au fil.

Usage : python3 tests/test_carnets_du_menu_page.py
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

ALPHA_UN = "PROJETS/Alpha/carnets/2026-12-20-alpha-un.md"
ALPHA_DEUX = "PROJETS/Alpha/carnets/2026-12-20-alpha-deux.md"
BETA = "PROJETS/Beta/carnets/2026-12-20-beta.md"
GAMMA = "PROJETS/Gamma/carnets/2026-12-20-gamma.md"


def verifier(nom, condition, detail=""):
    print(f"[{'OK ' if condition else 'ÉCHEC'}] {nom}" + (f" — {detail}" if detail and not condition else ""))
    if not condition:
        ECHECS.append(nom)
    return condition


def ecrire(coffre, relatif, texte):
    chemin = os.path.join(coffre, relatif)
    os.makedirs(os.path.dirname(chemin), exist_ok=True)
    with open(chemin, "w", encoding="utf-8") as f:
        f.write(texte)


def carnet(coffre, relatif, titre, agent, statut="en cours"):
    projet = relatif.split("/")[1]
    ecrire(coffre, relatif, f"---\ntitre: {titre}\nagent: {agent}\nprojet: {projet}\nstatut: {statut}\n---\n\n"
                            f"# {titre}\n\n## Étapes\n\n- 2026-12-20 : **Étape en cours** : essai.\n")


def fabriquer_coffre():
    coffre = tempfile.mkdtemp(prefix="obsia-m3-carnets-coffre-")
    for agent in ("assistant", "batisseur"):
        ecrire(coffre, f"OBSIA/IA/agents/{agent}.md",
               f"---\nname: {agent}\ndescription: un agent\nread_only: true\n---\n\nBonjour.\n")
    carnet(coffre, ALPHA_UN, "Alpha — un", "assistant")
    carnet(coffre, ALPHA_DEUX, "Alpha — deux", "batisseur")
    carnet(coffre, BETA, "Beta — seul", "assistant")
    carnet(coffre, GAMMA, "Gamma — ancien", "assistant")
    return coffre


def preparer(port, magasin, coffre):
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
        corps = {"agent": "assistant", "fournisseur": "openai_compat", "modele": "test-model"}
        if chantier:
            corps = {"chantier": chantier, "fournisseur": "openai_compat", "modele": "test-model"}
        sid = appel("POST", "/sessions", corps)["id"]
        appel("POST", f"/sessions/{sid}/nom", {"nom": nom})
        time.sleep(0.02)
        return sid

    ids = {"libre": creer("libre"), "ancienne": creer("ancienne", GAMMA),
           "alpha-un": creer("conv alpha un", ALPHA_UN), "beta": creer("conv beta", BETA)}
    carnet(coffre, GAMMA, "Gamma — ancien", "assistant", statut="clos")
    session = magasin.obtenir(ids["beta"])
    t = magasin.demarrer_tour(session, "Bonjour.")
    magasin.finaliser_reponse(session, t, "Réponse.")
    magasin.terminer_tour(session, t, erreur=None)
    t.permission = {"id": "p", "statut": "en_attente", "titre": "écrire"}
    magasin._sauvegarder(session)
    return ids


def derouler(node, coffre):
    donnees = tempfile.mkdtemp(prefix="obsia-m3-carnets-donnees-")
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
    vu, sortie_brute, erreurs, code, ids = {}, [], "", None, {}
    try:
        ids = preparer(srv.server_address[1], srv.dependances.magasin, coffre)
        proc = subprocess.Popen(
            [node, os.path.join(ICI, "carnets_du_menu.mjs"), f"http://127.0.0.1:{srv.server_address[1]}/?token=j",
             ALPHA_UN, ALPHA_DEUX],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        minuterie = threading.Timer(240, proc.kill)
        minuterie.start()
        for ligne in proc.stdout:
            sortie_brute.append(ligne)
            try:
                o = json.loads(ligne)
            except ValueError:
                continue
            vu[o.get("scenario")] = o
        erreurs = proc.stderr.read()
        code = proc.wait()
        minuterie.cancel()
    finally:
        srv.shutdown()
        srv.server_close()
        fil.join(timeout=5)
        serveur_openai.shutdown()
        shutil.rmtree(donnees, ignore_errors=True)
    return vu, code, "".join(sortie_brute), erreurs, ids


def controler(largeur, m, ids, neuve=None):
    """`neuve` : au téléphone, le carnet libre a reçu sa conversation au 9."""
    projets = {p["nom"]: p for p in m.get("projets") or []}
    alpha, beta = projets.get("Alpha") or {}, projets.get("Beta") or {}
    verifier(f"1. {largeur} : Alpha et Beta, et eux seuls, sont des projets en cours",
             set(projets) == {"Alpha", "Beta"}, f"{list(projets)}")
    verifier(f"1. {largeur} : « 2 carnets ouverts », « 1 carnet ouvert »",
             alpha.get("sous") == "2 carnets ouverts" and beta.get("sous") == "1 carnet ouvert",
             f"{alpha.get('sous')!r}, {beta.get('sous')!r}")
    verifier(f"11. {largeur} : Alpha déplié (▾, aria-expanded), ses carnets visibles",
             alpha.get("deplie") == "true" and alpha.get("chevron") == "▾" and alpha.get("carnetsVisibles") is True,
             f"{alpha.get('deplie')}, {alpha.get('chevron')!r}, {alpha.get('carnetsVisibles')}")
    verifier(f"11. {largeur} : Beta replié (▸), ses carnets cachés",
             beta.get("deplie") == "false" and beta.get("chevron") == "▸" and beta.get("carnetsVisibles") is False,
             f"{beta.get('deplie')}, {beta.get('chevron')!r}, {beta.get('carnetsVisibles')}")
    verifier(f"11. {largeur} : le bouton du projet désigne sa liste (aria-controls)",
             alpha.get("controle") is True and beta.get("controle") is True, f"{alpha.get('controle')}, {beta.get('controle')}")
    if largeur == "téléphone":
        verifier(f"11. {largeur} : la ligne du projet est une cible de 44 px",
                 (alpha.get("haut") or 0) >= 44 and (beta.get("haut") or 0) >= 44, f"{alpha.get('haut')}, {beta.get('haut')}")
    verifier(f"1. {largeur} : le projet porte le plus urgent de ses carnets",
             beta.get("etat") == "attend" and alpha.get("etat") == "repos", f"Beta={beta.get('etat')}, Alpha={alpha.get('etat')}")
    carnets = {k.get("carnet"): k for k in alpha.get("carnets") or []}
    un, deux = carnets.get(ALPHA_UN) or {}, carnets.get(ALPHA_DEUX) or {}
    verifier(f"2. {largeur} : deux carnets sous Alpha, chacun par son titre",
             len(carnets) == 2 and un.get("titre") == "Alpha — un" and deux.get("titre") == "Alpha — deux",
             f"{alpha.get('carnets')}")
    verifier(f"2. {largeur} : un carnet pris ouvre sa conversation et dit « agent · date »",
             un.get("session") == ids.get("alpha-un") and un.get("sous", "").startswith("assistant · ")
             and "aucune" not in un.get("sous", ""), f"{un}")
    if neuve is None:
        verifier(f"2. {largeur} : un carnet libre dit « agent · aucune session »",
                 deux.get("session") is None and deux.get("sous") == "batisseur · aucune session", f"{deux}")
        verifier(f"3. {largeur} : renommer et supprimer sur le carnet pris seulement",
                 un.get("renommer") and un.get("supprimer") and not deux.get("renommer") and not deux.get("supprimer"),
                 f"pris={un.get('renommer')}/{un.get('supprimer')}, libre={deux.get('renommer')}/{deux.get('supprimer')}")
    else:
        verifier(f"2. {largeur} : le carnet devenu pris au 9 ouvre sa conversation neuve",
                 deux.get("session") == neuve and deux.get("sous", "").startswith("batisseur · ")
                 and "aucune" not in deux.get("sous", "") and deux.get("renommer") and deux.get("supprimer"), f"{deux}")
    for nom, k in (("pris", un), ("libre", deux)):
        lire = k.get("lire") or {}
        verifier(f"3. {largeur} : le carnet {nom} porte « lire le carnet »",
                 lire.get("carnet") == k.get("carnet") and k.get("titre", "") in (lire.get("label") or ""), f"{lire}")
        if largeur == "téléphone":
            verifier(f"3. {largeur} : l'icône du carnet {nom} est une cible de 44 px", (lire.get("haut") or 0) >= 44, f"{lire}")
    kb = (beta.get("carnets") or [{}])[0]
    verifier(f"4. {largeur} : le carnet porte le symbole de sa conversation", kb.get("etat") == "attend", f"{kb}")
    verifier(f"5. {largeur} : plus de bouton « carnets » à déplier", m.get("boutonCarnets") is False, str(m.get("boutonCarnets")))
    verifier(f"6. {largeur} : sans carnet → « Sessions », carnet clos → « Conversations closes »",
             "libre" in (m.get("sessions") or []) and "ancienne" not in (m.get("sessions") or [])
             and "ancienne" in (m.get("closes") or []), f"{m.get('sessions')} {m.get('closes')}")


def main():
    node = shutil.which("node")
    coffre = fabriquer_coffre()
    try:
        if not verifier("node est disponible pour l'épreuve de la page", bool(node)):
            return 1
        vu, code, sortie, erreurs, ids = derouler(node, coffre)
        if code != 0 or "telephone-replie" not in vu:
            print(sortie[-3000:])
            print(erreurs[-3000:])
        verifier("la page s'est déroulée jusqu'au bout", code == 0 and "telephone-replie" in vu, f"code={code}")
        replie = {p["nom"]: p for p in vu.get("bureau-replie", {}).get("projets") or []}
        verifier("11. par défaut, tout projet est replié, ses carnets cachés",
                 set(replie) == {"Alpha", "Beta"} and all(p.get("deplie") == "false" and p.get("carnetsVisibles") is False
                                                          for p in replie.values()), f"{replie}")
        verifier("11. … et le serveur le dit", vu.get("bureau-replie", {}).get("serveur") == {"Alpha": False, "Beta": False},
                 f"{vu.get('bureau-replie', {}).get('serveur')}")
        verifier("1. replié, Beta porte le plus urgent de ses carnets", (replie.get("Beta") or {}).get("etat") == "attend",
                 f"{replie.get('Beta')}")
        verifier("12. clic sur Alpha → déplié, retenu au serveur",
                 vu.get("clic-projet", {}).get("trouve") and vu.get("bureau", {}).get("serveur") == {"Alpha": True, "Beta": False},
                 f"{vu.get('bureau', {}).get('serveur')}")
        controler("bureau", vu.get("bureau", {}), ids)
        sid = ids.get("alpha-un")
        o = vu.get("clic-pris-apres", {})
        av, ap = o.get("avant") or {}, o.get("apres") or {}
        verifier("7. clic sur un carnet pris → sa conversation s'ouvre",
                 vu.get("clic-pris", {}).get("trouve") and ap.get("courante") == sid, f"{ap.get('courante')} ≠ {sid}")
        verifier("7. … rien n'est créé ni envoyé",
                 ap.get("total") == av.get("total") and (ap.get("tours") or {}).get(sid) == (av.get("tours") or {}).get(sid),
                 f"total {av.get('total')}→{ap.get('total')}, tours {(av.get('tours') or {}).get(sid)}→{(ap.get('tours') or {}).get(sid)}")
        o = vu.get("redirection", {})
        av, ap = o.get("avant") or {}, o.get("apres") or {}
        verifier("8. ouvrir le carnet pris sans sa conversation → l'existante (redirection)",
                 ap.get("courante") == sid and ap.get("total") == av.get("total"), f"courante={ap.get('courante')}, total {av.get('total')}→{ap.get('total')}")
        verifier("8. … sans amorce envoyée dans l'existante",
                 (ap.get("tours") or {}).get(sid) == (av.get("tours") or {}).get(sid),
                 f"tours {(av.get('tours') or {}).get(sid)}→{(ap.get('tours') or {}).get(sid)}")
        o = vu.get("clic-libre-apres", {})
        av, ap = o.get("avant") or {}, o.get("apres") or {}
        neuve = (ap.get("parCarnet") or {}).get(ALPHA_DEUX)
        verifier("9. clic sur un carnet libre → sa conversation naît et s'ouvre",
                 vu.get("clic-libre", {}).get("trouve") and neuve and ap.get("total") == (av.get("total") or 0) + 1
                 and ap.get("courante") == neuve, f"{ap}")
        verifier("9. … l'amorce part", (ap.get("tours") or {}).get(neuve) == 1, f"tours={(ap.get('tours') or {}).get(neuve)}")
        verifier("10. l'icône ouvre la lecture du carnet", vu.get("lecture", {}).get("affiche") == ALPHA_UN, f"{vu.get('lecture')}")
        controler("téléphone", vu.get("telephone", {}), ids, neuve)
        t = {p["nom"]: p for p in vu.get("telephone-replie", {}).get("projets") or []}
        verifier("12. … et le tiroir reste ouvert : le clic ne renvoie pas au fil",
                 vu.get("telephone-replie", {}).get("tiroir") is True, f"{vu.get('telephone-replie', {}).get('tiroir')}")
        verifier("12. replié au téléphone : ses carnets se cachent",
                 (t.get("Alpha") or {}).get("deplie") == "false" and (t.get("Alpha") or {}).get("carnetsVisibles") is False, f"{t.get('Alpha')}")
        verifier("12. … et le serveur le retient pour tous",
                 vu.get("telephone-replie", {}).get("serveur") == {"Alpha": False, "Beta": False},
                 f"{vu.get('telephone-replie', {}).get('serveur')}")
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
    main()
    sys.exit(1 if ECHECS else 0)
