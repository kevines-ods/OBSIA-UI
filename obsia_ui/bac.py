"""Le bac à sable des sous-agents (2026-11-15) — bubblewrap.

Tout sous-agent **prudent**, et tout sous-agent **vibe** quel que soit son
niveau (correction de cap du 2026-11-16 : lui contourne un refus de lecture
par le shell, mesuré — il ne sort jamais du bac) y tourne ; les claude et
opencode de confiance / autonome / dangereux partent **hors bac**. C'est le
**système** qui borne, pas la promesse d'un
harness. Les décisions du 2026-11-15 :

- le coffre monte en **lecture seule** ;
- un seul dossier du coffre est ouvert en écriture :
  `0-EN-VRAC/<nom-assaini-de-la-version>/` — créé s'il manque. C'est la zone
  d'écriture de la voie sous-agent, exprimée à l'identique par le juge
  (`gestionnaire.est_dans_le_bac`) et par les murs ci-dessous : les deux
  doivent dire la même chose (option A, validée par l'utilisateur ;
  constat d'incohérence signalé avant le code) ;
- `$HOME` est un tmpfs jetable : seul ce que le pont exige en lecture y est
  remonté (`--ro-bind-try`), les journaux de l'outil s'écrivent dans le
  tmpfs — perdus, c'est voulu ;
- `/proc` est isolé (`--unshare-pid`) : le bac ne voit pas les autres
  processus ;
- le **réseau est fermé** (`--unshare-net`, relais du 2026-11-15) : tout ce
  qui sort passe par le relais en mode journal (`obsia_ui.relais`) — tout y
  est autorisé et consigné (hôte, port, octets, durée — jamais un contenu,
  jamais une valeur d'en-tête). Sans relais vivant, aucun départ ;
- l'environnement est **épuré avant exec** (`epurer`) : le jeton de
  l'interface (`OBSIA_UI_*`) n'y entre jamais, la clé du modèle y reste —
  le pont en a besoin pour joindre son API. Jamais de valeur dans argv :
  `ps` ne dit que les chemins ;
- `bwrap` absent : aucun sous-agent lançable (`disponible` → `lancable`
  refuse et l'affiche). Fail-closed : le bac n'est pas une option, c'est le
  socle.

Mesuré le 2026-11-14 (`mesures/launcher_bac*.py`, faux coffre, bwrap 0.12) :
l'écriture hors dossier ouvert rend EROFS, la lecture d'un fichier hors bac
rend ENOENT, l'écriture dans le dossier ouvert passe — sur vibe et claude.
Bibliothèque standard uniquement.
"""

from __future__ import annotations

import os
import re
import shutil
import unicodedata
from typing import Optional

from . import relais as module_relais


class RefusBac(OSError):
    """Le bac refuse de se construire : un chemin du lancé ne satisfait pas
    ses règles (revue #205). Le texte part tel quel sur la carte —
    « le sous-agent n'a pas pu partir : … »."""


def verifier_sans_lien(racine: str, cible: str) -> None:
    """Aucun composant du chemin entre la racine du coffre et la cible ne
    peut être un lien symbolique (revue #205) : sinon le bac monterait la
    cible du lien — un dossier hors coffre, voire le dossier de données —
    en écriture, et le juge, qui suit `realpath`, l'accepterait. `lstat` à
    chaque composant, y compris la cible elle-même : un lien, même vers
    l'intérieur du coffre, ne part pas."""
    racine = os.path.realpath(racine)
    cible = os.path.abspath(cible)
    try:
        relatif = os.path.relpath(cible, racine)
    except ValueError as exc:
        raise RefusBac(f"{cible} n'est pas dans le coffre : {exc}") from exc
    morceaux = [m for m in relatif.split(os.sep) if m not in ("", ".")]
    if ".." in morceaux:
        raise RefusBac(f"le dossier ouvert ({cible}) n'est pas dans le coffre "
                       f"({racine}) : le sous-agent ne part pas")
    marche = racine
    for morceau in morceaux:
        marche = os.path.join(marche, morceau)
        if os.path.islink(marche):
            raise RefusBac(f"lien symbolique refusé : {marche} — "
                           "le sous-agent ne part pas")

