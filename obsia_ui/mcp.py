"""Les serveurs MCP que le coffre déclare — lus, traduits, jamais écrits.

Phase 13 (US-22, US-23, US-24 ; critère 10). Le flux est celui du cadrage :
**le coffre déclare → l'interface traduit → l'agent consomme.** Ce module ne
parle pas MCP et ne lance aucun serveur : il lit des fiches, il les traduit
dans la forme que l'agent attend, et il dit lequel ne répond pas.

Deux sources, l'une pour l'existence, l'autre pour le lancement :

- `OBSIA/IA/MCP/*.md` — les fiches, avec `kind: mcp`, `name`, `description`,
  `transport`, `permission`. C'est **la liste de ce qui existe** : une fiche
  ajoutée apparaît, une fiche retirée disparaît, sans action de l'interface ;
- `OBSIA/IA/MCP/mcp.example.json` — le gabarit de configuration, clé
  `mcpServers`, une entrée par nom. C'est **comment on le lance**. Il porte des
  placeholders (`${GITHUB_TOKEN}`, « /chemin/absolu/vers/Mon coffre ») : les
  résoudre n'est pas le travail de l'interface (§4 : un secret ne se recopie
  pas), et le faire de travers serait pire que de ne rien faire.

Le gabarit est **publié** : ses valeurs sont des exemples
(`https://searxng.example.tld`, « /chemin/absolu/vers/Mon coffre », `${JETON}`).
Les vraies valeurs de la machine vivent dans `<données>/mcp.local.json` (même
forme, hors dépôt) : une entrée locale **complète** celle du gabarit pour son
nom (ses champs l'emportent, `env` et `headers` se fusionnent). Une entrée qui garde une valeur d'exemple n'est jamais envoyée à un agent
— elle est dite, avec le fichier à régler (retour d'usage du 2026-10-29 : deux
MCP cochés, aucun utilisable, et rien ne le disait).

Une fiche sans entrée dans le gabarit est **listée quand même**, avec l'état
« configuration absente » : la cacher reviendrait à mentir sur ce que le coffre
déclare. Son activation est refusée, en nommant le fichier qui manque.

Depuis le 2026-12-15 (contrat d'OBSIA, §5 : deux déclarants ; US-135, US-136),
une troisième source : les fiches des outils que **l'interface sert
elle-même**, au même format, dans `DOSSIER_INTERFACE` (son propre dépôt).
Chaque serveur dit son **origine**. Un même nom — casse comprise — déclaré des
deux côtés n'est listé qu'une fois, **refusé**, la raison nommant les deux
fichiers : une fiche oubliée ne passe jamais en silence pour l'autre.

Ce qu'une session embarque se choisit **par version d'agent** (phase 21,
`versions.json`), jamais dans le coffre, et vaut « aucun » par défaut —
embarquer un outil est une décision, pas un héritage. L'ancien `mcp.json`, qui
activait pour toute l'interface, n'est plus lu.
"""

from __future__ import annotations

import json
import os
import shutil
import socket
import tempfile
from dataclasses import dataclass, field, replace
from urllib.parse import urlparse

DOSSIER_FICHES = os.path.join("OBSIA", "IA", "MCP")
#: Les fiches des outils que l'interface sert elle-même (US-135) — son dépôt.
DOSSIER_INTERFACE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fiches_mcp")
ORIGINE_COFFRE = "coffre"
ORIGINE_INTERFACE = "interface"
#: Un nom déclaré des deux côtés (US-136) : listé une fois, refusé.
ORIGINE_LES_DEUX = "coffre et interface"
_PAR = {ORIGINE_COFFRE: "le coffre", ORIGINE_INTERFACE: "l'interface"}
GABARIT = "mcp.example.json"
#: Les vraies valeurs de cette machine — dans le dossier de données, hors dépôt.
LOCAL = "mcp.local.json"
#: Ce qui trahit une valeur d'exemple du gabarit publié.
_EXEMPLES = ("${", "/chemin/absolu/", ".example.tld")
#: L'outil servi par l'interface : son jeton est posé par elle au lancement.
_POSES_PAR_L_INTERFACE = ("proposer-un-sous-agent",)

# Délai d'une éprouve http, en secondes. Court : on veut distinguer « muet »
# de « présent », pas attendre un serveur qui ne viendra pas.
DELAI_EPREUVE = 1.5


