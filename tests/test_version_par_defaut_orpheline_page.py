"""Phase 24, tranche E2 — un défaut orphelin reste listé et coché dans le
sous-menu « Version par défaut » (relecture #91, R4), mesuré dans un vrai
Chromium.

  0. Le serveur dit la version orpheline, et le défaut la désigne.
  1. La liste montre la version orpheline avec son badge et sa raison —
     observé.
  2. Le sous-menu liste la version orpheline — elle est le défaut — et la
     coche, avec le badge — observé.
  3. L'édition de la version orpheline dit pourquoi dans le formulaire ;
     « Annuler » referme, cache la raison et efface le marqueur — observé.
  3d. Le title du badge et la raison du formulaire disent la même chose
      (une seule copie de la phrase, partagée) — observé.

Usage : python3 tests/test_version_par_defaut_orpheline_page.py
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

RACINE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
ICI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, RACINE)
sys.path.insert(0, ICI)

ECHECS = []

ID_ORPHELINE = "v-orpheline-1"

# Une version dont l'agent « disparu » n'est déclaré par aucun coffre : le
# serveur la garde, et la dit orpheline. Elle est le défaut — le cas que la
# relecture #91 (R4) demandait de couvrir : avant la correction, le filtre
# `!v.orpheline` du sous-menu la faisait disparaître, coche comprise.
VERSIONS = {
    "versions": [{
        "id": ID_ORPHELINE,
        "nom": "parti (vibe)",
        "agent": "disparu",
        "outil": "ollama",
        "modele": "",
        "ecrire": False,
        "mcp": [],
        "mcp_disparus": [],
        "effort": "normal",
    }],
    "defaut": ID_ORPHELINE,
}

AGENT = """---
schema: 1
kind: agent
name: assistant
description: un agent
read_only: false
---

