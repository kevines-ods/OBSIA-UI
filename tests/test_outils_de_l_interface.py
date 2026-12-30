"""Les outils que l'interface sert elle-même (US-135, US-136 ; chantier « les
outils de l'interface, déclarés par elle », tranche T3).

Ce que ce fichier prouve, et rien de plus :

- **deux déclarants** : une fiche du dossier de l'interface est listée avec
  l'origine `interface`, une fiche du coffre avec l'origine `coffre` ;
- **le doublon est refusé des deux côtés** (US-136) : un même nom — casse
  comprise — déclaré par le coffre et par l'interface n'est listé qu'une fois,
  en erreur, la raison nommant les deux fichiers ; une version qui le coche ne
  l'embarque pas, et dit pourquoi ;
- **le vide et l'illisible** : un dossier de l'interface absent ne change rien
  à la liste du coffre ; une fiche illisible y est **nommée**, jamais avalée ;
- **le format** : chaque fiche réellement livrée dans le dossier de
  l'interface a le frontmatter d'une fiche d'OBSIA.

Ce que ce fichier ne prouve pas : embarquer, lancer ou nommer à l'agent un
outil de l'interface — ce sera le chantier du réveil, avec un vrai outil.

Bibliothèque standard seule, comme le reste du dépôt.
"""
import os
import sys
import tempfile
from types import SimpleNamespace

RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, RACINE)

from obsia_ui import mcp  # noqa: E402
from obsia_ui.gestionnaire import commun  # noqa: E402
from obsia_ui.gestionnaire.mcp import McpMixin  # noqa: E402
from obsia_ui.gestionnaire.versions import VersionsMixin  # noqa: E402

echecs = 0


def verifier(libelle: str, condition: bool, detail="") -> None:
    global echecs
    if condition:
        print(f"OK    {libelle}")
    else:
        echecs += 1
        print(f"ÉCHEC {libelle} — {detail}")


def fiche(nom: str, description: str = "Un outil de test.") -> str:
    return (f"---\nschema: 1\nkind: mcp\nname: {nom}\ndescription: {description}\n"
            f"module: noyau\ntype: tool\ntransport: http\npermission: normal\n---\n\n# {nom}\n")


def ecrire(dossier: str, nom_fichier: str, texte: str) -> str:
    os.makedirs(dossier, exist_ok=True)
    chemin = os.path.join(dossier, nom_fichier)
    with open(chemin, "w", encoding="utf-8") as f:
        f.write(texte)
    return chemin


def coffre_neuf() -> tuple[str, str]:
    coffre = tempfile.mkdtemp(prefix="obsia-outils-interface-")
    dossier = os.path.join(coffre, "OBSIA", "IA", "MCP")
    ecrire(dossier, "mcp.example.json", '{"mcpServers": {"searxng": {"type": "http", "url": "http://127.0.0.1:1/mcp"}}}\n')
    ecrire(dossier, "searxng.md", fiche("searxng", "Recherche."))
    return coffre, dossier


def par_nom(serveurs) -> dict:
    return {s.nom: s for s in serveurs}


DONNEES = tempfile.mkdtemp(prefix="obsia-outils-interface-donnees-")

# --- deux déclarants ----------------------------------------------------------
coffre, fiches_coffre = coffre_neuf()
interface = tempfile.mkdtemp(prefix="obsia-outils-interface-fiches-")
ecrire(interface, "reveil-de-test.md", fiche("reveil-de-test"))
serveurs = par_nom(mcp.lister(coffre, DONNEES, dossier_interface=interface))
verifier("l'outil de test de l'interface est listé",
         "reveil-de-test" in serveurs, f"liste : {sorted(serveurs)}")
verifier("son origine est « interface »",
         getattr(serveurs.get("reveil-de-test"), "origine", None) == mcp.ORIGINE_INTERFACE,
         f"obtenu {getattr(serveurs.get('reveil-de-test'), 'origine', None)!r}")
verifier("le serveur du coffre garde l'origine « coffre »",
         getattr(serveurs.get("searxng"), "origine", None) == mcp.ORIGINE_COFFRE,
         f"obtenu {getattr(serveurs.get('searxng'), 'origine', None)!r}")