class McpIllisible(Exception):
    """Une fiche ou le gabarit n'est pas lisible — nommé, jamais avalé."""


@dataclass(frozen=True)
class ServeurMcp:
    """Un serveur déclaré par le coffre.

    `lancement` est l'entrée du gabarit, brute ; `None` quand la fiche existe
    sans entrée correspondante — auquel cas on peut le montrer, pas l'activer.
    """

    nom: str
    description: str
    transport: str
    permission: str
    lancement: dict | None
    #: outil → classe déclarée par la fiche (OBSIA #276) ; absent = non déclaré.
    classes: dict = field(default_factory=dict)
    #: Qui le déclare (US-135) : `ORIGINE_COFFRE`, `ORIGINE_INTERFACE` ou, en
    #: doublon, `ORIGINE_LES_DEUX`.
    origine: str = ORIGINE_COFFRE
    #: Non vide : le serveur est refusé, et voici pourquoi (US-136).
    refus: str = ""

    @property
    def configurable(self) -> bool:
        return self.lancement is not None


def _lire_frontmatter(texte: str, chemin: str) -> dict:
    """Lit le frontmatter `--- … ---` d'une fiche, sans dépendance externe."""
    lignes = texte.splitlines()
    if not lignes or lignes[0].strip() != "---":
        raise McpIllisible(f"{chemin} : pas de frontmatter (la première ligne n'est pas « --- »).")
    champs: dict = {}
    derniere = None
    for ligne in lignes[1:]:
        if ligne.strip() == "---":
            return champs
        if not ligne.strip() or ligne.lstrip().startswith("#"):
            continue
        # Une liste à tirets (classes d'outils, OBSIA #276) suit une clé sans valeur.
        if ligne.lstrip().startswith("- ") and (champs.get(derniere) == ""
                                               or isinstance(champs.get(derniere), list)):
            if champs[derniere] == "":
                champs[derniere] = []
            champs[derniere].append(ligne.lstrip()[2:].strip().strip('"').strip("'"))
            continue
        if ":" not in ligne:
            raise McpIllisible(f"{chemin} : ligne de frontmatter incomprise « {ligne} ».")
        cle, valeur = ligne.split(":", 1)
        derniere = cle.strip()
        valeur = valeur.strip().strip('"').strip("'")
        champs[derniere] = valeur
    raise McpIllisible(f"{chemin} : frontmatter non refermé (pas de second « --- »).")


def chemin_local(dossier_donnees: str | None = None) -> str:
    return os.path.join(dossier_donnees or os.environ.get("OBSIA_UI_DATA", "data"), LOCAL)


def marque_places(serveur: "ServeurMcp") -> list[str]:
    """Les **champs** de l'entrée de lancement encore à régler : une valeur
    d'exemple du gabarit, ou un champ requis absent (`command` d'un serveur
    stdio, `url` d'un serveur http). Rend des chemins de champ (`env.X`,
    `args[2]`), **jamais les valeurs** : une valeur peut mêler un exemple et un
    vrai secret (relecture PR #107, constat 4)."""
    if serveur.lancement is None or serveur.nom in _POSES_PAR_L_INTERFACE:
        return []
    trouves: list[str] = []

    def parcourir(valeur, chemin: str) -> None:
        if isinstance(valeur, dict):
            for cle, v in valeur.items():
                parcourir(v, f"{chemin}.{cle}" if chemin else str(cle))
        elif isinstance(valeur, list):
            for n, v in enumerate(valeur):
                parcourir(v, f"{chemin}[{n}]")
        elif isinstance(valeur, str) and any(e in valeur for e in _EXEMPLES):
            trouves.append(chemin)

    parcourir(serveur.lancement, "")
    genre = str(serveur.lancement.get("type") or "stdio").lower()
    requis = "url" if genre in ("http", "sse") else "command"
    if not serveur.lancement.get(requis):
        trouves.append(f"{requis} (absent)")
    return trouves


def raison_exemple(champs: list[str]) -> str:
    """Ce qu'on dit d'un serveur à régler : les champs, le fichier — jamais une
    valeur, et pas le chemin absolu de la machine."""
    return (f"à régler — {', '.join(champs)} — dans {LOCAL} "
            f"(dossier de données de l'interface, hors dépôt)")


