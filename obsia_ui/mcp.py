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

Une fiche sans entrée dans le gabarit est **listée quand même**, avec l'état
« configuration absente » : la cacher reviendrait à mentir sur ce que le coffre
déclare. Son activation est refusée, en nommant le fichier qui manque.

L'état d'activation, lui, n'a rien à faire dans le coffre : il vit dans le
dossier de données de l'interface (`mcp.json`), et vaut « aucun serveur actif »
par défaut — embarquer un outil est une décision, pas un héritage.
"""

from __future__ import annotations

import json
import os
import shutil
import socket
import tempfile
from dataclasses import dataclass
from urllib.parse import urlparse

DOSSIER_FICHES = os.path.join("OBSIA", "IA", "MCP")
GABARIT = "mcp.example.json"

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

    @property
    def configurable(self) -> bool:
        return self.lancement is not None


def _lire_frontmatter(texte: str, chemin: str) -> dict:
    """Lit le frontmatter `--- … ---` d'une fiche, sans dépendance externe."""
    lignes = texte.splitlines()
    if not lignes or lignes[0].strip() != "---":
        raise McpIllisible(f"{chemin} : pas de frontmatter (la première ligne n'est pas « --- »).")
    champs: dict = {}
    for ligne in lignes[1:]:
        if ligne.strip() == "---":
            return champs
        if not ligne.strip() or ligne.lstrip().startswith("#"):
            continue
        if ":" not in ligne:
            raise McpIllisible(f"{chemin} : ligne de frontmatter incomprise « {ligne} ».")
        cle, valeur = ligne.split(":", 1)
        champs[cle.strip()] = valeur.strip().strip('"').strip("'")
    raise McpIllisible(f"{chemin} : frontmatter non refermé (pas de second « --- »).")


def _lire_gabarit(dossier: str) -> dict:
    chemin = os.path.join(dossier, GABARIT)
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
    return serveurs


def lister(chemin_coffre: str) -> list[ServeurMcp]:
    """Les serveurs que le coffre déclare, triés par nom.

    Un fichier illisible lève `McpIllisible` en le nommant : la liste ne se
    tait pas sur ce qu'elle n'a pas su lire.
    """
    dossier = os.path.join(chemin_coffre, DOSSIER_FICHES)
    if not os.path.isdir(dossier):
        return []
    gabarit = _lire_gabarit(dossier)
    serveurs: list[ServeurMcp] = []
    for nom_fichier in sorted(os.listdir(dossier)):
        if not nom_fichier.endswith(".md"):
            continue
        chemin = os.path.join(dossier, nom_fichier)
        try:
            with open(chemin, encoding="utf-8") as f:
                texte = f.read()
        except OSError as exc:
            raise McpIllisible(f"{chemin} : illisible ({exc}).") from exc
        champs = _lire_frontmatter(texte, chemin)
        if champs.get("kind", "") != "mcp":
            continue
        nom = champs.get("name") or os.path.splitext(nom_fichier)[0]
        serveurs.append(
            ServeurMcp(
                nom=nom,
                description=champs.get("description", ""),
                transport=champs.get("transport") or champs.get("type") or "",
                permission=champs.get("permission", ""),
                lancement=gabarit.get(nom),
            )
        )
    serveurs.sort(key=lambda s: s.nom)
    return serveurs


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


class EtatMcp:
    """L'activation, côté interface — un JSON dans le dossier de données.

    Écrit comme les sessions : fichier temporaire puis `os.replace`, pour
    qu'un arrêt brutal ne laisse pas un état à moitié écrit.
    """

    def __init__(self, dossier_donnees: str):
        self._dossier = dossier_donnees
        self._chemin = os.path.join(dossier_donnees, "mcp.json")

    def actifs(self) -> list[str]:
        if not os.path.exists(self._chemin):
            return []
        try:
            with open(self._chemin, encoding="utf-8") as f:
                contenu = json.load(f)
        except (OSError, ValueError) as exc:
            raise McpIllisible(f"{self._chemin} : état d'activation illisible ({exc}).") from exc
        actifs = contenu.get("actifs", [])
        return sorted(str(nom) for nom in actifs)

    def _ecrire(self, actifs: list[str]) -> None:
        os.makedirs(self._dossier, exist_ok=True)
        descripteur, temporaire = tempfile.mkstemp(dir=self._dossier, prefix=".mcp-", suffix=".tmp")
        try:
            with os.fdopen(descripteur, "w", encoding="utf-8") as f:
                json.dump({"actifs": sorted(set(actifs))}, f, ensure_ascii=False, indent=2)
            os.replace(temporaire, self._chemin)
        except BaseException:
            if os.path.exists(temporaire):
                os.unlink(temporaire)
            raise

    def activer(self, nom: str) -> list[str]:
        actifs = set(self.actifs())
        actifs.add(nom)
        self._ecrire(list(actifs))
        return sorted(actifs)

    def desactiver(self, nom: str) -> list[str]:
        actifs = set(self.actifs())
        actifs.discard(nom)
        self._ecrire(list(actifs))
        return sorted(actifs)