verifier("aucun des deux n'est refusé",
         not getattr(serveurs.get("searxng"), "refus", "x")
         and not getattr(serveurs.get("reveil-de-test"), "refus", "x"))

# --- le doublon, refusé des deux côtés ------------------------------------------
interface_doublon = tempfile.mkdtemp(prefix="obsia-outils-interface-doublon-")
chemin_doublon = ecrire(interface_doublon, "searxng.md", fiche("searxng", "Une autre recherche."))
liste = mcp.lister(coffre, DONNEES, dossier_interface=interface_doublon)
memes = [s for s in liste if s.nom.casefold() == "searxng"]
verifier("un nom des deux côtés n'est listé qu'une fois", len(memes) == 1, f"{len(memes)} entrées")
doublon = memes[0] if memes else None
verifier("son origine nomme les deux côtés",
         getattr(doublon, "origine", None) == mcp.ORIGINE_LES_DEUX,
         f"obtenu {getattr(doublon, 'origine', None)!r}")
raison = getattr(doublon, "refus", "")
verifier("la raison nomme le fichier du coffre et celui de l'interface",
         os.path.join(fiches_coffre, "searxng.md") in raison and chemin_doublon in raison,
         f"raison : {raison!r}")

interface_casse = tempfile.mkdtemp(prefix="obsia-outils-interface-casse-")
ecrire(interface_casse, "SearXNG.md", fiche("SearXNG"))
memes = [s for s in mcp.lister(coffre, DONNEES, dossier_interface=interface_casse)
         if s.nom.casefold() == "searxng"]
verifier("une casse différente est le même nom : refusé aussi",
         len(memes) == 1 and bool(memes[0].refus), f"{[(s.nom, s.refus) for s in memes]}")

# Deux fiches d'un même côté : refusées aussi, jamais l'une effacée par l'autre.
for cas, second in (("même nom", "searxng"), ("casse différente", "SearXNG")):
    coffre_bis, fiches_bis = coffre_neuf()
    chemin_bis = ecrire(fiches_bis, "searxng-bis.md", fiche(second))
    memes = [s for s in mcp.lister(coffre_bis, DONNEES, dossier_interface=interface)
             if s.nom.casefold() == "searxng"]
    raison_bis = memes[0].refus if memes else ""
    verifier(f"deux fiches du coffre, {cas} : un refus qui nomme les deux",
             len(memes) == 1 and memes[0].origine == mcp.ORIGINE_COFFRE and not memes[0].configurable
             and os.path.join(fiches_bis, "searxng.md") in raison_bis and chemin_bis in raison_bis,
             f"{[(s.nom, s.origine, s.refus) for s in memes]}")
interface_bis = tempfile.mkdtemp(prefix="obsia-outils-interface-bis-")
paire = [ecrire(interface_bis, f"{n}.md", fiche("reveil-de-test")) for n in ("un", "deux")]
memes = [s for s in mcp.lister(coffre, DONNEES, dossier_interface=interface_bis) if s.nom == "reveil-de-test"]
verifier("deux fiches de l'interface, même nom : un refus qui nomme les deux",
         len(memes) == 1 and memes[0].origine == mcp.ORIGINE_INTERFACE
         and all(c in memes[0].refus for c in paire), f"{[(s.nom, s.refus) for s in memes]}")

# Une version qui coche le doublon ne l'embarque pas, et dit pourquoi.
ecrire(os.path.join(coffre, "OBSIA", "IA", "agents"), "assistant.md",
       "---\nschema: 1\nkind: agent\nname: assistant\ndescription: Agent de test.\n"
       "skills:\n  - obsidian-manager\nmcp:\n  - searxng\nread_only: false\n---\n\n# assistant\n")