#: Le binaire du bac. Cherché, pas supposé : une installation sans bwrap ne
#: lance aucun sous-agent, la raison le dit.
_BINAIRE = shutil.which("bwrap") or "/usr/bin/bwrap"

#: Le dossier des sous-agents dans le coffre — le seul qui se remonte en
#: écriture, à son sous-dossier.
VRAC = "0-EN-VRAC"

#: Ce que l'environnement du bac garde **de l'hôte** : le minimum vital d'un
#: processus qui parle à une API. Tout le reste est jeté — le jeton de
#: l'interface le premier (`OBSIA_UI_*` ne matche pas, il est exclu d'office).
ENV_GARDEES = frozenset({
    "PATH", "HOME", "TMPDIR", "LANG", "LC_ALL", "LC_CTYPE", "TERM",
    "XDG_RUNTIME_DIR", "XDG_CONFIG_HOME", "XDG_DATA_HOME", "XDG_CACHE_HOME",
    "SSL_CERT_FILE", "NODE_EXTRA_CA_CERTS", "REQUESTS_CA_BUNDLE",
    "HTTP_PROXY", "HTTPS_PROXY", "NO_PROXY", "http_proxy", "https_proxy", "no_proxy",
    "NODE_ENV", "NODE_OPTIONS", "npm_config_cache", "npm_config_prefer_offline", "npm_config_offline",
})

#: Les jetons d'API : un pont en a besoin pour joindre son modèle. Le nom suffit
#: à les reconnaître — jamais la valeur, qui ne sort pas d'ici.
_MOTIF_JETON = re.compile(r"(_API_KEY|_TOKEN|_AUTH_TOKEN)$|^(ANTHROPIC|MISTRAL|OPENAI|GITHUB)_",
                          re.IGNORECASE)

_INTERDITES = ("..",)


def disponible() -> bool:
    """`bwrap` est-il là ? Le seul fait qui ouvre la voie déléguée."""
    return shutil.which(_BINAIRE) is not None or os.access(_BINAIRE, os.X_OK)


def assainir(nom: object) -> str:
    """Le nom de dossier d'une version : minuscules, lettres et chiffres,
    tirets ; borné pour ne pas pas faire un chemin démesuré. Deux versions dont
    les noms ne diffèrent que par ce que l'assainissement retire partagent
    le dossier — limite assumée, les noms de version sont uniques et lisibles.
    """
    texte = (nom if isinstance(nom, str) else "").lower()
    # NFKD : « é » devient « e » et son accent — l'accent part avec le reste.
    ascii_ = unicodedata.normalize("NFKD", texte).encode("ascii", "ignore").decode()
    garde = [c if (c.isalnum() and c.isascii()) else "-" for c in ascii_]
    assaini = "-".join(morceau for morceau in "".join(garde).split("-") if morceau)
    return assaini[:40] or "sous-agent"


def dossier_ouvert(coffre: str, nom_version: str) -> str:
    """Le dossier du coffre ouvert en écriture pour cette version — créé s'il
    manque. `os.makedirs` sans écraser : un dossier déjà là sert tel quel.
    Revue #205 : aucun composant du chemin (notamment `0-EN-VRAC/` lui-même)
    ne peut être un lien symbolique — vérifié **avant** la création et
    **après** coup (création atomique, puis re-lire), sans quoi le bac
    monterait la cible du lien en écriture."""
    coffre = os.path.realpath(coffre)
    vrac = os.path.join(coffre, VRAC)
    chemin = os.path.join(vrac, assainir(nom_version))
    verifier_sans_lien(coffre, vrac)
    verifier_sans_lien(coffre, chemin)
    os.makedirs(chemin, exist_ok=True)
    verifier_sans_lien(coffre, vrac)
    verifier_sans_lien(coffre, chemin)
    return chemin


