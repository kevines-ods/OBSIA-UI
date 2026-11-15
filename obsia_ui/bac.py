"""Le bac à sable des sous-agents (2026-11-15) — bubblewrap.

Tout sous-agent lancé par la voie déléguée (`claude`, `opencode`, `vibe`)
tourne sous `bwrap` : c'est le **système** qui borne, pas la promesse d'un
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
- le **réseau reste ouvert** dans cette tranche (le relais viendra ensuite) :
  la carte du sous-agent et la page Sous-agents le disent ;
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
    "NODE_ENV", "NODE_OPTIONS",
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


def _touches_de_maison(outil: str, maison: str = "") -> list[list[str]]:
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


def commande(cible: list, racine: str, ouvert: str, dossier_travail: str = "",
             outil: str = "", maison: str = "") -> list:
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
        "--ro-bind-try", "/run", "/run",
        "--ro-bind-try", "/bin", "/bin",
        "--ro-bind-try", "/sbin", "/sbin",
        "--ro-bind-try", "/usr/local/bin", "/usr/local/bin",
        "--proc", "/proc",
        "--dev", "/dev",
        "--tmpfs", "/tmp",
        "--tmpfs", "/var/tmp",
        "--tmpfs", maison,
        "--unshare-pid",
        "--die-with-parent",
    ]
    for mur in _touches_de_maison(outil, maison=maison):
        murs_value += mur
    # Le coffre : lecture seulement ; le dossier de la version : écriture ;
    # le chantier du sous-agent (où vit son contrat) : écriture.
    murs_value += ["--ro-bind", racine, racine]
    murs_value += ["--bind", ouvert, ouvert]
    if dossier_travail:
        murs_value += ["--bind", os.path.realpath(dossier_travail),
                       os.path.realpath(dossier_travail)]
    return murs_value + list(cible)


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
