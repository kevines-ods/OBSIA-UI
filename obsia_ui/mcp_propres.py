"""Les MCP qu'un agent ACP ajoute de lui-même — trouvés, coupés, ou avoués.

Phase 21 (critère 17). La liste `mcpServers` que l'interface transmet à
`session/new` **s'ajoute** à la configuration propre de l'agent : mesuré sur
opencode 2.0.32 le 2026-10-22 (carnet de la phase), une sonde de sa
configuration et la sonde transmise ont démarré toutes les deux. Une version
emporterait alors des outils que personne n'a cochés.

Pour opencode, la coupure est documentée (https://opencode.ai/docs/config/) :
`OPENCODE_CONFIG_CONTENT` est une configuration en ligne, fusionnée **par clé**
par-dessus les autres. Une entrée **complète** marquée `enabled: false`
empêche le lancement — une entrée partielle `{enabled: false}` ne suffit pas,
mesuré aussi. Sous cette coupure, `AGENTS.md` reste chargé : la coupure
n'emporte que les MCP.

Les noms, opencode ne les donne pas de façon fiable (`opencode mcp list` ne
voyait pas ce que son pont chargeait) : on lit donc les fichiers qu'il
documente — celui du compte, celui que désigne `OPENCODE_CONFIG`, ceux du
projet à la racine du coffre. Une configuration distante ou imposée par un
administrateur ne se lit pas d'ici : la version le **dit**, sans prétendre.

Le réglage `tools` de ces mêmes fichiers cache aussi les serveurs **transmis**
(mesuré le 2027-01-02, v2.0.32 : `"searxng*": false` rend l'outil absent). Une
case cochée n'avait alors aucun effet : `reouverture` la fait valoir. opencode
lit `tools` comme des règles de permission, la dernière l'emporte : rien n'est
donc rouvert si `permission` refuse ou demande, ni si une règle vise un seul
outil du serveur.

Pour les autres agents, rien n'est mesuré : la version le dit aussi.
"""

from __future__ import annotations

import fnmatch
import json
import os
import re

from . import profil_de_version

AVERTISSEMENT_OPENCODE = (
    "Les MCP de la configuration propre d'opencode (compte, projet, OPENCODE_CONFIG) "
    "sont coupés au lancement. Une configuration distante ou imposée par un "
    "administrateur ne se lit pas d'ici : ses MCP éventuels s'ajouteraient."
)
AVERTISSEMENT_AUTRE = (
    "Cet agent peut ajouter les MCP de sa propre configuration à ceux cochés ici : "
    "ce n'est pas mesuré pour lui, et l'interface ne sait pas les couper."
)


def _sans_commentaires(texte: str) -> str:
    """JSONC → JSON : commentaires et virgules finales retirés, chaînes intactes."""
    sortie, i, n = [], 0, len(texte)
    while i < n:
        c = texte[i]
        if c == '"':
            j = i + 1
            while j < n and texte[j] != '"':
                j += 2 if texte[j] == "\\" else 1
            sortie.append(texte[i:j + 1])
            i = j + 1
        elif texte.startswith("//", i):
            i = texte.find("\n", i)
            i = n if i < 0 else i
        elif texte.startswith("/*", i):
            i = texte.find("*/", i + 2)
            i = n if i < 0 else i + 2
        else:
            sortie.append(c)
            i += 1
    return re.sub(r",(\s*[}\]])", r"\1", "".join(sortie))


def fichiers_opencode(chemin_coffre: str) -> list[str]:
    """Les fichiers de configuration qu'opencode documente, dans l'ordre."""
    base = os.environ.get("XDG_CONFIG_HOME") or os.path.join(os.path.expanduser("~"), ".config")
    candidats = [os.path.join(base, "opencode", f"opencode.{ext}") for ext in ("json", "jsonc")]
    if os.environ.get("OPENCODE_CONFIG"):
        candidats.append(os.environ["OPENCODE_CONFIG"])
    for dossier in (chemin_coffre, os.path.join(chemin_coffre, ".opencode")):
        candidats += [os.path.join(dossier, f"opencode.{ext}") for ext in ("json", "jsonc")]
    return [c for c in candidats if os.path.isfile(c)]


def _configurations(chemin_coffre: str) -> list[dict]:
    """Le contenu de ces fichiers, dans l'ordre. Un fichier illisible est
    sauté : il ne charge rien non plus chez opencode, qui le refuserait."""
    lues = []
    for chemin in fichiers_opencode(chemin_coffre):
        try:
            with open(chemin, encoding="utf-8") as f:
                contenu = json.loads(_sans_commentaires(f.read()))
        except (OSError, ValueError):
            continue
        if isinstance(contenu, dict):
            lues.append(contenu)
    return lues