# assistant de test
"""


def verifier(nom, condition, detail=""):
    print(f"[{'OK ' if condition else 'ÉCHEC'}] {nom}" + (f" — {detail}" if detail else ""))
    if not condition:
        ECHECS.append(nom)
    return condition


def fabriquer_coffre():
    coffre = tempfile.mkdtemp(prefix="obsia-24e2-orph-page-coffre-")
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
    with urllib.request.urlopen(req, timeout=5) as rep:
        return rep.status, json.loads(rep.read().decode("utf-8"))


def derouler(node, coffre):
    """Un serveur sur le coffre, la page jouée dans Chromium ; rend ce
    qu'elle a émis, plus l'état des versions côté serveur."""
    donnees = tempfile.mkdtemp(prefix="obsia-24e2-orph-page-donnees-")
    with open(os.path.join(donnees, "versions.json"), "w", encoding="utf-8") as f:
        json.dump(VERSIONS, f, ensure_ascii=False, indent=2)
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
        sortie = subprocess.run(
            [node, os.path.join(ICI, "phase24e2_orpheline.mjs"), f"{base}/?token=j", ID_ORPHELINE],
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
    return vu, sortie, etat


def main():
    node = shutil.which("node")
    coffre = fabriquer_coffre()
    try:
        if not verifier("node est disponible pour l'épreuve de la page", bool(node)):
            return
        vu, sortie, etat = derouler(node, coffre)
        if sortie.returncode != 0:
            print(sortie.stdout[-3000:])
            print(sortie.stderr[-3000:])
        verifier("la page s'est déroulée jusqu'au bout",
                 sortie.returncode == 0 and "ferme" in vu,
                 f"returncode={sortie.returncode}")

        # 0. Le serveur dit la version orpheline, et le défaut la désigne.
        verifier(
            "0. le serveur dit la version orpheline, et le défaut la désigne",
            etat.get("defaut") == ID_ORPHELINE
            and any(v.get("id") == ID_ORPHELINE and v.get("orpheline") is True
                    for v in etat.get("versions", [])),
            f"defaut={etat.get('defaut')!r}, versions={etat.get('versions')}",
        )

        # 1. La liste montre la version orpheline avec son badge et sa raison.
        liste = vu.get("liste", {})
        badge = liste.get("badge") or {}
        verifier(
            "1. la liste montre le badge « orpheline », avec sa raison en title (US-66)",
            badge.get("texte") == "orpheline"
            and "n'est plus déclaré" in (badge.get("titre") or "")
            and "disparu" in (badge.get("titre") or "")
            # La raison ne dit pas « ne s'ouvre plus » : le formulaire d'édition
            # vient de s'ouvrir et permet de réparer (relecture #91, S1).
            and "enregistrer" in (badge.get("titre") or "")
            and "ne s'ouvre plus" not in (badge.get("titre") or ""),
            f"badge={badge}",
        )

        # 2. Le sous-menu liste la version orpheline, cochée, avec le badge.
        menu = vu.get("menu", {})
        entrees = menu.get("entrees") or []
        orpheline = next((e for e in entrees if e.get("valeur") == ID_ORPHELINE), None)
        verifier(
            "2. le sous-menu liste la version orpheline, même devenue orpheline (US-67)",
            orpheline is not None and "parti (vibe)" in (orpheline.get("texte") or ""),
            f"entrées={entrees}",
        )
        verifier(
            "2b. la version orpheline est cochée : c'est le défaut (US-67)",
            orpheline is not None and orpheline.get("coche") == "true",
            f"orpheline={orpheline}",
        )
        verifier(
            "2c. le sous-menu porte le badge « orpheline » sur l'entrée (US-67)",
            orpheline is not None and orpheline.get("badge") is True,
            f"orpheline={orpheline}",
        )

        # 3. L'édition dit pourquoi ; « Annuler » referme et efface le marqueur.
        edi = vu.get("edition", {})
        verifier(
            "3. l'édition d'une version orpheline dit pourquoi, dans le formulaire (US-66)",
            edi.get("raisonVisible") is True
            and "n'est plus déclaré" in (edi.get("raisonTexte") or "")
            and "disparu" in (edi.get("raisonTexte") or "")
            # La raison ne dit pas « ne s'ouvre plus » : le formulaire d'édition
            # vient de s'ouvrir et permet de réparer (relecture #91, S1).
            and "enregistrer" in (edi.get("raisonTexte") or "")
            and "ne s'ouvre plus" not in (edi.get("raisonTexte") or ""),
            f"visible={edi.get('raisonVisible')}, texte={edi.get('raisonTexte')!r}",
        )
        verifier(
            "3b. le sélecteur agent est vide : l'agent n'est plus déclaré",
            edi.get("agentVide") is True,
            f"agentVide={edi.get('agentVide')}",
        )
        verifier(
            "3d. le title du badge et la raison du formulaire disent la même chose (texte partagé, relecture #91, U1)",
            edi.get("titreBadge") is not None and edi.get("titreBadge") == edi.get("raisonTexte"),
            f"titre={edi.get('titreBadge')!r}, raison={edi.get('raisonTexte')!r}",
        )
        ferme = vu.get("ferme", {})
        verifier(
            "3c. « Annuler » referme : la raison est cachée, le marqueur effacé",
            ferme.get("raisonVisible") is False and ferme.get("marqueurEfface") is True,
            f"raison={ferme.get('raisonVisible')}, marqueur={ferme.get('marqueurEfface')}",
        )
    finally:
        shutil.rmtree(coffre, ignore_errors=True)

    print()
    if ECHECS:
        print(f"{len(ECHECS)} échec(s) :")
        for e in ECHECS:
            print(f"  - {e}")
        sys.exit(1)
    print("Phase 24 E2 (page, défaut orphelin) : tout est vert.")


if __name__ == "__main__":
    issue = main()
    # Un `return` tôt dans main() — un critère en échec avant le bilan — sortait
    # en code 0 alors qu'un [ÉCHEC] était affiché : la CI croyait la suite
    # verte. Le code de sortie suit donc la liste des échecs.
    sys.exit(1 if ECHECS else (issue or 0))
