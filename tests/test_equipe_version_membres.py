"""Tranche 3 (version par ligne d'équipe) : chaque membre prend la version de SA ligne.

Une ligne `version:<nom> | rôle` donne au membre son agent, son outil et son
modèle (tranche 1). Jusqu'ici, son tour chargeait pourtant une version
**devinée** (`_version_pour_agent` : la version étoilée de l'agent, la version
par défaut, ou la première de l'agent) — MCP, effort et harnais d'une autre version que la sienne — et un
membre sur pont tournait sur le modèle par défaut du pont, faute de
`modele_outil`. Règle de Kev (Q1, 2026-11-22) : la ligne l'emporte.

  1. Ticket de la boucle vers un membre à ligne : son tour part sur l'outil, le
     modèle du pont et l'effort de la version de sa ligne, pas de la devinée.
  2. Bloc `delegation` vers un membre à ligne : la version de sa ligne
     l'emporte sur l'outil et le modèle que le ticket écrit.
  3. Délégation hors équipe : rien ne change, le ticket fixe l'outil et le
     modèle, la version reste devinée.

Usage : python3 tests/test_equipe_version_membres.py
"""

import contextlib
import io
import json
import os
import subprocess
import sys
import tempfile
import threading

RACINE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
ICI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, RACINE)
sys.path.insert(0, ICI)

from test_boucle_plan import AGENT, CARNET, CARNET_TEXTE, attendre, requete  # noqa: E402
from test_boucle_moteur import reponse as registre_json  # noqa: E402
from test_registre_de_progression import SCHEMA  # noqa: E402

ECHECS = []


def verifier(nom, condition, detail=""):
    print(f"[{'OK ' if condition else 'ÉCHEC'}] {nom}" + (f" — {detail}" if detail and not condition else ""))
    if not condition:
        ECHECS.append(nom)


EQUIPE = """---
nom: lignes
chantier: {carnet}
agents:
  - version:v-gest | gestionnaire
  - version:v-visio | relecteur
---
Une équipe dont chaque membre nomme sa version.
"""

REPONSES = []


def _sequence_scriptee():
    import fake_openai
    if fake_openai.tour_de_travail(fake_openai.DERNIER_CORPS):
        return [{"choices": [{"delta": {"content": fake_openai.TRAVAIL}}]}]
    texte = REPONSES.pop(0) if REPONSES else "plus rien de prévu"
    return [{"choices": [{"delta": {"content": texte}}]}]


