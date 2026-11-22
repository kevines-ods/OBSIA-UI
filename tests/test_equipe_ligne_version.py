"""Une ligne d'équipe nomme sa version (essai boucle qwen, tranche 1).

`- version:<nom> | rôle` : la version apporte l'agent, l'outil et le modèle ;
l'équipe ne dit plus que qui fait quoi. Les anciennes lignes
`agent | fournisseur | modèle | rôle` restent valides.

  1. Le parseur lit les deux formes ; `version:` sans nom ne désigne personne.
  2. Le rappel résout chaque version par son nom (sans casse) et range, par
     membre, `version` et `version_id`, l'agent, le fournisseur et le modèle
     de sa version.
  3. Une version introuvable refuse le rappel (400), en nommant la version et
     l'équipe — jamais une session qui mourrait au tour du membre.
  4. Une version de sous-agent refuse le rappel de même.
  5. La liste des équipes montre l'agent d'une version résolue ; une version
     introuvable s'y affiche sans faire tomber la liste.
  6. Le préfixe se lit sans casse, espaces permis avant `:` — une ligne
     `Version:x | rôle` ne retombe pas dans l'ancienne forme, où elle
     disparaîtrait sans bruit (relecture de la PR #267).
  7. Une version dont l'outil a disparu refuse le rappel, en la nommant.
  8. Un registre des versions illisible refuse le rappel par une erreur qui
     nomme l'équipe, et laisse la liste se rendre (relecture de la PR #267).
  9. La session d'une équipe prend la version de son gestionnaire (tranche 2) :
     nom, id, outil du pont et niveau ; une première ligne de l'ancienne forme
     laisse la session sans version, au niveau prudent.

Usage : python3 tests/test_equipe_ligne_version.py
"""

import contextlib
import io
import json
import os
import sys
import tempfile
import threading
import urllib.error
import urllib.request

RACINE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
ICI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, RACINE)
sys.path.insert(0, ICI)

ECHECS = []


def verifier(nom, condition, detail=""):
    marque = "OK " if condition else "ÉCHEC"
    print(f"[{marque}] {nom}" + (f" — {detail}" if detail and not condition else ""))
    if not condition:
        ECHECS.append(nom)
    return condition


