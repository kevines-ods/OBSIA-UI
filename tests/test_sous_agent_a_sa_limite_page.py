#!/usr/bin/env python3
"""Quotas et relais, tranche R3 (US-98) — la carte d'un sous-agent à sa
limite, mesurée dans un vrai Chromium.

Les conversations sont écrites par le magasin, comme les laisserait un
sous-agent claude tombé sur sa limite ; le serveur les relit du disque.

  C1  la carte dit « limite atteinte, reprise à 22:50 » ;
  C2  hors du pli, un choix de version — les autres versions lançables
      seulement — et « Relancer avec cette version » ;
  C3  deux clics : une seule relance, un tour au nom de la personne qui porte
      une carte neuve, même tâche, sur la version choisie ; l'ancienne carte
      n'a plus de bouton et se dit relancée ;
  C4  une carte déjà relancée ne propose plus rien ;
  C5  aucune exception dans la page.

Usage : python3 tests/test_sous_agent_a_sa_limite_page.py [dossier des captures]
"""
from __future__ import annotations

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

ICI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(ICI))
sys.path.insert(0, ICI)

ECHECS: list[str] = []
LIMITE = ("L'agent « claude » n'a pas tenu le tour : Internal error: You've hit your session limit · "
          "resets 10:50pm (Europe/Paris)")


def verifier(nom: str, condition: bool, detail: str = "") -> None:
    marque = "OK " if condition else "ÉCHEC"
    print(f"[{marque}] {nom}" + (f" — {detail}" if detail and not condition else ""))
    if not condition:
        ECHECS.append(nom)