def _lire_gabarit(dossier: str, nom_fichier: str = GABARIT) -> dict:
    chemin = os.path.join(dossier, nom_fichier)
    if not os.path.exists(chemin):
        return {}
    try:
        with open(chemin, encoding="utf-8") as f:
            contenu = json.load(f)
    except (OSError, ValueError) as exc:
        raise McpIllisible(f"{chemin} : illisible ({exc}).") from exc
    serveurs = contenu.get("mcpServers")
    if serveurs is None:
        raise McpIllisible(f"{chemin} : pas de clé « mcpServers ».")
    if not isinstance(serveurs, dict):
        raise McpIllisible(f"{chemin} : « mcpServers » n'est pas un objet.")
    for nom, entree in serveurs.items():
        # Une chaîne, un nombre ou `null` cassaient le tour plus loin avec un
        # message Python qui ne nommait ni le fichier ni l'entrée (PR #107, n° 3).
        if not isinstance(entree, dict):
            raise McpIllisible(f"{chemin} : l'entrée « {nom} » doit être un objet "
                               f"(type, command, args, env… ou type, url, headers).")
    return serveurs


def _fusionner(gabarit: dict, local: dict) -> dict:
    """L'entrée locale **complète** celle du gabarit : ses champs l'emportent,
    `env` et `headers` se fusionnent clé par clé — écrire seulement
    `{"env": {"SEARXNG_URL": …}}` garde la commande du gabarit (PR #107, n° 1)."""
    fusion = {**gabarit, **local}
    for cle in ("env", "headers"):
        if isinstance(gabarit.get(cle), dict) or isinstance(local.get(cle), dict):
            fusion[cle] = {**(gabarit.get(cle) or {}), **(local.get(cle) or {})}
    return fusion


#: Liste de la fiche → catégorie du tableau des niveaux.
CLASSES = {"outils_lecture": "mcp_lecture",
           "outils_ecriture_locale": "mcp_ecriture_locale",
           "outils_effet_externe": "mcp_effet_externe"}
NON_DECLARE = "mcp_non_declare"
CATEGORIES = (*CLASSES.values(), NON_DECLARE)


def _classes(champs: dict) -> dict:
    """Outil → catégorie. Un outil dans deux listes est ambigu : non déclaré."""
    classes: dict = {}
    for liste, categorie in CLASSES.items():
        outils = champs.get(liste)
        for outil in outils if isinstance(outils, list) else []:
            classes[outil] = NON_DECLARE if outil in classes else categorie
    return classes


def classe_outil(serveur: ServeurMcp, outil: str) -> str:
    """La catégorie d'un outil de ce serveur ; non déclaré par défaut."""
    return serveur.classes.get(outil, NON_DECLARE)


def _fiches(dossier: str) -> list[tuple[str, dict]]:
    """`(chemin, champs)` de chaque fiche `kind: mcp` du dossier, triées ; un
    dossier absent n'en a aucune, un fichier illisible lève en se nommant."""
    if not os.path.isdir(dossier):
        return []
    fiches = []
    for nom_fichier in sorted(os.listdir(dossier)):
        # Le README d'un dossier de fiches le présente : ce n'est pas une fiche.
        if not nom_fichier.endswith(".md") or nom_fichier == "README.md":
            continue
        chemin = os.path.join(dossier, nom_fichier)
        try:
            with open(chemin, encoding="utf-8") as f:
                texte = f.read()
        except OSError as exc:
            raise McpIllisible(f"{chemin} : illisible ({exc}).") from exc
        champs = _lire_frontmatter(texte, chemin)
        if champs.get("kind", "") == "mcp":
            fiches.append((chemin, champs))
    return fiches


def _serveur(chemin: str, champs: dict, lancement: dict | None, origine: str) -> ServeurMcp:
    return ServeurMcp(
        nom=champs.get("name") or os.path.splitext(os.path.basename(chemin))[0],
        description=champs.get("description", ""),
        transport=champs.get("transport") or champs.get("type") or "",
        permission=champs.get("permission", ""),
        lancement=lancement,
        classes=_classes(champs),
        origine=origine,
    )