ancien = mcp.DOSSIER_INTERFACE
mcp.DOSSIER_INTERFACE = interface_doublon
try:
    config = SimpleNamespace(chemin_coffre=coffre, dossier_donnees=DONNEES)
    valides, disparus = commun._mcp_de_version(config, {"agent": "assistant", "mcp": ["searxng"]})
    proposes = VersionsMixin._mcp_proposes(SimpleNamespace(deps=SimpleNamespace(config=config)), "assistant")
    # Le nom écrit dans l'autre casse : la même raison.
    _, autre_casse = commun._mcp_de_version(config, {"agent": "assistant", "mcp": ["SearXNG"]})
    # Le geste lui-même, au cas où la page l'enverrait quand même.
    reponses = []
    version = {"id": "v1", "agent": "assistant", "mcp": [], "outil": "acp:claude", "catalogue": "conversation"}
    McpMixin._regler_mcp(SimpleNamespace(
        deps=SimpleNamespace(config=config, registre_versions=SimpleNamespace(
            obtenir=lambda _: version, regler_mcp=lambda *_: {"cochée": True})),
        _json=lambda code, corps: reponses.append((code, corps))), "v1", ["searxng"])
finally:
    mcp.DOSSIER_INTERFACE = ancien
verifier("la version ne l'embarque pas", not valides, f"valides : {[s.nom for s in valides]}")
case = next((m for m in proposes if m["nom"] == "searxng"), {})
verifier("sa case n'est pas cochable, et dit la raison du doublon",
         case.get("configurable") is False and case.get("raison") == raison, f"case : {case!r}")
verifier("cocher quand même est refusé, avec la raison du doublon",
         reponses == [(400, {"erreur": raison})], f"réponses : {reponses!r}")
verifier("dans l'autre casse, la version dit la même raison",
         autre_casse.get("SearXNG") == raison, f"disparus : {autre_casse!r}")
verifier("la version dit pourquoi, avec la raison du doublon",
         disparus.get("searxng") == raison, f"disparus : {disparus!r}")

# --- le vide et l'illisible -------------------------------------------------------
absent = os.path.join(tempfile.mkdtemp(prefix="obsia-outils-interface-absent-"), "rien")
serveurs = par_nom(mcp.lister(coffre, DONNEES, dossier_interface=absent))
verifier("sans dossier de l'interface, la liste du coffre est intacte",
         sorted(serveurs) == ["searxng"], f"liste : {sorted(serveurs)}")

interface_illisible = tempfile.mkdtemp(prefix="obsia-outils-interface-illisible-")
chemin_illisible = ecrire(interface_illisible, "casse.md", "pas de frontmatter\n")
try:
    mcp.lister(coffre, DONNEES, dossier_interface=interface_illisible)
    verifier("une fiche illisible de l'interface est nommée", False, "aucune erreur levée")
except mcp.McpIllisible as exc:
    verifier("une fiche illisible de l'interface est nommée", chemin_illisible in str(exc), str(exc))

# --- le format des fiches réellement livrées -------------------------------------
dossier_livre = mcp.DOSSIER_INTERFACE
verifier("le dossier des fiches de l'interface existe dans le dépôt",
         os.path.isdir(dossier_livre), dossier_livre)
try:
    mcp.lister(coffre, DONNEES)
    verifier("le dossier livré se lit tel quel, son README compris", True)
except mcp.McpIllisible as exc:
    verifier("le dossier livré se lit tel quel, son README compris", False, str(exc))
PERMISSIONS = {"normal", "elevated"}
for nom_fichier in sorted(os.listdir(dossier_livre)) if os.path.isdir(dossier_livre) else []:
    if not nom_fichier.endswith(".md") or nom_fichier == "README.md":
        continue
    chemin = os.path.join(dossier_livre, nom_fichier)
    with open(chemin, encoding="utf-8") as f:
        champs = mcp._lire_frontmatter(f.read(), chemin)
    manque = [c for c in ("schema", "kind", "name", "description", "module", "transport", "permission")
              if not champs.get(c)]
    verifier(f"{nom_fichier} : champs d'une fiche d'OBSIA", not manque, f"manque {manque}")
    verifier(f"{nom_fichier} : kind mcp", champs.get("kind") == "mcp", f"kind {champs.get('kind')!r}")
    verifier(f"{nom_fichier} : name = nom du fichier",
             champs.get("name") == nom_fichier[:-3], f"name {champs.get('name')!r}")
    verifier(f"{nom_fichier} : permission normal ou elevated",
             champs.get("permission") in PERMISSIONS, f"permission {champs.get('permission')!r}")

print()
print(f"{echecs} échec(s)." if echecs else "Tout est vert.")
sys.exit(1 if echecs else 0)
