"""La garde du téléphone (M7) : chaque écran, ouvert à 390 × 844 sur un coffre
chargé — sept agents, neuf versions, des noms longs.

Née d'un défaut livré en M5 : agents et versions s'affichaient côte à côte dans
« Projets en attente », versions visibles même repliées. Les 44 px étaient tenus,
et le coffre d'essai n'avait qu'un agent et une version : rien ne l'a vu.

Pour chaque écran (fil, conversations repliées puis dépliées, page d'un projet
en deux temps, son équipe, Réglages et chacune de ses entrées) :

  1. aucun élément `hidden` ne s'affiche (une règle CSS peut écraser l'attribut) ;
  2. aucun texte n'est écrasé : trois lignes ou plus sous 45 % de la largeur ;
  3. rien ne déborde de l'écran, hors de ce qui défile dans son cadre ;
  4. aucune cible sous 44 × 44 px au doigt ;
  5. un titre de section du menu tient contre son trait (10 px au plus).

Usage : python3 tests/test_ecrans_au_telephone.py [dossier de captures]
Avec un dossier, chaque écran y est aussi photographié : ces images se montrent
avant toute PR qui touche l'écran (DESIGN §1 bis). THEME=dark pour le sombre.
"""

import json
import os
import shutil
import subprocess
import sys
import tempfile

ICI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(ICI, ".."))
sys.path.insert(0, ICI)

from test_projets_en_attente import carnet, client, demarrer, ecrire  # noqa: E402

AGENTS = ["administrateur", "assistant", "batisseur", "codeur", "contradicteur", "depanneur-accompagne", "visionnaire"]
VERSIONS = {
    "administrateur": ["admin-sonnet"], "assistant": ["assistant-sonnet", "assistant (mistral)", "assistant local qwen"],
    "batisseur": ["batisseur-opus", "batisseur-sonnet", "batisseur (mistral-medium)"], "codeur": ["codeur-qwen"],
    "visionnaire": ["vision-sonnet"],
}
PROJETS = ["Données sensibles", "Idées", "Optimisation écosystèmes OBSIA", "poste_belle_maman", "réorientation-professionnelle"]
CONTROLES = (
    ("cachesAffiches", "aucun élément replié ne s'affiche"),
    ("ecrases", "aucun texte écrasé en colonne étroite"),
    ("debordent", "rien ne déborde de l'écran"),
    ("petites", "aucune cible sous 44 × 44 px"),
    ("decolles", "chaque titre de section touche son trait"),
)
ECHECS = []


def verifier(nom, condition, detail=""):
    print(f"[{'OK ' if condition else 'KO '}] {nom}" + ("" if condition else f" — {detail}"))
    if not condition:
        ECHECS.append(nom)


def main():
    import fake_openai

    captures = os.path.abspath(sys.argv[1]) if len(sys.argv) > 1 else ""
    if captures:
        os.makedirs(captures, exist_ok=True)
    racine = tempfile.mkdtemp(prefix="obsia-telephone-")
    coffre = os.path.join(racine, "coffre")
    donnees = os.path.join(racine, "donnees")
    os.makedirs(donnees)
    for a in AGENTS:
        ecrire(os.path.join(coffre, "OBSIA", "IA", "agents", f"{a}.md"),
               f"---\nname: {a}\ndescription: l'agent {a}\nread_only: true\n---\n\nBonjour.\n")
    ouvert = carnet(coffre, "OBSIA-UI", "2026-12-19-OBSIA-UI-menu-conversations.md", "batisseur",
                    titre="OBSIA-UI — le menu Conversations et la page d'un projet")
    carnet(coffre, "Sécurisation du homelab", "2026-12-06-securisation-du-homelab.md", "administrateur")
    clos = carnet(coffre, "OBSIA-UI", "2026-12-01-OBSIA-UI-ancien.md", "assistant")
    for p in PROJETS:
        os.makedirs(os.path.join(coffre, "PROJETS", p))

    modeles, port = fake_openai.demarrer()
    avant = dict(os.environ)
    os.environ.update({
        "OBSIA_UI_TOKEN": "j", "OBSIA_VAULT_PATH": coffre, "OBSIA_UI_HOST": "127.0.0.1", "OBSIA_UI_PORT": "0",
        "OBSIA_UI_DATA": donnees, "HOME": racine,
        "OBSIA_UI_OPENAI_BASE_URL": f"http://127.0.0.1:{port}", "OBSIA_UI_OPENAI_API_KEY": "bonne-cle",
    })
    from obsia_ui import config, server
    srv = demarrer(config, server)
    try:
        appel = client(srv)
        for agent, noms in VERSIONS.items():
            for nom in noms:
                st, r = appel("POST", "/versions", {"nom": nom, "agent": agent, "outil": "openai_compat", "modele": "test-model"})
                verifier(f"préparation : version {nom}", st == 201, f"HTTP {st} {r}")
        # Une conversation dans chaque section du menu.
        for corps in ({"agent": "assistant"}, {"agent": "batisseur", "chantier": ouvert}, {"agent": "assistant", "chantier": clos}):
            st, r = appel("POST", "/sessions", {"fournisseur": "openai_compat", "modele": "test-model", **corps})
            verifier(f"préparation : conversation {corps.get('chantier', 'sans carnet')}", st == 201, f"HTTP {st} {r}")
        carnet(coffre, "OBSIA-UI", "2026-12-01-OBSIA-UI-ancien.md", "assistant", statut="clos")

        node = shutil.which("node", path="/usr/bin:/usr/local/bin:" + os.environ.get("PATH", ""))
        verifier("node est disponible", bool(node))
        if not node:
            return
        url = f"http://127.0.0.1:{srv.server_address[1]}/?token=j"
        sortie = subprocess.run([node, os.path.join(ICI, "ecrans_au_telephone.mjs"), url] + ([captures] if captures else []),
                                capture_output=True, text=True, timeout=240)
        vus = [json.loads(ligne) for ligne in sortie.stdout.splitlines() if ligne.startswith("{")]
        noms = [v["scenario"] for v in vus]
        verifier("chaque écran a été ouvert", sortie.returncode == 0 and len(noms) >= 15
                 and {"fil", "conversations-depliees", "projet-agent", "projet-version", "projet-equipe", "projet-equipe-version", "projet-sous-agents", "reglages", "agents"} <= set(noms),
                 f"{noms} {sortie.stderr[-400:]}")
        for v in vus:
            ecran = v["scenario"]
            verifier(f"{ecran} : l'écran a du contenu", v["elements"] > 10, v["elements"])
            verifier(f"{ecran} : la page ne défile pas en largeur", v["largeurPage"] <= 390, v["largeurPage"])
            for cle, dit in CONTROLES:
                verifier(f"{ecran} : {dit}", not v[cle], v[cle][:6])
    finally:
        srv.shutdown()
        modeles.shutdown()
        os.environ.clear()
        os.environ.update(avant)
        shutil.rmtree(racine, ignore_errors=True)


if __name__ == "__main__":
    main()
    print(f"\n{len(ECHECS)} échec(s) : {ECHECS}" if ECHECS else "\nToutes les vérifications passent.")
    sys.exit(1 if ECHECS else 0)