def lister(chemin_coffre: str, dossier_donnees: str | None = None,
           dossier_interface: str | None = None) -> list[ServeurMcp]:
    """Les serveurs que le coffre déclare et les outils que l'interface sert,
    triés par nom, chacun avec son origine (US-135).

    Un fichier illisible lève `McpIllisible` en le nommant : la liste ne se
    tait pas sur ce qu'elle n'a pas su lire. Un nom déclaré plusieurs fois —
    casse comprise, des deux côtés ou d'un seul — est listé une fois, refusé
    (US-136).
    """
    dossier = os.path.join(chemin_coffre, DOSSIER_FICHES)
    declares: dict[str, list[tuple[str, ServeurMcp]]] = {}
    if os.path.isdir(dossier):
        gabarit = _lire_gabarit(dossier)
        # Les vraies valeurs de la machine complètent le gabarit, entrée par entrée.
        local = chemin_local(dossier_donnees)
        for nom, entree in _lire_gabarit(os.path.dirname(local) or ".", os.path.basename(local)).items():
            gabarit[nom] = _fusionner(gabarit.get(nom) or {}, entree)
        for chemin, champs in _fiches(dossier):
            serveur = _serveur(chemin, champs, None, ORIGINE_COFFRE)
            declares.setdefault(serveur.nom.casefold(), []).append(
                (chemin, replace(serveur, lancement=gabarit.get(serveur.nom))))
    # L'interface pose elle-même le lancement de ses outils : pas d'entrée de gabarit.
    for chemin, champs in _fiches(dossier_interface or DOSSIER_INTERFACE):
        serveur = _serveur(chemin, champs, None, ORIGINE_INTERFACE)
        declares.setdefault(serveur.nom.casefold(), []).append((chemin, serveur))
    return sorted((_seul_ou_refuse(memes) for memes in declares.values()), key=lambda s: s.nom)


def _seul_ou_refuse(memes: list[tuple[str, ServeurMcp]]) -> ServeurMcp:
    """Le serveur d'un nom déclaré une fois ; déclaré plusieurs fois, de deux
    côtés ou d'un seul, une entrée refusée qui nomme chaque fiche (US-136)."""
    premier = memes[0][1]
    if len(memes) == 1:
        return premier
    origines = {s.origine for _, s in memes}
    fiches = " et ".join(f"par {_PAR[s.origine]} ({chemin})" for chemin, s in memes)
    return replace(premier, lancement=None, classes={},
                   origine=premier.origine if len(origines) == 1 else ORIGINE_LES_DEUX,
                   refus=f"nom déclaré {len(memes)} fois — {fiches} : n'en garder qu'une")


def refus_du_nom(serveurs, nom: str) -> str:
    """La raison du refus d'un nom, casse ignorée comme à la lecture ; ou `""`."""
    return next((s.refus for s in serveurs if s.refus and s.nom.casefold() == nom.casefold()), "")


def traduire(lancement: dict, nom: str) -> dict:
    """Traduit une entrée du gabarit dans la forme ACP (`mcpServers`).

    Forme vérifiée dans le schéma officiel du protocole
    (`@zed-industries/agent-client-protocol`, `schema.d.ts`) :
    `Stdio` = `{name, command, args: string[], env: EnvVariable[]}` — **sans**
    champ `type` ; `Http` = `{name, type: "http", url, headers: HttpHeader[]}`.
    `EnvVariable` et `HttpHeader` sont des **listes** de `{name, value}`, là où
    le gabarit du coffre emploie des objets — c'est tout l'écart à couvrir.
    """
    genre = (lancement.get("type") or "stdio").lower()
    if genre == "stdio":
        env = lancement.get("env") or {}
        return {
            "name": nom,
            "command": lancement.get("command", ""),
            # requis par le schéma : toujours présent, même vide
            "args": list(lancement.get("args") or []),
            "env": [{"name": cle, "value": str(valeur)} for cle, valeur in env.items()],
        }
    if genre in ("http", "sse"):
        entetes = lancement.get("headers") or {}
        return {
            "name": nom,
            "type": genre,
            "url": lancement.get("url", ""),
            "headers": [
                {"name": cle, "value": str(valeur)} for cle, valeur in entetes.items()
            ],
        }
    raise McpIllisible(
        f"{nom} : transport « {genre} » inconnu dans le gabarit — ni stdio, ni http."
    )