def epurer(environ: dict, supplement: Optional[dict] = None) -> dict:
    """L'environnement qui entre dans le bac : la liste gardée, les jetons
    d'API reconnus par leur nom, et le complément du pont **en entier** —
    c'est lui qui porte les barrières (`OPENCODE_CONFIG_CONTENT`,
    `VIBE_ENABLE_SUBAGENTS`) et les réglerait deux fois qu'il ne faut pas le
    couper. Jamais une clé `OBSIA_UI_*` : c'est le jeton de l'interface.
    """
    env = {}
    for cle, valeur in (environ or {}).items():
        if cle.startswith("OBSIA_UI_"):
            continue
        if cle in ENV_GARDEES or _MOTIF_JETON.search(cle):
            env[cle] = valeur
    for cle, valeur in (supplement or {}).items():
        if not cle.startswith("OBSIA_UI_"):
            env[cle] = valeur
    return env


def _maison() -> str:
    return os.path.expanduser("~")


def _touches_de_maison(outil: str, maison: str = "",
                       cache_npm: str = "") -> list[list[str]]:
    """Les remontées en lecture que ce pont exige dans son `$HOME` jetable —
    mesuré plutôt que deviné (2026-11-14, affiné 2026-11-15 revue #205) :

    - toutes : le `~/.npm` de npx (les ponts « à la demande » y vivent),
      les binaires de `~/.local/bin` ;
    - `claude` : ses crédentials et son `settings.json`, son paquet
      `~/.local/share/claude` ;
    - `vibe` : les venvs d'uv qui portent son binaire — et **rien** de
      `~/.vibe`. Mesuré (2026-11-15, bac + `$HOME` vide + la clé du modèle
      dans l'environnement) : le pont démarre, ouvre sa session et annonce
      ses modes (« ask », « accept-edits », « auto-approve ») sans un seul
      fichier de `~/.vibe` ; ses journaux, s'il en écrit, naissent dans le
      tmpfs — perdus, c'est voulu. Si un jour un fichier de config devient
      nécessaire, il se montera un par un — jamais le dossier entier, qui
      porte l'historique ;
    - `opencode` : sa config `~/.config/opencode`, son auth `auth.json` — le
      reste de `~/.local/share/opencode` est jetable.
    Rien d'inventé pour un outil inconnu : tmpfs seul. `maison` ne sert
    qu'à l'épreuve : le vrai lancé garde le `$HOME` de l'utilisateur.
    """
    maison = maison or _maison()
    murs = [
        ["--ro-bind-try", f"{maison}/.npm", f"{maison}/.npm"],
        ["--ro-bind-try", f"{maison}/.local/bin", f"{maison}/.local/bin"],
    ]
    nom = (outil or "").lower()
    if nom.endswith(":claude"):
        murs += [
            ["--tmpfs", f"{maison}/.claude"],
            ["--ro-bind-try", f"{maison}/.claude/.credentials.json",
             f"{maison}/.claude/.credentials.json"],
            ["--ro-bind-try", f"{maison}/.claude/settings.json",
             f"{maison}/.claude/settings.json"],
            ["--ro-bind-try", f"{maison}/.local/share/claude", f"{maison}/.local/share/claude"],
        ]
        if cache_npm:
            # Cache permanent du pont (2026-11-16) : rempli hors bac par le
            # préchauffage (`obsia_ui.cache_npm`), monté en lecture seule —
            # le paquet n'est plus rapatrié par le départ, et le bac ne peut
            # pas y écrire. Jamais `~/.npmrc` : aucun ticket de registre n'y
            # entre, le cache ne vit que du préchauffage.
            # Mesuré (2026-11-16) : dans le bac, le pont ne part pas par npx
            # mais par son binaire extrait du cache (`argv_pont` de
            # providers/acp.py) — npx revalide son packument au registre à
            # chaque lancement, `--offline` même ne tient que sur un cache
            # frais. Rien n'écrit ici : ro seul, pas de couche d'écriture.
            vrai = os.path.realpath(cache_npm)
            murs += [["--ro-bind", vrai, vrai]]
    elif nom.endswith(":vibe"):
        murs += [
            ["--ro-bind-try", f"{maison}/.local/share/uv", f"{maison}/.local/share/uv"],
        ]
    elif nom.endswith(":opencode"):
        murs += [
            ["--ro-bind-try", f"{maison}/.config/opencode", f"{maison}/.config/opencode"],
            ["--tmpfs", f"{maison}/.local/share/opencode"],
            ["--ro-bind-try", f"{maison}/.local/share/opencode/auth.json",
             f"{maison}/.local/share/opencode/auth.json"],
        ]
    return murs