def main() -> None:
    node = shutil.which("node")
    if not node:
        verifier("node est disponible", False)
        return
    coffre = tempfile.mkdtemp(prefix="obsia-r3-page-")
    donnees = tempfile.mkdtemp(prefix="obsia-r3-donnees-")
    os.makedirs(os.path.join(coffre, "OBSIA", "IA", "agents"))
    for nom in ("assistant", "contradicteur"):
        with open(os.path.join(coffre, "OBSIA", "IA", "agents", f"{nom}.md"), "w", encoding="utf-8") as f:
            f.write(f"---\nname: {nom}\ndescription: un agent\nread_only: true\n---\n\nBonjour.\n")
    avant = dict(os.environ)
    os.environ.update({"OBSIA_UI_TOKEN": "j", "OBSIA_VAULT_PATH": coffre, "OBSIA_UI_HOST": "127.0.0.1",
                       "OBSIA_UI_PORT": "0", "OBSIA_UI_DATA": donnees})
    from obsia_ui import config, limites, server, versions as module_versions
    from obsia_ui.session import MagasinDeSessions
    try:
        with contextlib.redirect_stderr(io.StringIO()):
            srv = server.construire_serveur(config.charger())
    finally:
        os.environ.clear()
        os.environ.update(avant)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{srv.server_address[1]}"

    try:
        registre = module_versions.Registre(donnees)
        claude = registre.creer("contra (claude)", "contradicteur", "acp:claude", "", niveau="confiance",
                                catalogue="sous-agent")
        opencode = registre.creer("contra (opencode)", "contradicteur", "acp:opencode", "", niveau="confiance",
                                  catalogue="sous-agent")
        versions = [
            {"id": claude["id"], "nom": claude["nom"], "agent": "contradicteur", "outil": "acp:claude",
             "mcp": [], "niveau": "confiance", "bac": False, "reseau": "direct", "lancable": True, "raison": ""},
            {"id": opencode["id"], "nom": opencode["nom"], "agent": "contradicteur", "outil": "acp:opencode",
             "mcp": [], "niveau": "confiance", "bac": False, "reseau": "direct", "lancable": True, "raison": ""},
            {"id": "v-hs", "nom": "contra (hors service)", "agent": "contradicteur", "outil": "acp:vibe",
             "mcp": [], "niveau": "prudent", "bac": True, "reseau": "relais", "lancable": False, "raison": "bwrap absent"},
            {"id": "v-prudent", "nom": "contra (prudent)", "agent": "contradicteur", "outil": "acp:claude",
             "mcp": [], "niveau": "prudent", "bac": True, "reseau": "relais", "lancable": True, "raison": ""},
        ]
        # Relecture de R3 (F5) : une version que la carte dit lançable mais que
        # le registre ne connaît pas — le serveur refuse sans rien publier.
        fantome = [versions[0], {**versions[1], "id": "v-fantome", "nom": "contra (fantôme)"}]
        magasin = MagasinDeSessions(donnees)

        def conversation(relancee: bool, choix: list | None = None) -> str:
            s = magasin.creer(agent="assistant", fournisseur="acp", modele="claude")
            t = magasin.demarrer_tour(s, "Délègue la relecture.")
            t.reponse = "Je propose un sous-agent."
            carte = {"id": f"carte{int(relancee)}{'f' if choix else ''}", "statut": "limite", "appelant": "assistant",
                     "tache": "relire le plan", "chemins": ["EN-VRAC"], "version_id": claude["id"],
                     "versions": choix or versions, "compte_rendu": LIMITE,
                     "limite": limites.lire_limite(LIMITE, "claude", 1797450000.0, "Europe/Paris")}
            if relancee:
                carte["relancee"] = True
            magasin.poser_sous_agent(s, t, carte)
            magasin.terminer_tour(s, t)
            return s.id

        deja = conversation(True)
        a_relancer = conversation(False)
        refusee = conversation(False, fantome)
        sortie = subprocess.run([node, os.path.join(ICI, "sous_agent_a_sa_limite_page.mjs"), f"{base}/?token=j",
                                 a_relancer, deja, refusee] + sys.argv[1:2],
                                capture_output=True, text=True, timeout=240)
    finally:
        srv.shutdown()
        srv.server_close()
        shutil.rmtree(coffre, ignore_errors=True)
        shutil.rmtree(donnees, ignore_errors=True)

    vu = {}
    for ligne in sortie.stdout.splitlines():
        with contextlib.suppress(ValueError):
            o = json.loads(ligne)
            vu[o.get("scenario")] = o
    if not vu:
        verifier("le navigateur a rendu ses mesures", False, (sortie.stderr or "")[-600:])
        return

    a = vu.get("avant") or {}
    verifier("C1 la carte dit « limite atteinte, reprise à 22:50 »",
             any("limite atteinte, reprise à 22:50" in r for r in a.get("resumes") or []), f"{a}")
    verifier("C2 un bouton de relance, hors du pli", a.get("boutons") == 1 and a.get("horsDuPli") is True, f"{a}")
    verifier("C2b le choix ne propose que les autres versions lançables",
             a.get("options") == ["contra (opencode)", "contra (prudent)"], f"{a.get('options')}")
    verifier("C2c la version choisie dit son droit et son bac avant le clic",
             a.get("droit", "").startswith("Confiance") and a.get("bac", "").startswith("Hors bac"), f"{a}")
    o = vu.get("autre") or {}
    verifier("C2d changer de version redit son droit et son bac",
             o.get("droit", "").startswith("Prudent") and o.get("bac", "").startswith("Dans le bac"), f"{o}")
    p = vu.get("apres") or {}
    verifier("C3 deux clics : une seule relance, au nom de la personne",
             p.get("relances") == 1 and "relire le plan" in (p.get("texte") or "")
             and "contra (opencode)" in (p.get("texte") or ""), f"{p}")
    verifier("C3b la relance porte une carte neuve : même tâche, version choisie",
             (p.get("carte") or {}).get("tache") == "relire le plan"
             and (p.get("carte") or {}).get("version_id") == opencode["id"], f"{p.get('carte')}")
    verifier("C3c l'ancienne carte n'a plus de bouton et se dit relancée",
             p.get("boutons") == 0 and p.get("relancee") == 1, f"{p}")
    r = vu.get("refus") or {}
    verifier("C6 après un refus qui ne publie rien, le bouton se reclique",
             r.get("boutons") == 1 and r.get("grises") == 0, f"{r}")
    d = vu.get("deja") or {}
    verifier("C4 une carte déjà relancée ne propose plus rien",
             d.get("boutons") == 0 and d.get("relancee") == 1, f"{d}")
    verifier("C5 aucune exception dans la page", (vu.get("console") or {}).get("erreurs") == [],
             f"{vu.get('console')}")


if __name__ == "__main__":
    main()
    print(f"\n{len(ECHECS)} échec(s)" + (" :\n  - " + "\n  - ".join(ECHECS) if ECHECS else "."))
    sys.exit(1 if ECHECS else 0)
