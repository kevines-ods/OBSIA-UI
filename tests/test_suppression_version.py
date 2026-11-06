"""Suppression d'une version d'agent depuis l'interface.

Le serveur sait supprimer (`POST /versions/<id>/suppression`, testé par
`test_agents_et_modeles.py`) ; cette suite verrouille le **geste de la page**,
rejoué dans un vrai Chromium : un clic sur le nom d'une version ouvre son
édition, le bouton « Supprimer » y est visible, la confirmation est demandée,
rien ne part si elle est annulée, et sinon `POST /versions/<id>/suppression`
part, la version quitte la liste et le formulaire se referme.

Usage : python3 tests/test_suppression_version.py
"""

import contextlib
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import urllib.request
import urllib.error

RACINE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
ICI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, RACINE)
sys.path.insert(0, ICI)

ECHECS = []


def verifier(nom, condition, detail=""):
    print(f"[{'OK ' if condition else 'ÉCHEC'}] {nom}" + (f" — {detail}" if detail and not condition else ""))
    if not condition:
        ECHECS.append(nom)
    return condition


AGENT = """---
schema: 1
kind: agent
name: assistant
description: un agent
read_only: false
---

# assistant de test
"""


def fabriquer_coffre():
    coffre = tempfile.mkdtemp(prefix="obsia-suppr-page-coffre-")
    os.makedirs(os.path.join(coffre, "OBSIA", "IA", "agents"))
    with open(os.path.join(coffre, "OBSIA", "IA", "agents", "assistant.md"), "w", encoding="utf-8") as f:
        f.write(AGENT)
    return coffre


def requete(methode, url, jeton, corps=None):
    data = json.dumps(corps).encode("utf-8") if corps is not None else None
    req = urllib.request.Request(
        url, data=data, method=methode,
        headers={"Authorization": f"Bearer {jeton}", "Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=5) as rep:
            return rep.status, json.loads(rep.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read().decode("utf-8"))


def main():
    node = shutil.which("node")
    if not verifier("node est disponible pour l'épreuve de la page", bool(node)):
        return 1
    coffre = fabriquer_coffre()
    donnees = tempfile.mkdtemp(prefix="obsia-suppr-page-donnees-")
    avant = dict(os.environ)
    os.environ.update({
        "OBSIA_UI_TOKEN": "j",
        "OBSIA_VAULT_PATH": coffre,
        "OBSIA_UI_HOST": "127.0.0.1",
        "OBSIA_UI_PORT": "0",
        "OBSIA_UI_DATA": donnees,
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
    base = f"http://127.0.0.1:{srv.server_address[1]}"
    try:
        # Serveur : la route existe, et 404 sur un identifiant inconnu.
        st, cree = requete("POST", f"{base}/versions", "j",
                           {"nom": "servante", "agent": "assistant", "outil": "openai_compat",
                            "modele": "", "ecrire": False})
        verifier("le serveur crée une version (201)", st == 201, f"HTTP {st}")
        st, rep = requete("POST", f"{base}/versions/{cree['id']}/suppression", "j", {})
        verifier("POST /versions/<id>/suppression répond 200", st == 200, f"HTTP {st} {rep}")
        st, rep = requete("POST", f"{base}/versions/{cree['id']}/suppression", "j", {})
        verifier("supprimer deux fois répond 404", st == 404, f"HTTP {st} {rep}")

        sortie = subprocess.run(
            [node, os.path.join(ICI, "suppression_version.mjs"), f"{base}/?token=j"],
            capture_output=True, text=True, timeout=240)
        _, etat = requete("GET", f"{base}/versions", "j")
    finally:
        srv.shutdown()
        srv.server_close()
        fil.join(timeout=5)
        shutil.rmtree(donnees, ignore_errors=True)

    vu = {}
    for ligne in sortie.stdout.splitlines():
        try:
            o = json.loads(ligne)
        except ValueError:
            continue
        vu[o.get("scenario")] = o
    if sortie.returncode != 0:
        print(sortie.stdout[-3000:])
        print(sortie.stderr[-3000:])
    verifier("la page s'est déroulée jusqu'au bout (Chromium)", sortie.returncode == 0, f"rc={sortie.returncode}")

    cree_s = vu.get("versions-creees", {})
    v1, v2 = cree_s.get("v1"), cree_s.get("v2")
    verifier("deux versions créées pour le geste", bool(v1 and v2), f"{cree_s}")

    ed = vu.get("edition-ouverte", {})
    verifier("un clic sur le nom ouvre l'édition du formulaire",
             ed.get("formulaireVisible") is True, f"{ed}")
    verifier("le bouton « Supprimer » est visible dans l'édition",
             ed.get("supprimerVisible") is True, f"{ed}")

    ann = vu.get("annulation", {})
    verifier("la confirmation est demandée avant toute suppression",
             "supprimer" in (ann.get("confirmationDemandee") or "").lower(),
             f"{ann.get('confirmationDemandee')!r}")
    verifier("annulée, la confirmation n'envoie aucune requête de suppression",
             not any("suppression" in r for r in (ann.get("requetes") or [])),
             f"{ann.get('requetes')}")
    verifier("annulée, la version reste dans la liste",
             "à supprimer" in (ann.get("liste") or ""), f"{ann.get('liste')!r}")

    sup = vu.get("suppression", {})
    verifier("confirmée, la requête POST /versions/<id>/suppression part",
             any(r == f"POST /versions/{v1}/suppression" for r in (sup.get("requetes") or [])),
             f"{sup.get('requetes')}")
    verifier("la version supprimée quitte la liste, l'autre reste",
             "à supprimer" not in (sup.get("liste") or "") and "à garder" in (sup.get("liste") or ""),
             f"{sup.get('liste')!r}")
    verifier("le formulaire d'édition se referme après la suppression",
             sup.get("formulaireVisible") is False, f"{sup}")
    verifier("le serveur ne connaît plus que la version gardée",
             [v.get("nom") for v in etat.get("versions", [])] == ["à garder"],
             f"{[v.get('nom') for v in etat.get('versions', [])]}")

    print()
    if ECHECS:
        print(f"{len(ECHECS)} vérification(s) en échec :")
        for nom in ECHECS:
            print(f"  - {nom}")
        return 1
    print("Toutes les vérifications passent.")
    return 0


if __name__ == "__main__":
    issue = main()
    sys.exit(1 if ECHECS else (issue or 0))
