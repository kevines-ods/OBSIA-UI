"""Masquer ce qui a forme de secret avant de l'envoyer à un modèle distant
(harnais d'outils, tranche H2, 2026-11-15).

Les motifs sont **recopiés** du contrôle de fuite d'OBSIA (`publier.py`,
`garde_secrets.py`) : les deux dépôts restent séparés, aucun n'importe
l'autre. Recopie ne veut pas dire synchronisation — une évolution d'un côté
se reporte de l'autre à la main.

Ce que ce module garde :

- une **clé privée** se masque entière, de l'en-tête à la fin, corps compris ;
- un **bloc base64** de plusieurs lignes se masque même sans en-tête — c'est
  le corps d'une clé recopié par `tail` (relecture adverse du plan) ;
- le reste : jetons d'API à préfixe, clé AWS, valeur d'un secret affecté, et
  le jeton isolé à forte entropie.

Limite dite : c'est une garde par la forme. Un secret sans forme
reconnaissable passe, y compris dans la sortie d'une commande lancée sans
carte par un modèle distant (accepté par l'utilisateur, 2026-12-27).
"""
from __future__ import annotations

import math
import re
from collections import Counter

_CLE_PRIVEE = re.compile(
    r"-----BEGIN [A-Z ]*PRIVATE KEY(?: BLOCK)?-----.*?(?:-----END [A-Z ]*PRIVATE KEY(?: BLOCK)?-----|\Z)",
    re.DOTALL)
#: Trois lignes consécutives ou plus de base64 seul, de 24 caractères au moins
#: (40 chez la garde du coffre ; un corps de clé se recoupe aussi plus court —
#: revue #207).
_BLOC_BASE64 = re.compile(r"(?m)(?:^[ \t]*[A-Za-z0-9+/=]{24,}[ \t]*(?:\n|\Z)){3,}")
_MOTIFS = (
    ("jeton d'API", re.compile(r"\b(?:ghp|gho|ghs|ghu|github_pat|sk-ant|sk-proj|sk-live|AKIA|xox[abpr]|sk-(?=[A-Za-z0-9_-]{20})|(?i:age-secret-key-1))"
                               r"[-_A-Za-z0-9]{10,}")),
)
#: Une clé secrète AWS : quarante caractères base64, dont une majuscule, près
#: d'un mot qui dit ce qu'ils sont (sans majuscule, c'est une empreinte).
_AWS = re.compile(r"((?:[Aa][Ww][Ss]|[Ss]ecret|SECRET)[^\n]{0,40}?)"
                  r"\b((?=[A-Za-z0-9/+=]*[A-Z])[A-Za-z0-9/+=]{40})\b")
#: La valeur d'un secret affecté (`OPENAI_API_KEY=…`, `mot de passe : …`). Sans motif pour ce
#: qui précède le mot : sur une seule ligne énorme, il coûtait le carré de sa longueur.
_AFFECTE = re.compile(
    r"(?i)((?:password|passwd|api[_-]?key|secret|token|jeton|mdp"
    r"|mot[ _-]de[ _-]passe|cl[ée])(?:[_-][A-Za-z0-9]+)?\b[\"']?\s*[=:]\s*)"
    r"([\"'][^\"']{8,}[\"']|[^\s\"'()\[\]{},]{8,}(?=[\s,}]|$))")
_HEX = re.compile(r"^[0-9a-fA-F-]+$")


def _entropie(texte: str) -> float:
    total = len(texte)
    return -sum((n / total) * math.log2(n / total) for n in Counter(texte).values())


def _classes(texte: str) -> int:
    return sum((any(c.islower() for c in texte), any(c.isupper() for c in texte),
                any(c.isdigit() for c in texte), any(not c.isalnum() for c in texte)))


def _jeton_isole(mot: str) -> bool:
    """Un mot seul de 20 à 200 caractères qui porte un **morceau tiré au
    hasard** : 16 caractères au moins sans séparateur (`-_.:=/`), minuscules,
    majuscules et chiffres mêlés, à forte entropie. Un identifiant (`chargerDispositionPourSession`,
    `2026-10-08-modeles-locaux`, `OBSIA_UI_HOST=0.0.0.0`) est fait de mots
    courts ou d'une ou deux familles : il reste (mesuré sur les notes du coffre,
    2026-11-15). Ni chemin, ni empreinte."""
    mot = mot.strip("`*_,.;:'\"()")
    if not 20 <= len(mot) <= 200 or "/" in mot or "\\" in mot or _HEX.match(mot):
        return False
    return any(len(m) >= 16 and _entropie(m) >= 3.5
               and any(c.islower() for c in m) and any(c.isupper() for c in m) and any(c.isdigit() for c in m)
               for m in re.split(r"[-_.:=/]", mot))


def masquer(texte: str) -> tuple[str, int]:
    """`(texte masqué, nombre de valeurs masquées)`."""
    if not texte:
        return texte, 0
    compte = 0

    def remplacer(nom):
        def _(m):
            nonlocal compte
            compte += 1
            fin = "\n" if m.group(0).endswith("\n") else ""
            return f"[masqué : {nom}]{fin}"
        return _

    texte = _CLE_PRIVEE.sub(remplacer("clé privée"), texte)
    texte = _BLOC_BASE64.sub(remplacer("bloc base64"), texte)
    for nom, motif in _MOTIFS:
        texte = motif.sub(remplacer(nom), texte)

    def aws(m):
        nonlocal compte
        compte += 1
        return m.group(1) + "[masqué : clé secrète AWS]"

    texte = _AWS.sub(aws, texte)

    def affecte(m):
        nonlocal compte
        if m.group(2).startswith("[masqué"):
            return m.group(0)
        compte += 1
        return m.group(1) + "[masqué : secret affecté]"

    texte = _AFFECTE.sub(affecte, texte)

    def isole(m):
        nonlocal compte
        if _jeton_isole(m.group(0)):
            compte += 1
            return "[masqué : jeton isolé]"
        return m.group(0)

    texte = re.sub(r"[^\s\[\]]{20,200}", isole, texte)
    return texte, compte
