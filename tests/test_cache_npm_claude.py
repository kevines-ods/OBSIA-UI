#!/usr/bin/env python3
"""2026-11-16 — cache npm permanent pour le pont claude + MCP stdio dit.

Constats de la campagne de relevé (2026-11-15) devenus décisions :
  - le pont claude pris à la demande rapatrie ~127 Mo de registry.npmjs.org à
    chaque sous-agent : le cache npx vivait dans le `$HOME` jetable du bac.
    Un cache dédié, hors coffre — sous le dossier de données —, rempli hors
    bac par l'interface (préchauffage du paquet épinglé), monté en lecture
    seule dans le bac ; et le départ lance le **binaire extrait** du cache,
    jamais npx — mesuré, npx revalide son packument au registre à chaque
    lancement (`--offline` ne tient que sur un cache frais) ;
  - vibe-acp et claude-agent-acp refusent tout serveur MCP **stdio** (leur
    schéma d'ouverture n'accepte que « http » / « sse » — mesuré). La carte du
    sous-agent et la page « Sous-agents » disent quels MCP déclarés ne seront
    pas transmis, et pourquoi. opencode accepte stdio : inchangé.

Cette suite prouve :

  1. le cache vit sous le dossier de données, jamais dans le coffre ni la
     maison remontée ;
  2. le préchauffage (faux npx) remplit le cache hors bac, avec l'argv du
     départ (l'entrée `_npx` de npx est indexée par l'argv — mesuré), sans
     aucun jeton dans son environnement, et ne relance pas npx quand le
     cache est chaud ;
  3. npx absent, ou un préchauffage qui échoue : une raison claire, rien de
     muet — le sous-agent ne part pas sur une promesse ;
  4. le binaire extrait se résout dans `node_modules/.bin`, et démarre
     **dans le bac**, sans npx — le registre n'y paraît pas ;
  5. l'environnement du pont claude pointe sur ce cache ; ses murs le
     montent en lecture seule ; pas les autres ponts ;
  6. le texte des MCP stdio non transmis : dit sur la carte et sur la page,
     pour les ponts claude et vibe ; opencode inchangé.

Usage : python3 tests/test_cache_npm_claude.py
"""

import json
import os
import subprocess
import sys
import tempfile

RACINE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, RACINE)

# Le bac, le relais et le préchauffage vivent sous `$XDG_RUNTIME_DIR` : un
# dossier temporaire à cette suite, jamais la socket d'un service réel.
FAUX_XDG = tempfile.mkdtemp(prefix="obsia-xdg-cache-npm-")
os.environ["XDG_RUNTIME_DIR"] = FAUX_XDG
DONNEES = os.path.join(FAUX_XDG, "donnees")

from obsia_ui import bac, cache_npm, relais  # noqa: E402

ECHECS = []

#: Le faux npx : il prétend télécharger le paquet épinglé dans le cache
#: (c'est le préchauffage), dump son environnement pour l'épreuve « aucun
#: jeton », et compte ses appels. Le drapeau d'échec est un **fichier à
#: côté de lui** : le préchauffage ne passe à npx que PATH, HOME et le
#: cache — une variable d'environnement ne passerait pas l'épreuve.
LIGNES_FAUX_NPX = [
    "#!/usr/bin/env python3",
    "import json, os, sys",
    "ici = os.path.dirname(os.path.abspath(__file__))",
    "if os.path.exists(os.path.join(ici, 'FAUX_NPX_TOMBE')):",
    "    print('faux npx : échec demandé', file=sys.stderr)",
    "    sys.exit(2)",
    "cache = os.environ.get('npm_config_cache', '')",
    "compte = os.path.join(cache, 'appels-npx')",
    "racine = os.path.join(cache, '_npx', 'abcd1234', 'node_modules')",
    "marque = os.path.join(racine, '@agentclientprotocol', 'claude-agent-acp')",
    "os.makedirs(marque, exist_ok=True)",
    "paquet = sys.argv[-1]",
    "version = paquet.rsplit('@', 1)[1] if paquet.count('@') > 1 else ''",
    "with open(os.path.join(marque, 'package.json'), 'w') as f:",
    "    json.dump({'name': '@agentclientprotocol/claude-agent-acp', 'version': version}, f)",
    "bins = os.path.join(racine, '.bin')",
    "os.makedirs(bins, exist_ok=True)",
    "bin_claude = os.path.join(bins, 'claude-agent-acp')",
    "with open(bin_claude, 'w') as f:",
    "    f.write('#!/usr/bin/env python3' + chr(10) + 'print(' + chr(39) + 'OK' + chr(39) + ')')",
    "os.chmod(bin_claude, 0o755)",
    "with open(os.path.join(cache, 'environnement-npx.json'), 'w') as f:",
    "    json.dump({'env': dict(os.environ), 'argv': sys.argv}, f)",
    "n = 1",
    "if os.path.exists(compte):",
    "    n = int(open(compte).read() or '0') + 1",
    "with open(compte, 'w') as f:",
    "    f.write(str(n))",
    "print('0.91.0')",
]
FAUX_NPX = "\n".join(LIGNES_FAUX_NPX) + "\n"