#: Le préfixe des variables qui portent, hors ligne de commande, les valeurs
#: `env` et `headers` des MCP transmis au pont claude (2026-12-16).
PREFIXE_SECRET = "OBSIA_MCP_SECRET_"


def masquer_pour_claude(serveurs: list[dict]) -> tuple[list[dict], dict[str, str]]:
    """Les entrées `mcpServers` (forme ACP) sans valeur `env`, `headers` ni `url`.

    Le pont `claude-agent-acp` recopie les `mcpServers` reçus dans
    `--mcp-config` sur la ligne de commande de claude : jetons et clés y
    devenaient lisibles par `ps`. Chaque valeur est remplacée par
    `${OBSIA_MCP_SECRET_<n>}`, que claude développe à la lecture (mesuré le
    2026-12-16 sur le binaire du pont, la documentation ne le disant que de
    `.mcp.json`) ; la vraie valeur part dans l'environnement du pont, que
    `ps` ne montre pas. Une valeur vide, ou qui contient déjà `${`, reste
    telle quelle : la remplacer la priverait de son propre développement.
    L'URL d'un MCP HTTP aussi (2026-12-17, développement mesuré de même) :
    celle de l'outil de l'interface porte la clé de la conversation
    (`/mcp-interface/<clé>`), une autre peut porter un jeton en paramètre.
    Rend les entrées masquées et les variables à ajouter à l'environnement ;
    les entrées reçues ne sont pas modifiées.
    """
    secrets: dict[str, str] = {}
    masques = []

    def masquer(valeur: str) -> str:
        if not valeur or "${" in valeur:
            return valeur
        variable = f"{PREFIXE_SECRET}{len(secrets) + 1}"
        secrets[variable] = valeur
        return "${" + variable + "}"

    for serveur in serveurs:
        copie = dict(serveur)
        for champ in ("env", "headers"):
            if champ not in copie:
                continue
            paires = []
            for paire in copie[champ] or []:
                valeur = str(paire.get("value", ""))
                masquee = masquer(valeur)
                if masquee != valeur:
                    paire = {**paire, "value": masquee}
                paires.append(paire)
            copie[champ] = paires
        if isinstance(copie.get("url"), str):
            copie["url"] = masquer(copie["url"])
        masques.append(copie)
    return masques, secrets


def configurer(serveurs: list[ServeurMcp]) -> list[dict]:
    """Les entrées `mcpServers` des serveurs actifs et configurables."""
    return [traduire(s.lancement, s.nom) for s in serveurs if s.configurable]


def eprouver(serveur: ServeurMcp, delai: float = DELAI_EPREUVE) -> tuple[bool, str]:
    """`(joignable, raison)` — ce qu'on peut prouver sans être un client MCP.

    Pour un serveur stdio, la commande de lancement doit **se résoudre** : sans
    l'interpréteur, il n'y a pas de serveur. Pour un serveur http, on ouvre une
    connexion TCP — une réponse, quelle qu'elle soit, dit qu'il y a quelqu'un.

    **Ce que ça ne prouve pas** : que le serveur parle MCP. Les mots employés
    (« commande absente », « ne répond pas ») disent exactement ce qui a été
    constaté, jamais « en panne ».
    """
    if serveur.lancement is None:
        return False, f"configuration absente : aucune entrée dans {GABARIT}"
    exemples = marque_places(serveur)
    if exemples:
        return False, raison_exemple(exemples)
    genre = (serveur.lancement.get("type") or "stdio").lower()
    if genre == "stdio":
        commande = str(serveur.lancement.get("command") or "")
        if not commande:
            return False, "configuration absente : aucun champ « command »"
        if shutil.which(commande) is None:
            return False, f"commande absente du PATH : {commande}"
        return True, ""
    if genre in ("http", "sse"):
        url = str(serveur.lancement.get("url") or "")
        adresse = urlparse(url)
        if not adresse.hostname:
            return False, f"adresse illisible : {url!r}"
        port = adresse.port or (443 if adresse.scheme == "https" else 80)
        try:
            with socket.create_connection((adresse.hostname, port), timeout=delai):
                return True, ""
        except OSError as exc:
            return False, f"ne répond pas sur {adresse.hostname}:{port} ({exc.strerror or exc})"
    return False, f"transport « {genre} » inconnu"