def main():
    import fake_openai
    from obsia_ui import config, registre, server
    from obsia_ui.gestionnaire import commun
    from obsia_ui.gestionnaire.mcp import McpMixin
    from obsia_ui.gestionnaire.sessions import SessionsMixin
    from obsia_ui.gestionnaire.versions import VersionsMixin
    from obsia_ui.providers.base import Morceau

    fake_openai.SCENARIOS["gest-lignes"] = _sequence_scriptee
    REPONSES.extend([
        "1. [visionnaire] relire -> un avis",
        registre_json(membre="visionnaire", consigne="relis le cadrage"),
        registre_json(satisfaite=True, membre="", consigne=""),
    ])

    class FauxPont:
        def fermer(self):
            pass

        def nouveau_tour(self):
            pass

        def annuler(self):
            pass

        def repondre(self, prompt_systeme, instruction, historique=None):
            yield Morceau(type="reponse", texte="relu")

    racine = tempfile.mkdtemp(prefix="obsia-equipe-version-membres-")
    coffre = os.path.join(racine, "coffre")
    donnees = os.path.join(racine, "donnees")
    binaires = os.path.join(racine, "bin")
    os.makedirs(os.path.join(coffre, *registre.CHEMIN_SCHEMA[:-1]))
    with open(os.path.join(coffre, *registre.CHEMIN_SCHEMA), "w") as f:
        json.dump(SCHEMA, f)
    os.makedirs(os.path.join(coffre, "OBSIA", "IA", "agents"), exist_ok=True)
    equipes = os.path.join(coffre, "PROJETS", "OBSIA-UI", "documents", "équipes")
    os.makedirs(equipes)
    os.makedirs(os.path.join(coffre, "PROJETS", "OBSIA-UI", "carnets"))
    os.makedirs(os.path.join(coffre, "_MAINTENANCE"))
    os.makedirs(donnees)
    os.makedirs(binaires)
    with open(os.path.join(coffre, CARNET), "w") as f:
        f.write(CARNET_TEXTE)
    for nom in ("assistant", "visionnaire", "etranger"):
        with open(os.path.join(coffre, "OBSIA", "IA", "agents", f"{nom}.md"), "w") as f:
            f.write(AGENT.format(nom=nom))
    with open(os.path.join(equipes, "lignes.md"), "w") as f:
        f.write(EQUIPE.format(carnet=CARNET))
    # un faux pont, pour que l'outil « acp:opencode » soit connu de la machine
    with open(os.path.join(binaires, "opencode"), "w") as f:
        f.write(f"#!{sys.executable}\nimport sys\nsys.exit(0)\n")
    os.chmod(os.path.join(binaires, "opencode"), 0o755)
    for commande in (["init", "-q", "-b", "main"], ["config", "user.name", "essai"],
                     ["config", "user.email", "essai@exemple.invalid"], ["add", "-A"], ["commit", "-qm", "départ"]):
        subprocess.run(["git", "-C", coffre, *commande], capture_output=True)

    serveur_openai, port = fake_openai.demarrer()
    avant = dict(os.environ)
    os.environ.update({
        "OBSIA_UI_TOKEN": "j", "OBSIA_VAULT_PATH": coffre, "OBSIA_UI_HOST": "127.0.0.1",
        "OBSIA_UI_PORT": "0", "OBSIA_UI_DATA": donnees, "HOME": racine,
        "PATH": binaires + os.pathsep + os.environ.get("PATH", ""),
        "OBSIA_UI_OPENAI_BASE_URL": f"http://127.0.0.1:{port}/v1",
        "OBSIA_UI_OPENAI_API_KEY": "bonne-cle",
    })
    with contextlib.redirect_stderr(io.StringIO()):
        srv = server.construire_serveur(config.charger())
    fil = threading.Thread(target=srv.serve_forever, daemon=True)
    fil.start()
    base = f"http://127.0.0.1:{srv.server_address[1]}"

    # La devinée est créée d'abord : `_version_pour_agent` la prendrait.
    versions = srv.dependances.registre_versions
    v_devinee = versions.creer("v-visio-devinee", "visionnaire", "acp:opencode", "modele-devine")
    versions.regler_effort(v_devinee["id"], "faible")
    v_visio = versions.creer("v-visio", "visionnaire", "acp:opencode", "modele-de-ligne")
    versions.regler_effort(v_visio["id"], "eleve")
    versions.creer("v-gest", "assistant", "openai_compat", "gest-lignes")

    class G(SessionsMixin, VersionsMixin, McpMixin):
        def __init__(self, deps):
            self.deps = deps

    g = G(srv.dependances)
    magasin = srv.dependances.magasin
    captures = []
    origine = commun._construire_fournisseur

    def faux_construire(cfg, fournisseur, modele, **kw):
        captures.append({"fournisseur": fournisseur, "modele": modele,
                         "modele_outil": kw.get("modele_outil"), "effort": kw.get("effort")})
        if fournisseur == "acp":
            return FauxPont()
        return origine(cfg, fournisseur, modele, **kw)

    def phase(sid):
        _, e = requete("GET", f"{base}/sessions/{sid}")
        return e, (e.get("boucle") or {})

    commun._construire_fournisseur = faux_construire
    try:
        # 1. ticket de la boucle
        st, s = requete("POST", f"{base}/sessions", {"equipe": "lignes"})
        verifier("session d'équipe créée", st == 201, f"HTTP {st} {s}")
        sid = s["id"]
        requete("POST", f"{base}/sessions/{sid}/boucle", {"demande": "cadrer"})
        verifier("plan en revue", attendre(lambda: phase(sid)[1].get("phase") == "revue"), f"{phase(sid)[1]}")
        requete("POST", f"{base}/sessions/{sid}/revue", {"decision": "approuver"})
        verifier("la boucle finit", attendre(lambda: phase(sid)[1].get("phase") == "finie"), f"{phase(sid)[1]}")
        pont = [c for c in captures if c["fournisseur"] == "acp"]
        verifier("1. le membre du ticket a tourné sur son pont", len(pont) == 1, f"{captures}")
        verifier("1. ticket : le pont reçoit le modèle de la version de la ligne",
                 pont[:1] and pont[0]["modele_outil"] == "modele-de-ligne", f"{pont}")
        verifier("1. ticket : l'effort est celui de la ligne, pas de la version devinée",
                 pont[:1] and pont[0]["effort"] == "eleve", f"{pont}")

        # 2. bloc `delegation` vers le membre : la ligne l'emporte sur le ticket
        session = magasin.obtenir(sid)
        n = len(captures)
        t = magasin.demarrer_tour(session, "délègue au relecteur", agent="assistant")
        g._traiter_delegation(session, t, {"agent": "visionnaire", "fournisseur": "openai_compat",
                                           "modele": "test-model", "instruction": "relis"})
        attendre(lambda: len(captures) > n and all(x.termine for x in magasin.obtenir(sid).tours))
        delegue = captures[n:n + 1]
        verifier("2. délégation : l'outil de la ligne l'emporte sur celui du ticket",
                 delegue and (delegue[0]["fournisseur"], delegue[0]["modele"]) == ("acp", "opencode"), f"{delegue}")
        verifier("2. délégation : le pont reçoit le modèle de la ligne",
                 delegue and delegue[0]["modele_outil"] == "modele-de-ligne", f"{delegue}")
        verifier("2. délégation : l'effort est celui de la ligne",
                 delegue and delegue[0]["effort"] == "eleve", f"{delegue}")

        # 3. hors équipe : le ticket décide, comme avant
        n = len(captures)
        t = magasin.demarrer_tour(session, "délègue hors équipe", agent="assistant")
        g._traiter_delegation(session, t, {"agent": "etranger", "fournisseur": "openai_compat",
                                           "modele": "test-model", "instruction": "regarde"})
        attendre(lambda: len(captures) > n and all(x.termine for x in magasin.obtenir(sid).tours))
        hors = captures[n:n + 1]
        verifier("3. hors équipe : l'outil et le modèle du ticket restent",
                 hors and (hors[0]["fournisseur"], hors[0]["modele"], hors[0]["modele_outil"])
                 == ("openai_compat", "test-model", ""), f"{hors}")
    finally:
        commun._construire_fournisseur = origine
        srv.shutdown()
        srv.server_close()
        fil.join(timeout=5)
        serveur_openai.shutdown()
        serveur_openai.server_close()
        os.environ.clear()
        os.environ.update(avant)

    print()
    if ECHECS:
        print(f"{len(ECHECS)} vérification(s) en échec :")
        for nom in ECHECS:
            print(f"  - {nom}")
        return 1
    print("Toutes les vérifications passent.")
    return 0


if __name__ == "__main__":
    main()
    sys.exit(1 if ECHECS else 0)