def faux_npx(dossier: str) -> str:
    os.makedirs(dossier, exist_ok=True)
    chemin = os.path.join(dossier, "npx")
    with open(chemin, "w", encoding="utf-8") as f:
        f.write(FAUX_NPX)
    os.chmod(chemin, 0o755)
    return chemin


def verifier(nom, condition, detail=""):
    marque = "OK " if condition else "ÉCHEC"
    print(f"[{marque}] {nom}" + (f" — {detail}" if detail and not condition else ""))
    if not condition:
        ECHECS.append(nom)
    return condition


def main():
    coffre = os.path.join(FAUX_XDG, "coffre")
    ouvert = os.path.join(coffre, "EN-VRAC", "claude")
    os.makedirs(ouvert)
    chantier = os.path.join(FAUX_XDG, "chantier")
    os.makedirs(chantier)

    # --------------------------------------------- 1. où vit le cache
    cache = cache_npm.chemin(DONNEES)
    verifier("le cache vit sous le dossier de données",
             os.path.realpath(cache).startswith(os.path.realpath(DONNEES) + os.sep),
             cache)
    verifier("le cache n'est pas dans le coffre",
             not os.path.realpath(cache).startswith(
                 os.path.realpath(coffre) + os.sep))
    verifier("le cache n'est pas dans la maison remontée",
             not os.path.realpath(cache).startswith(
                 os.path.expanduser("~") + os.sep))

    # ------------------------- 2, 3. le préchauffage, hors bac, avec faux npx
    chemin_npx = faux_npx(os.path.join(FAUX_XDG, "bin"))
    os.environ["PATH"] = os.path.join(FAUX_XDG, "bin") + os.pathsep + os.environ["PATH"]
    os.environ["UN_JETON_FACTICE_API_KEY"] = "valeur-qui-ne-doit-pas-passer"
    os.environ["OBSIA_UI_JETON"] = "celui-non-plus"

    ok, raison = cache_npm.prechauffer(DONNEES)
    verifier("préchauffage : ok avec un npx présent", ok, raison)
    verifier("préchauffage : la raison d'un succès est vide", not raison, raison)
    verifier("préchauffage : le paquet est déployé dans _npx",
             os.path.isdir(os.path.join(cache, "_npx", "abcd1234", "node_modules",
                                        "@agentclientprotocol", "claude-agent-acp")))
    dump = os.path.join(cache, "environnement-npx.json")
    verifier("préchauffage : l'environnement du npx est observable",
             os.path.isfile(dump))
    if os.path.isfile(dump):
        observe = json.loads(open(dump, encoding="utf-8").read())
        env_npx = observe.get("env", {})
        argv_npx = observe.get("argv", [])
        jetons_passes = {k: v for k, v in env_npx.items()
                         if k.endswith("_API_KEY") or k.startswith("OBSIA_UI_")}
        verifier("préchauffage : aucun jeton dans l'environnement du npx",
                 not jetons_passes, str(sorted(jetons_passes)))
        verifier("préchauffage : le npx a reçu le cache comme npm_config_cache",
                 env_npx.get("npm_config_cache") == cache)
        verifier("préchauffage : le npx tourne dans un HOME jetable "
                 "(jamais le vrai, où vivrait un ~/.npmrc)",
                 env_npx.get("HOME") not in (os.environ.get("HOME") or "",
                                             os.path.expanduser("~")))
        verifier("préchauffage : l'argv du npx est celui du départ "
                 "(l'entrée _npx de npx est indexée par l'argv, mesuré)",
                 argv_npx[1:] == ["-y", cache_npm.PAQUET], str(argv_npx))
    avant = open(os.path.join(cache, "appels-npx"), encoding="utf-8").read()
    ok2, _ = cache_npm.prechauffer(DONNEES)
    apres = open(os.path.join(cache, "appels-npx"), encoding="utf-8").read()
    verifier("préchauffage : cache chaud, npx ne repart pas",
             ok2 and apres == avant, f"{avant} → {apres}")

    # 2026-12-23 — un cache d'une **autre version** n'est pas chaud : monter
    # `VERSION_PONT_CLAUDE` laissait le paquet d'avant servir les sous-agents
    # (la marque se cherchait au nom, sans version, et le binaire était le
    # premier trié de `_npx/*`).
    perime = os.path.join(FAUX_XDG, "donnees-perimees")
    vieux = os.path.join(cache_npm.chemin(perime), "_npx", "0000vieux", "node_modules")
    os.makedirs(os.path.join(vieux, "@agentclientprotocol", "claude-agent-acp"))
    with open(os.path.join(vieux, "@agentclientprotocol", "claude-agent-acp",
                           "package.json"), "w", encoding="utf-8") as f:
        json.dump({"name": "@agentclientprotocol/claude-agent-acp",
                   "version": "0.0.1"}, f)
    os.makedirs(os.path.join(vieux, ".bin"))
    vieux_bin = os.path.join(vieux, ".bin", "claude-agent-acp")
    with open(vieux_bin, "w", encoding="utf-8") as f:
        f.write("#!/bin/sh\necho vieux\n")
    os.chmod(vieux_bin, 0o755)
    verifier("version périmée : le cache n'est pas chaud",
             not cache_npm.chaud(perime))
    verifier("version périmée : aucun binaire rendu avant le préchauffage",
             cache_npm.binaire(perime) == "", cache_npm.binaire(perime))
    ok_p, raison_p = cache_npm.prechauffer(perime)
    verifier("version périmée : le préchauffage repart et réussit", ok_p, raison_p)
    rendu = cache_npm.binaire(perime)
    verifier("version périmée : le binaire rendu est celui de la version épinglée",
             bool(rendu) and "0000vieux" not in rendu, rendu)

    # npx absent : raison claire (un PATH sans npx du tout)
    chemin_sauve = os.environ["PATH"]
    sans_npx = os.path.join(FAUX_XDG, "sans-npx")
    os.makedirs(sans_npx, exist_ok=True)
    os.environ["PATH"] = sans_npx
    ok3, raison3 = cache_npm.prechauffer(os.path.join(FAUX_XDG, "donnees-froides"))
    verifier("npx absent : refus et raison qui nomme npx",
             not ok3 and "npx" in raison3, raison3)
    os.environ["PATH"] = chemin_sauve

    # préchauffage qui échoue — un cache froid à lui (chaud = rien à faire)
    drapeau = os.path.join(FAUX_XDG, "bin", "FAUX_NPX_TOMBE")
    open(drapeau, "w").close()
    ok4, raison4 = cache_npm.prechauffer(os.path.join(FAUX_XDG, "donnees-froides"))
    verifier("préchauffage défaillant : refus, raison qui dit l'échec",
             not ok4 and ("échoué" in raison4 or "pas dans le cache" in raison4),
             raison4)
    os.remove(drapeau)
    del os.environ["UN_JETON_FACTICE_API_KEY"]
    del os.environ["OBSIA_UI_JETON"]

    # ------------------- 4. le binaire extrait, lancé sans npx dans le bac
    pont_bin = cache_npm.binaire(DONNEES)
    verifier("le binaire extrait du cache se résout (dans node_modules/.bin)",
             pont_bin.endswith("claude-agent-acp") and os.access(pont_bin, os.X_OK),
             pont_bin)

    # --------------------- 5. l'environnement et les murs du pont claude
    env_claude = relais.environnement("acp:claude", "claude", cache_npm=cache)
    verifier("claude : npm_config_cache pointe sur le cache dédié",
             env_claude.get("npm_config_cache") == cache,
             str(env_claude.get("npm_config_cache")))
    verifier("claude : prefer-offline posé (si npx revenait, le cache d'abord)",
             env_claude.get("npm_config_prefer_offline") == "true")
    env_vibe = relais.environnement("acp:vibe", "vibe", cache_npm=cache)
    verifier("vibe : pas de cache npm dédié (son pont n'est pas un paquet npx)",
             env_vibe.get("npm_config_cache") != cache)
    verifier("vibe : pas de prefer-offline",
             not env_vibe.get("npm_config_prefer_offline"))

    if not bac.disponible():
        verifier("bwrap présent (les épreuves réelles le demandent)", False,
                 "bwrap absent")
        return fin()
    r = relais.Relais(DONNEES)
    r.demarrer()
    sock = r.chemin

    murs = bac.commande(["/bin/true"], racine=coffre, ouvert=ouvert,
                        dossier_travail=chantier, outil="acp:claude",
                        etiquete="claude", socket_rela=sock, cache_npm=cache)
    verifier("murs de claude : le cache est monté en lecture seule",
             ("--ro-bind", cache, cache) in zip(murs, murs[1:], murs[2:]),
             str([murs[i] for i in range(len(murs)) if murs[i] == cache][:2]))
    murs_open = bac.commande(["/bin/true"], racine=coffre, ouvert=ouvert,
                             dossier_travail=chantier, outil="acp:opencode",
                             etiquete="opencode", socket_rela=sock,
                             cache_npm=cache)
    verifier("murs d'opencode : pas de cache npm monté",
             cache not in murs_open)

    # la preuve réelle : le binaire extrait démarre dans le bac, sans npx,
    # sans registre — et le cache y est lisil et non inscriptible.
    LIGNES_SONDE = [
        "import json, os, subprocess, sys",
        "from glob import glob",
        "r = {}",
        "cache = os.environ.get('npm_config_cache', '')",
        "marque = os.path.join(cache, '_npx', '*', 'node_modules',",
        "                      '@agentclientprotocol', 'claude-agent-acp',",
        "                      'package.json')",
        "try:",
        "    r['paquet_lu'] = open(glob(marque)[0], encoding='utf-8').read()",
        "except OSError as exc:",
        "    r['paquet_lu'] = 'ERREUR ' + exc.__class__.__name__",
        "except IndexError:",
        "    r['paquet_lu'] = 'ERREUR Absent'",
        "try:",
        "    with open(os.path.join(cache, 'essai-ecriture'), 'w') as f:",
        "        f.write('x')",
        "    r['ecriture'] = 'passé'",
        "except OSError as exc:",
        "    r['ecriture'] = 'refusé:' + exc.__class__.__name__",
        "print('PARTI ' + json.dumps(r))",
    ]
    sonde = os.path.join(chantier, "sonde-cache.py")
    with open(sonde, "w", encoding="utf-8") as f:
        f.write("\n".join(LIGNES_SONDE) + "\n")
    env_bac = bac.epurer({**relais.environnement("acp:claude", "claude",
                                                  cache_npm=cache),
                          "PATH": "/usr/bin:/bin",
                          "HOME": FAUX_XDG})
    corps = bac.commande(["python3", sonde], racine=coffre, ouvert=ouvert,
                         dossier_travail=chantier, outil="acp:claude",
                         etiquete="claude", socket_rela=sock, cache_npm=cache)
    sortie = subprocess.run(corps, capture_output=True, text=True,
                            env=env_bac, timeout=120)
    mesures = []
    for ligne in sortie.stdout.strip().splitlines():
        if ligne.startswith("PARTI "):
            mesures.append(json.loads(ligne[len("PARTI "):]))
    verifier("dans le bac : la sonde du cache a tourné", bool(mesures),
             sortie.stdout[-200:] + sortie.stderr[-300:])
    if mesures:
        verifier("dans le bac : le paquet du cache se lit",
                 '"version": "%s"' % cache_npm.VERSION in (mesures[0].get("paquet_lu") or ""),
                 str(mesures[0]))
        verifier("dans le bac : écrire dans le cache échoue (lecture seule)",
                 (mesures[0].get("ecriture") or "").startswith("refusé:"),
                 str(mesures[0].get("ecriture")))

    # le binaire extrait, lui-même, dans le bac — sans npx autour
    corps_pont = bac.commande([pont_bin], racine=coffre, ouvert=ouvert,
                              dossier_travail=chantier, outil="acp:claude",
                              etiquete="pont extrait", socket_rela=sock,
                              cache_npm=cache)
    sortie_pont = subprocess.run(corps_pont, capture_output=True, text=True,
                                 env=env_bac, timeout=120)
    verifier("dans le bac : le binaire extrait démarre sans npx (le registre "
             "n'y paraît pas)",
             sortie_pont.stdout.strip().endswith("OK"),
             sortie_pont.stdout[-150:] + sortie_pont.stderr[-200:])

    # le câblage : le préchauffage et l'argv extrait gardent le départ
    texte_agents = open(os.path.join(RACINE, "obsia_ui", "gestionnaire", "agents.py"),
                        encoding="utf-8").read()
    verifier("le départ d'un sous-agent claude préchauffe le cache et passe "
             "l'argv extrait (point unique du lancer)",
             "prechauffer" in texte_agents and "argv_pont=argv_pont" in texte_agents)
    texte_acp = open(os.path.join(RACINE, "obsia_ui", "providers", "acp.py"),
                     encoding="utf-8").read()
    verifier("le fournisseur ACP lance l'argv du binaire extrait (argv_pont)",
             "argv_pont" in texte_acp)

    try:
        r.arreter()
    except Exception:
        pass

    # ---------------------- 6. MCP stdio non transmis : dit, pas seulement
    #     omis — sur la carte et sur la page, pour claude et vibe.
    for nom, fichier in (("carte", "equipes.js"), ("page Sous-agents", "terminal-voix.js")):
        texte = open(os.path.join(RACINE, "obsia_ui", "static", fichier),
                     encoding="utf-8").read()
        verifier(f"la {nom} dit les MCP stdio non transmis (http/sse, mesuré)",
                 "http/sse" in texte and "non transmis" in texte, fichier)
        verifier(f"la {nom} distingue les ponts (claude, vibe) d'opencode",
                 "claude" in texte and "vibe" in texte and "opencode" in texte,
                 fichier)
    texte_carte = open(os.path.join(RACINE, "obsia_ui", "static", "equipes.js"),
                       encoding="utf-8").read()
    verifier("la carte dit la recherche web désactivée pour les sous-agents "
             "d'opencode (option A)",
             "Recherche web désactivée" in texte_carte
             and "acp:opencode" in texte_carte)
    return fin()


def fin() -> int:
    if ECHECS:
        print(f"\nÉCHECS ({len(ECHECS)}) : " + " ; ".join(ECHECS))
        return 1
    print("\nCache npm du pont claude et MCP stdio : tout est dit, tout est prouvé.")
    return 0


if __name__ == "__main__":
    issue = main()
    sys.exit(1 if ECHECS else (issue or 0))