def transfereur(dossier_travail: str, socket_rela: str, etiquete: str = "",
                outil: str = "") -> list:
    """L'argv du transféreur TCP→unix écrit dans le chantier, embarqué : le
    bac n'a pas le dépôt sous les yeux. Le chemin de la socket vient de
    l'instance (S4b) — jamais recalculé ici : deux interfaces, deux sockets.
    Relais mort : pas de départ, refusé avant, dans `commande`. L'`outil`
    (S6, 2026-11-22) : le **pont** que le transféreur nomme au relais, pour
    la liste blanche par pont — un nom de la liste, jamais un secret."""
    chem = os.path.join(dossier_travail, "relais-transfereur.py")
    if not os.path.exists(chem):
        with open(chem, "w", encoding="utf-8") as f:
            f.write(module_relais.SOURCE_TRANSFEREUR.format(
                python="/usr/bin/python3" if os.path.exists("/usr/bin/python3") else "python3",
            ))
    return ["python3", chem, socket_rela, etiquete, outil, "3128"]


def commande(cible: list, racine: str, ouvert: str, dossier_travail: str = "",
             outil: str = "", maison: str = "", etiquete: str = "",
             socket_rela: str = "", cache_npm: str = "") -> list:
    """L'argv complet du bac : `bwrap` + murs + la cible du pont, telle
    quelle. Aucune valeur d'environnement n'y entre — jamais de secret dans
    `ps`. La cible suit les murs : le dernier argv est le premier de `cible`.

    Fail-closed au point unique des murs (revue #205) : le dossier ouvert
    est re-vérifié lien par lien — les murs ne se construisent que sur un
    chemin déjà garanti par `dossier_ouvert`, jamais sur une promesse — et
    le chantier est refusé s'il vit dans le coffre, dans le dossier ouvert
    ou dans la maison remontée (le chantier se crée par
    `sous_agents.dossier_de_travail`, hors TMPDIR). `maison` ne sert qu'à
    l'épreuve, sur une maison factice.
    """
    racine = os.path.realpath(racine)
    ouvert = os.path.realpath(ouvert)
    maison = maison or _maison()
    verifier_sans_lien(racine, ouvert)
    # Réseau fermé (2026-11-15, relais en mode journal) : il ne reste que
    # `lo`, et tout ce qui sort passe par la socket du relais. Pas de relais
    # vivant : pas de départ — le sous-agent n'irait nulle part.
    # S4b : la socket du relais vient de l'instance — c'est elle qui sait
    # la sienne. Sans socket, personne ne recalcule rien : pas de départ.
    if not socket_rela:
        raise RefusBac("la socket du relais de cette instance est inconnue "
                       "— le sous-agent ne part pas")
    if not module_relais.vivant(socket_rela):
        raise RefusBac(module_relais.REFUS_RELAIS)
    # Pont authentifié (2026-11-24) : le bac ne reçoit que la socket de SON
    # pont — c'est elle qui dit au relais quelle liste s'applique.
    # Sans pont nommé, aucune socket n'entre dans le bac (relecture de #279 :
    # la principale y servirait à demander des ponts sans fin) — le bac reste
    # sans réseau, comme avant.
    socket_principale = socket_rela
    socket_rela = module_relais.socket_du_pont(socket_rela, outil) if outil else ""
    if outil and not socket_rela:
        raise RefusBac(f"le relais n'a pas ouvert la socket du pont « {outil} » "
                       "— le sous-agent ne part pas")
    # Le chantier doit exister pour porter le transféreur : sans lui, rien.
    if not (dossier_travail and os.path.isdir(dossier_travail)):
        raise RefusBac("aucun dossier de travail pour le transféreur du "
                       "relais — le sous-agent ne part pas")
    for borne, legende in ((racine, "dans le coffre"),
                           (ouvert, "dans le dossier ouvert"),
                           (maison, "dans la maison remontée")):
        reelle = os.path.realpath(dossier_travail or "")
        if (dossier_travail and (reelle == os.path.realpath(borne)
                                 or reelle.startswith(os.path.realpath(borne) + os.sep))):
            raise RefusBac(f"le dossier de travail ({dossier_travail}) vit {legende} "
                           "— le sous-agent ne part pas")
    murs_value = [
        _BINAIRE,
        "--ro-bind", "/usr", "/usr",
        "--ro-bind", "/lib", "/lib",
        "--ro-bind", "/lib64", "/lib64",
        "--ro-bind-try", "/etc", "/etc",
        # Tout /run masqué, pas remonté (2026-11-24, mesuré sur le harnais
        # puis ici) : il porte des sockets joignables qui contournent
        # `--unshare-net` — tailscaled (le tailnet), systemd-resolved (le
        # DNS), le D-Bus système. Seule la socket du relais revient, plus bas.
        "--tmpfs", "/run",
        "--ro-bind-try", "/bin", "/bin",
        "--ro-bind-try", "/sbin", "/sbin",
        "--ro-bind-try", "/usr/local/bin", "/usr/local/bin",
        "--proc", "/proc",
        "--dev", "/dev",
        "--tmpfs", "/tmp",
        "--tmpfs", "/var/tmp",
        "--tmpfs", maison,
        "--unshare-pid",
        "--unshare-net",
        "--die-with-parent",
        # La socket du relais **de cette instance**, montée au même chemin :
        # le transféreur du bac y connecte, le relais (hors bac) en tient
        # l'autre bout.
    ]
    if socket_rela:
        murs_value += ["--ro-bind", socket_rela, socket_rela]
    for mur in _touches_de_maison(outil, maison=maison, cache_npm=cache_npm):
        murs_value += mur
    # Le coffre : lecture seulement ; le dossier de la version : écriture ;
    # le chantier du sous-agent (où vit son contrat) : écriture.
    murs_value += ["--ro-bind", racine, racine]
    murs_value += ["--bind", ouvert, ouvert]
    if dossier_travail:
        murs_value += ["--bind", os.path.realpath(dossier_travail),
                       os.path.realpath(dossier_travail)]
    # Le pont ne part pas seul : le transféreur l'ouvre en écoutant
    # 127.0.0.1:3128 dans le netns du bac, puis le remplace sur place.
    return murs_value + transfereur(dossier_travail, socket_rela or socket_principale, etiquete,
                                    outil) + list(cible)


def lancer(cible: list, environ: dict, racine: str, ouvert: str,
           dossier_travail: str = "", outil: str = "") -> "subprocess.Popen":
    """Version jetable : ce que la sonde de mesure exécutait, gardée pour
    l'épreuve. Le serveur n'appelle que `commande` + son `Popen` à lui."""
    import subprocess
    return subprocess.Popen(
        commande(cible, racine=racine, ouvert=ouvert,
                 dossier_travail=dossier_travail, outil=outil),
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True,
        encoding="utf-8", errors="replace", bufsize=1,
        env=epurer(environ))