def requete(methode, url, jeton, corps=None):
    data = json.dumps(corps).encode("utf-8") if corps is not None else None
    req = urllib.request.Request(
        url, data=data, method=methode,
        headers={"Authorization": f"Bearer {jeton}", "Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=10) as rep:
            return rep.status, json.loads(rep.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        return exc.code, json.loads(exc.read().decode("utf-8"))


def equipe(nom, lignes):
    agents = "".join(f"  - {ligne}\n" for ligne in lignes)
    return f"---\nnom: {nom}\nchantier: \"\"\nagents:\n{agents}---\n\nÉquipe de test.\n"


def agent_fiche(nom):
    return (f"---\nschema: 1\nkind: agent\nname: {nom}\ndescription: agent de test\n"
            f"read_only: false\n---\n\n# {nom} de test\n")


def main():
    from obsia_ui import config, equipes, server

    racine = tempfile.mkdtemp(prefix="obsia-equipe-version-")
    coffre = os.path.join(racine, "coffre")
    donnees = os.path.join(racine, "donnees")
    binaires = os.path.join(racine, "bin")
    dossier = os.path.join(coffre, "0-PROJETS", "OBSIA-UI", "documents", "équipes")
    os.makedirs(os.path.join(coffre, "OBSIA", "IA", "agents"))
    os.makedirs(dossier)
    os.makedirs(donnees)
    os.makedirs(binaires)
    for nom in ("batisseur", "visionnaire", "contradicteur"):
        with open(os.path.join(coffre, "OBSIA", "IA", "agents", f"{nom}.md"), "w") as f:
            f.write(agent_fiche(nom))
    fichiers = {
        "mixte.md": equipe("mixte", [
            "version:v-gest | gestionnaire",
            "version:  V-VISIO  | cap | et rien d'autre",
            "contradicteur | openai_compat | test-model | relecture",
            "version: | personne",
        ]),
        "perdue.md": equipe("perdue", ["version:v-gest | gestionnaire", "version:v-absente | cap"]),
        "sous.md": equipe("sous", ["version:v-gest | gestionnaire", "version:v-sous | cap"]),
        "casse.md": equipe("casse", [
            "Version:v-gest | gestionnaire",
            "version : v-visio | cap",
            "VERSION:v-gest|relecture",
        ]),
        "fantome.md": equipe("fantome", ["version:v-gest | gestionnaire", "version:v-fantome | cap"]),
        "pont.md": equipe("pont", ["version:v-visio | gestionnaire", "version:v-gest | construction"]),
        "ancienne.md": equipe("ancienne", [
            "contradicteur | openai_compat | test-model | gestionnaire",
            "version:v-gest | construction",
        ]),
    }
    for nom_fichier, texte in fichiers.items():
        with open(os.path.join(dossier, nom_fichier), "w") as f:
            f.write(texte)
    with open(os.path.join(binaires, "opencode"), "w") as f:
        f.write(f"#!{sys.executable}\nimport sys\nsys.exit(0)\n")
    os.chmod(os.path.join(binaires, "opencode"), 0o755)

    # 1. le parseur, sans serveur
    lue = equipes.lire_equipe(coffre, os.path.join(dossier, "mixte.md"))
    verifier("l'équipe mixte se lit", lue is not None)
    if lue is not None:
        verifier("`version:` sans nom ne désigne personne", len(lue.agents) == 3,
                 f"agents={lue.agents}")
        g, v, c = lue.agents[:3]
        verifier("une ligne version porte son nom de version", g.version == "v-gest" and g.role == "gestionnaire",
                 f"{g}")
        verifier("le nom de version est débarrassé de ses espaces, le rôle garde son séparateur",
                 v.version == "V-VISIO" and v.role == "cap|et rien d'autre", f"{v}")
        verifier("une ligne version n'a pas encore d'agent", g.agent == "" and g.fournisseur == "",
                 f"{g}")
        verifier("une ancienne ligne n'a pas de version", c.version == "" and c.agent == "contradicteur",
                 f"{c}")

    # 6. le préfixe, sans casse
    casse = equipes.lire_equipe(coffre, os.path.join(dossier, "casse.md"))
    lignes = casse.agents if casse is not None else ()
    verifier("le préfixe se lit sans casse et avec des espaces avant `:`",
             [(a.version, a.role) for a in lignes]
             == [("v-gest", "gestionnaire"), ("v-visio", "cap"), ("v-gest", "relecture")], f"{lignes}")

    avant = dict(os.environ)
    os.environ.update({
        "OBSIA_UI_TOKEN": "j", "OBSIA_VAULT_PATH": coffre, "OBSIA_UI_HOST": "127.0.0.1",
        "OBSIA_UI_PORT": "0", "OBSIA_UI_DATA": donnees, "HOME": racine,
        "PATH": binaires + os.pathsep + os.environ.get("PATH", ""),
        "OBSIA_UI_OPENAI_BASE_URL": "http://127.0.0.1:1/v1",
        "OBSIA_UI_OPENAI_API_KEY": "cle",
    })
    with contextlib.redirect_stderr(io.StringIO()):
        srv = server.construire_serveur(config.charger())
    fil = threading.Thread(target=srv.serve_forever, daemon=True)
    fil.start()
    base = f"http://127.0.0.1:{srv.server_address[1]}"
    registre = srv.dependances.registre_versions
    v_gest = registre.creer("v-gest", "batisseur", "openai_compat", "qwen-local", niveau="confiance")
    v_visio = registre.creer("v-visio", "visionnaire", "acp:opencode", "sonnet")
    registre.creer("v-sous", "visionnaire", "openai_compat", "qwen-local", catalogue="sous-agent")
    registre.creer("v-fantome", "visionnaire", "acp:fantome", "sonnet")
    magasin = srv.dependances.magasin
    try:
        # 2. le rappel résout les versions
        st, s = requete("POST", f"{base}/sessions", "j", {"equipe": "mixte"})
        verifier("l'équipe mixte se rappelle", st == 201, f"HTTP {st} {s}")
        if st == 201:
            membres = magasin.obtenir(s["id"]).equipe["agents"]
            verifier("trois membres rangés", len(membres) == 3, f"{membres}")
            g, v, c = (membres + [{}, {}, {}])[:3]
            verifier("le gestionnaire a l'agent, l'outil et le modèle de sa version",
                     (g.get("agent"), g.get("fournisseur"), g.get("modele"))
                     == ("batisseur", "openai_compat", "qwen-local"), f"{g}")
            verifier("le gestionnaire porte le nom et l'id de sa version",
                     g.get("version") == "v-gest" and g.get("version_id") == v_gest["id"], f"{g}")
            verifier("une version se trouve sans casse ; un pont ACP donne fournisseur acp",
                     v.get("version_id") == v_visio["id"] and v.get("agent") == "visionnaire"
                     and v.get("fournisseur") == "acp" and v.get("modele") == "opencode", f"{v}")
            verifier("le nom rangé est celui du registre", v.get("version") == "v-visio", f"{v}")
            verifier("l'ancienne ligne reste sans version",
                     c.get("agent") == "contradicteur" and not c.get("version") and not c.get("version_id"),
                     f"{c}")
            verifier("la session s'ouvre sur l'agent du premier membre",
                     magasin.obtenir(s["id"]).agent == "batisseur", magasin.obtenir(s["id"]).agent)

        # 3. version introuvable
        st, s = requete("POST", f"{base}/sessions", "j", {"equipe": "perdue"})
        verifier("une version introuvable refuse le rappel", st == 400, f"HTTP {st} {s}")
        verifier("le refus nomme la version et l'équipe",
                 "v-absente" in s.get("erreur", "") and "perdue" in s.get("erreur", ""), f"{s}")

        # 4. version de sous-agent
        st, s = requete("POST", f"{base}/sessions", "j", {"equipe": "sous"})
        verifier("une version de sous-agent refuse le rappel", st == 400, f"HTTP {st} {s}")
        verifier("le refus nomme la version", "v-sous" in s.get("erreur", ""), f"{s}")

        # 5. la liste
        st, liste = requete("GET", f"{base}/equipes", "j")
        verifier("la liste se rend malgré une version introuvable", st == 200, f"HTTP {st} {liste}")
        par_nom = {e["nom"]: e for e in liste.get("equipes", [])}
        mixte = par_nom.get("mixte", {}).get("agents", [])
        verifier("la liste montre l'agent et le modèle d'une version résolue",
                 bool(mixte) and mixte[0].get("agent") == "batisseur"
                 and mixte[0].get("modele") == "qwen-local" and mixte[0].get("version") == "v-gest",
                 f"{mixte[:1]}")
        perdue = par_nom.get("perdue", {}).get("agents", [])
        verifier("une version introuvable s'affiche par son nom, sans agent",
                 len(perdue) == 2 and perdue[1].get("version") == "v-absente" and perdue[1].get("agent") == "",
                 f"{perdue}")

        # 7. outil disparu
        st, s = requete("POST", f"{base}/sessions", "j", {"equipe": "fantome"})
        verifier("une version dont l'outil a disparu refuse le rappel", st == 400, f"HTTP {st} {s}")
        verifier("le refus nomme la version et son outil",
                 "v-fantome" in s.get("erreur", "") and "acp:fantome" in s.get("erreur", ""), f"{s}")

        # 9. la session prend la version du gestionnaire
        st, s = requete("POST", f"{base}/sessions", "j", {"equipe": "mixte"})
        session = magasin.obtenir(s["id"]) if st == 201 else None
        verifier("la session d'équipe porte la version du gestionnaire",
                 session is not None and session.version == "v-gest" and session.version_id == v_gest["id"],
                 f"{session and (session.version, session.version_id)}")
        verifier("la session d'équipe prend le niveau de la version du gestionnaire",
                 session is not None and session.niveau == "confiance", f"{session and session.niveau}")
        st, s = requete("POST", f"{base}/sessions", "j", {"equipe": "pont"})
        session = magasin.obtenir(s["id"]) if st == 201 else None
        verifier("un gestionnaire sur pont ACP donne à la session l'outil et le modèle du pont",
                 session is not None and (session.fournisseur, session.modele, session.modele_outil)
                 == ("acp", "opencode", "sonnet") and session.version_id == v_visio["id"],
                 f"{session and (session.fournisseur, session.modele, session.modele_outil, session.version_id)}")
        st, s = requete("POST", f"{base}/sessions", "j", {"equipe": "ancienne"})
        session = magasin.obtenir(s["id"]) if st == 201 else None
        verifier("une première ligne de l'ancienne forme laisse la session sans version, au niveau prudent",
                 session is not None and session.version == "" and session.version_id == ""
                 and session.niveau == "prudent",
                 f"HTTP {st} {session and (session.version, session.version_id, session.niveau)}")

        # 8. registre illisible — en dernier : le registre ne se relit plus
        with open(registre.chemin, "w", encoding="utf-8") as f:
            f.write('{"versions": [')
        st, s = requete("POST", f"{base}/sessions", "j", {"equipe": "mixte"})
        verifier("un registre illisible refuse le rappel par une erreur dite", st == 500, f"HTTP {st} {s}")
        verifier("l'erreur nomme l'équipe et le fichier des versions",
                 "mixte" in s.get("erreur", "") and registre.chemin in s.get("erreur", ""), f"{s}")
        st, liste = requete("GET", f"{base}/equipes", "j")
        verifier("la liste se rend malgré un registre illisible", st == 200, f"HTTP {st} {liste}")
        mixte = {e["nom"]: e for e in liste.get("equipes", [])}.get("mixte", {}).get("agents", [])
        verifier("une version non résolue s'y affiche par son nom",
                 bool(mixte) and mixte[0].get("version") == "v-gest" and mixte[0].get("agent") == "",
                 f"{mixte[:1]}")
    finally:
        srv.shutdown()
        srv.server_close()
        fil.join(timeout=5)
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