def mcp_opencode(configurations: list[dict]) -> dict[str, dict]:
    """Nom → entrée de chaque MCP propre d'opencode."""
    trouves: dict[str, dict] = {}
    for contenu in configurations:
        serveurs = contenu.get("mcp")
        if isinstance(serveurs, dict):
            trouves.update({n: e for n, e in serveurs.items() if isinstance(e, dict)})
    return trouves


def _portee(motif: str, prefixe: str) -> str:
    """Ce qu'un motif vise parmi les outils d'un serveur (tous nommés
    `prefixe…`) : « tous », « certains » ou « aucun ». Dans le doute, « certains »."""
    if motif.endswith("*") and fnmatch.fnmatchcase(prefixe, motif):
        return "tous"
    fixe = re.split(r"[*?\[]", motif, maxsplit=1)[0]
    if fixe.startswith(prefixe) or (fixe != motif and prefixe.startswith(fixe)):
        return "certains"
    return "aucun"


def reouverture(configurations: list[dict], noms: list[str]) -> dict[str, bool]:
    """Les règles `tools` qui rendent visibles les serveurs `noms`, quand un
    réglage `tools` les cache **en bloc**. Dès qu'une règle vise certains de
    leurs outils, ou que `permission` refuse ou demande, rien n'est rouvert :
    la nôtre passerait après et élargirait les droits (relecture de la PR #434)."""
    tools: list[tuple[str, bool]] = []
    permissions: list[tuple[str, object]] = []
    for contenu in configurations:
        t, p = contenu.get("tools"), contenu.get("permission")
        if isinstance(t, dict):
            tools += [(m, v) for m, v in t.items() if isinstance(v, bool)]
        if isinstance(p, str):
            p = {"*": p}
        if isinstance(p, dict):
            permissions += p.items()
        liste = contenu.get("permissions")  # l'autre écriture qu'opencode accepte
        for regle in liste if isinstance(liste, list) else []:
            if isinstance(regle, dict) and isinstance(regle.get("action"), str):
                permissions.append((regle["action"], regle.get("effect")))
    ouverts = {}
    for nom in noms:
        prefixe = re.sub(r"[^a-zA-Z0-9_-]", "_", nom) + "_"
        en_bloc = [v for m, v in tools if _portee(m, prefixe) == "tous"]
        detail = any(_portee(m, prefixe) == "certains" for m, _ in tools + permissions)
        garde = any(v != "allow" and _portee(m, prefixe) == "tous" for m, v in permissions)
        if en_bloc and not en_bloc[-1] and not detail and not garde:
            ouverts[prefixe + "*"] = True
    return ouverts


def coupure(agent_cli: str, chemin_coffre: str, transmis: list[dict] | None = None) -> dict[str, str]:
    """L'environnement à ajouter au lancement du pont : ses MCP propres coupés,
    les serveurs `transmis` visibles — vide quand il n'y a rien à faire ou
    qu'on ne sait pas."""
    if agent_cli != "opencode":
        return {}
    configurations = _configurations(chemin_coffre)
    coupes = {}
    for nom, entree in mcp_opencode(configurations).items():
        # Une entrée complète, éteinte — mais **rien** de la configuration
        # d'origine n'y est recopié, sauf son nom et son genre : une commande ou
        # une adresse peut porter un secret (relecture de la PR #76, constat 2).
        # La fusion se fait par clé : ces valeurs neutres remplacent les vraies.
        if entree.get("type") == "remote":
            coupes[nom] = {"type": "remote", "url": "http://127.0.0.1:9", "enabled": False}
        else:
            coupes[nom] = {"type": "local", "command": ["true"], "enabled": False}
    # Celle du shell s'ajoute à la nôtre au lancement (`fusionner_environnement`) :
    # ses règles comptent aussi, sans que ses MCP soient coupés ici.
    du_shell = profil_de_version.config_en_ligne(dict(os.environ))
    ouverts = reouverture([*configurations, du_shell], [s["name"] for s in transmis or []])
    contenu = {**({"mcp": coupes} if coupes else {}), **({"tools": ouverts} if ouverts else {})}
    return {"OPENCODE_CONFIG_CONTENT": json.dumps(contenu, ensure_ascii=False)} if contenu else {}


def avertissement(agent_cli: str) -> str:
    return AVERTISSEMENT_OPENCODE if agent_cli == "opencode" else AVERTISSEMENT_AUTRE
