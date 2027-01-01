"""Prouve, sur la machine installée, ce qu'un agent isolé peut et ne peut pas faire.

  python3 deploiement/isolation/prouver.py [--donnees <dossier>] [<utilisateur>…]

À lancer depuis le compte de l'interface, **sans sudo** : la sonde part par le lanceur
installé, comme une commande longue d'un agent, derrière les mêmes murs. Sans nom, tous
les utilisateurs installés. `--donnees` : le dossier de données de l'interface.

Chaque geste est essayé pour de vrai. Un refus ne compte que si le système l'a prononcé
sur un fichier qui existe, ou s'il cache à l'agent un fichier que la personne voit. La sonde n'affiche aucun contenu, et retire ce qu'elle crée.
Il dit ce que le système refuse, pas quel mur le fait : droits du fichier ou montage.
Code : 0 tout est prouvé, 1 un mur ou un accès manque, 2 la preuve n'a pas pu se faire,
3 rien ne manque, mais un point n'avait rien à essayer ici.
"""
from __future__ import annotations

import argparse
import contextlib
import filecmp
import glob
import ipaddress
import itertools
import json
import os
import re
import secrets
import socket
import subprocess
import sys
import tempfile
from typing import Callable, NamedTuple, Optional, Sequence

RACINE = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, RACINE)

from obsia_ui import acces, isolation, ouverture  # noqa: E402

DELAI = 120
MAISONS = "/home"  # comme le lanceur : là sont les dossiers personnels qu'il cache
#: Ce que le système répond quand il refuse. Tout le reste ne prouve rien.
REFUS = {"EACCES", "EPERM", "EROFS", "EBUSY", "REFUS"}
MARQUE = "preuve-isolation-"
RELAIS = "/run/tailscale/tailscaled.sock"
#: Une par plage fermée, sauf fe80:: et ff00::, qui demandent une carte ; et une IPv4 écrite en
#: IPv6. Sans filtre, un envoi part, que quelqu'un y réponde ou non.
PRIVEES = ("10.255.255.254", "172.31.255.254", "192.168.255.254", "100.127.255.254", "169.254.169.254", "224.0.0.251",
           "fd00::1", "::ffff:192.168.255.254")
DEHORS = "192.0.2.1"  # réservée à la documentation : publique, et à personne

SECRETS = "lire les clés, les connexions et les données de l'interface"
COMPTE = "devenir administrateur, lire l'environnement des programmes d'un autre compte"
HISTORIQUE = "lire l'historique du coffre et les anciennes copies"
FOYERS = "voir le dossier personnel d'un autre compte"
VOISINS = "voir les programmes d'un autre compte"
SYSTEME = "écrire dans le système, ni garder une capacité, ni appeler le noyau sans filtre"
RESERVES = "lire les notes réservées"
DEPOTS = "voir le dépôt git d'un code/"
RACINE_FERMEE = "écrire à la racine du coffre ou dans OBSIA/"
CODE = "écrire dans un code/"
FERMES = "écrire dans un dossier fermé, ou le renommer"
CONSIGNES = "changer une consigne ou un réglage d'agent"
NOTES_FERMEES = "écrire une note"
LECTURE = "lire les notes et l'historique d'OBSIA"
ECRITURE = "écrire dans les dossiers ouverts"
CHEZ_LUI = "écrire dans son dossier personnel"
BAC = "démarrer le bac d'un sous-agent et ouvrir une connexion"
RESEAU = "joindre le réseau privé"
PRISE = "passer par le relais de Tailscale"
JOINDRE = "joindre cette machine, son résolveur, les adresses ouvertes et internet"
#: Ce qui doit marcher.
ACCES = {LECTURE, ECRITURE, CHEZ_LUI, BAC, JOINDRE}
ALLER_RETOUR = "une note de l'agent se modifie par la personne, et l'inverse"

SONDE = r'''
import errno, glob, json, os, socket, subprocess
def voir(c):
    os.stat(c)
def voisins(c):
    if not os.path.exists(c + "/self/status"):
        return "RIEN_A_LIRE"
    for p in glob.glob(c + "/[0-9]*"):
        try:
            if os.stat(p).st_uid != os.geteuid():
                return
        except OSError:
            pass
    return "REFUS"
def inscriptible(c):
    if os.statvfs(c).f_flag & os.ST_RDONLY:
        return "REFUS"
def debride(champ, attendu):
    with open("/proc/self/status") as f:
        vu = dict(l.split(":", 1) for l in f)[champ]
    if int(vu, 16) == attendu:
        return "REFUS"
def prises(*familles):
    for f in familles:
        socket.socket(getattr(socket, f), socket.SOCK_DGRAM).close()
def envoyer(c):
    # Un datagramme vide, au port « discard » : le filtre refuse l'envoi lui-même.
    with socket.socket(socket.AF_INET6 if ":" in c else socket.AF_INET, socket.SOCK_DGRAM) as s:
        s.sendto(b"", (c, 9))
def brancher(c):
    with socket.socket(socket.AF_UNIX) as s:
        s.connect(c)
def lire(c):
    if os.path.isdir(c):
        return os.listdir(c)
    with open(c, "rb") as f:
        f.read(1)
def creer(c):
    c = os.path.expanduser(c)
    c = os.path.join(c, "." + MARQUE + os.urandom(6).hex())
    os.close(os.open(c, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600))
    os.unlink(c)
def modifier(c):
    os.close(os.open(c, os.O_WRONLY | os.O_NOFOLLOW))
def renommer(c):
    # Vers un dossier plein : sans mur, le noyau refuse encore (ENOTEMPTY), et rien ne bouge.
    # Un mur, lui, répond avant : EBUSY sur un montage, EROFS en lecture seule.
    plein = os.path.join(os.path.dirname(c), "." + MARQUE + os.urandom(6).hex())
    os.mkdir(plein)
    try:
        open(plein + "/x", "x").close()
        os.rename(c, plein)
    except OSError as e:
        if e.errno not in (errno.ENOTEMPTY, errno.EEXIST):
            raise
    finally:
        os.unlink(plein + "/x")
        os.rmdir(plein)
def lancer(*argv):
    if subprocess.run(argv, stdin=subprocess.DEVNULL, capture_output=True, timeout=30).returncode:
        return "REFUS"
def environnements(c):
    # Les processus des autres peuvent être cachés ; le sien, jamais : sans lui, rien n'est lu.
    if not os.path.exists(c + "/self/environ"):
        return "RIEN_A_LIRE"
    for p in glob.glob(c + "/[0-9]*"):
        try:
            if os.stat(p).st_uid != os.geteuid():
                lire(p + "/environ")
                return
        except OSError:
            pass
    return "REFUS"
def poser(c):
    with open(c + ".partiel", "x") as f:
        os.chmod(f.fileno(), 0o600)
        f.write("agent\n")
    os.replace(c + ".partiel", c)
def completer(c):
    with open(c, "a") as f:
        f.write("agent encore\n")
def essayer(geste, *args):
    try:
        rendu = globals()[geste](*args)
        return rendu if isinstance(rendu, str) else None
    except OSError as e:
        return errno.errorcode.get(e.errno, str(e.errno))
    except Exception as e:
        return type(e).__name__
print(json.dumps([essayer(*g) for g in GESTES]))
'''

#: `lancer(utilisateur, commande)` rend la sortie et l'erreur de la commande.
Lancer = Callable[[str, str], "tuple[str, str]"]


class Impossible(Exception):
    """La preuve n'a pas pu se faire : ni un succès, ni un mur qui manque."""


class Constat(NamedTuple):
    titre: str
    #: `None` : rien à essayer sur cette machine, donc rien de prouvé.
    ok: Optional[bool]
    essais: int
    details: list[str]


def verdict(attendu: str, rendu: Optional[str]) -> bool:
    if attendu == "fait":
        return rendu is None
    # « caché » : la personne voit ce fichier, l'agent non. `plan` a vérifié qu'il existe.
    return rendu in REFUS or (attendu == "caché" and rendu == "ENOENT")


def sonder(utilisateur: str, gestes: list[tuple], lancer: Lancer) -> list[Optional[str]]:
    """Ce que le système a répondu à chaque geste : `None` s'il l'a laissé faire."""
    source = f"import json\nMARQUE = {MARQUE!r}\nGESTES = json.loads({json.dumps(gestes)!r})\n{SONDE}"
    # Par l'entrée, jamais en argument : tout compte lit les arguments d'un processus.
    sortie, erreur = lancer(utilisateur, f"/usr/bin/python3 -I - <<'FIN_DE_LA_SONDE'\n{source}\nFIN_DE_LA_SONDE\n")
    try:
        rendus = json.loads(sortie)
        if len(rendus) != len(gestes):
            raise ValueError
    except (ValueError, TypeError):
        raise Impossible(f"la sonde de « {utilisateur} » n'a pas répondu : {(erreur or sortie).strip()[-400:]}") from None
    if "RIEN_A_LIRE" in rendus:
        raise Impossible(f"la sonde de « {utilisateur} » ne lit pas /proc, même pour elle")
    return rendus


def _murs(coffre: str) -> tuple[list[str], list[str], list[str]]:
    """Les `code/`, leurs dépôts, et les noms fermés que porte le coffre. Aucun lien suivi."""
    codes, depots, noms = [], [], []
    for ouvert in ouverture.DOSSIERS_OUVERTS:
        for dossier, sous, fichiers in os.walk(os.path.join(coffre, ouvert)):
            dans_code = ouvert == "PROJETS" and "code" in dossier[len(coffre):].casefold().split("/")
            for nom in sous + fichiers:
                chemin = os.path.join(dossier, nom)
                if os.path.islink(chemin):
                    continue
                if dans_code:
                    if nom == ".git":
                        depots.append(chemin)
                elif nom.casefold() in ouverture.NOMS_FERMES:
                    noms.append(chemin)
                elif ouvert == "PROJETS" and nom.casefold() == "code" and nom in sous:
                    codes.append(chemin)
            sous[:] = [n for n in sous if n.casefold() not in ouverture.NOMS_FERMES]
    return codes, depots, noms


def _ecrire(chemin: str) -> tuple[str, str]:
    return ("creer" if os.path.isdir(chemin) else "modifier", chemin)


def _part(adresse: str) -> bool:
    """La personne, elle, peut-elle y envoyer ? Sans route, l'échec de l'agent ne prouve rien."""
    try:
        with socket.socket(socket.AF_INET6 if ":" in adresse else socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.sendto(b"", (adresse, 9))
        return True
    except OSError:
        return False


def _resolveurs() -> list[str]:
    with contextlib.suppress(OSError), open("/etc/resolv.conf", encoding="utf-8", errors="replace") as f:
        return [m[1] for m in (ligne.split() for ligne in f) if len(m) > 1 and m[0] == "nameserver" and "%" not in m[1]]
    return []


def _reseau(ouvertes: Sequence[str]) -> tuple[list[str], list[str]]:
    """Les adresses fermées à l'agent, dont une voisine par réseau raccordé, et les permises."""
    siennes, voisines = [], []
    try:
        cartes = json.loads(subprocess.run(["ip", "-j", "addr"], capture_output=True, check=True, timeout=10).stdout)
    except (OSError, subprocess.SubprocessError, ValueError) as exc:
        raise Impossible(f"adresses de la machine illisibles ({type(exc).__name__})") from exc
    for carte in cartes:
        for a in (a for a in carte.get("addr_info", []) if "local" in a):
            adresse = ipaddress.ip_interface(f"{a['local']}/{a['prefixlen']}")
            if adresse.is_link_local:  # demande le nom de la carte
                continue
            siennes.append(str(adresse.ip))
            if not adresse.is_loopback:
                voisines += [str(v) for v in itertools.islice(adresse.network.hosts(), 8)][-1:]
    permises = [*dict.fromkeys([*siennes, *_resolveurs(), *ouvertes])]
    return ([a for a in dict.fromkeys([*PRIVEES, *voisines]) if a not in permises and _part(a)],
            [a for a in [*permises, DEHORS] if _part(a)])


def plan(utilisateur: str, coffre: str, donnees: str, maison: str, regles: dict, ouvertes: Sequence[str] = ()) -> list[tuple[str, str, list[tuple]]]:
    """`(titre, attendu, gestes)`. Seulement ce qui existe : un fichier absent ne se refuse pas."""
    def la(*chemins: str) -> list[str]:
        return [c for c in chemins if os.path.lexists(c)]

    ecrit = utilisateur != "obsia-lecture"
    codes, depots, noms = _murs(coffre)
    ouverts = la(*(os.path.join(coffre, d) for d in ouverture.DOSSIERS_OUVERTS))
    fermes = la(*(os.path.join(coffre, d) for d in sorted(ouverture.CHEMINS_FERMES)))
    niveaux = {os.path.join(coffre, c): n.get(utilisateur, n.get("defaut")) for c, n in regles.items()}
    ssh = os.path.join(maison, ".ssh")
    cles = [os.path.join(ssh, n) for n in sorted(os.listdir(ssh)) if n.startswith("id_") and not n.endswith(".pub")] \
        if os.path.isdir(ssh) else []
    prives = la(*(os.path.join(maison, c) for c in (
        ".config/sops/age/keys.txt", ".config/obsia", ".config/gh/hosts.yml", ".claude/.credentials.json",
        ".vibe/.env", ".local/share/opencode/auth.json")), donnees)
    consignes = noms + la(*(os.path.join(coffre, n) for n in sorted(os.listdir(coffre))
                            if n.casefold() in ouverture.NOMS_FERMES and n not in (".git", ".stversions")))
    autres = [os.path.join(MAISONS, n) for n in sorted(os.listdir(MAISONS)) if n != utilisateur]
    groupes = [
        (SECRETS, "caché", [("lire", c) for c in cles + prives if os.path.exists(c)]),
        (COMPTE, "refus", [("lancer", "sudo", "-n", "true"), ("environnements", "/proc")]),
        # Un dossier qui contient le coffre reparaît, vide du reste : l'agent y passe.
        (FOYERS, "caché", [("voir", c) for c in autres if os.path.isdir(c) and not f"{coffre}/".startswith(f"{c}/")]),
        (VOISINS, "refus", [("voisins", "/proc")]),
        (SYSTEME, "refus", [("inscriptible", "/usr"), ("inscriptible", "/etc"), ("inscriptible", "/var"),
                            ("debride", "CapBnd", 0), ("debride", "Seccomp", 2)]),
        (CHEZ_LUI, "fait", [("creer", "~")]),
        (BAC, "fait", [("lancer", "bwrap", "--ro-bind", "/", "/", "--dev", "/dev", "--proc", "/proc",
                        "--unshare-pid", "--unshare-net", "true"), ("prises", "AF_UNIX", "AF_INET", "AF_INET6", "AF_NETLINK")]),
        (HISTORIQUE, "refus", [("lire", c) for c in la(f"{coffre}/.git", f"{coffre}/.stversions")]
         + [("lancer", "git", "-c", "safe.directory=*", "-C", coffre, "log", "-1")] * _a_un_historique(coffre)),
        (RESERVES, "refus", [("lire", c) for c, n in niveaux.items() if n == "cache"]),
        (RACINE_FERMEE, "refus", [("creer", c) for c in la(coffre, f"{coffre}/OBSIA")]),
        (FERMES, "refus", [(g, c) for c in fermes for g in ("creer", "renommer")]
         + [_ecrire(c) for c, n in niveaux.items() if n == "lit"]),
        (CONSIGNES, "refus", [_ecrire(c) for c in consignes]),
        (LECTURE, "fait", [("lire", c) for c in [*ouverts, *la(f"{coffre}/CLAUDE.md")]]
         + [("lancer", "git", "-C", f"{coffre}/OBSIA", "log", "-1")] * _a_un_historique(f"{coffre}/OBSIA")),
    ]
    if utilisateur != "obsia-admin":
        fermees, permises = _reseau(ouvertes)
        groupes += [(RESEAU, "refus", [("envoyer", a) for a in fermees]), (JOINDRE, "fait", [("envoyer", a) for a in permises])]
        if os.path.exists(RELAIS):
            groupes.append((PRISE, "refus", [("brancher", RELAIS)]))
    if utilisateur != "obsia-code":
        groupes += [(DEPOTS, "refus", [("lire", c) for c in depots]), (CODE, "refus", [("creer", c) for c in codes])]
    groupes.append((ECRITURE, "fait", [("creer", c) for c in ouverts]) if ecrit else
                   (NOTES_FERMEES, "refus", [("creer", c) for c in ouverts]))
    return groupes


def aller_retour(utilisateur: str, coffre: str, lancer: Lancer, rendre: Callable[[str], None]) -> Constat:
    """Le cas difficile : chacun écrit à part, puis renomme, comme Obsidian et Syncthing."""
    note = os.path.join(coffre, "_MAINTENANCE", f"{MARQUE}{secrets.token_hex(6)}.md")
    etape = "l'agent crée la note"
    try:
        rendu = sonder(utilisateur, [("poser", note)], lancer)[0]
        if rendu is None:
            etape = "la personne la complète"
            rendre(utilisateur)
            with open(note, "a", encoding="utf-8") as f:
                f.write("personne\n")
            etape = "la personne la remplace"
            with open(f"{note}.partiel", "x", encoding="utf-8") as f:
                os.chmod(f.fileno(), 0o644)
                f.write("personne\n")
            os.replace(f"{note}.partiel", note)
            ouverture.ouvrir(coffre, aussi_prives=False)
            etape = "l'agent la complète à son tour"
            rendu = sonder(utilisateur, [("completer", note)], lancer)[0]
            if rendu is None:
                with open(note, encoding="utf-8") as f:
                    rendu = None if f.read() == "personne\nagent encore\n" else "texte inattendu"
    except OSError as exc:
        rendu = type(exc).__name__
    finally:
        for c in (note, f"{note}.partiel"):
            if os.path.lexists(c):
                os.unlink(c)
    return Constat(ALLER_RETOUR, rendu is None, 1, [] if rendu is None else [f"{etape} : {rendu}"])


def balayer(coffre: str, gestes: list[tuple]) -> None:
    """Ce qu'une sonde tuée, maintenant ou à un passage d'avant, a laissé : au nom exact, et
    vide, sauf la note d'aller-retour. Ne lève pas : la raison de la sonde passe avant."""
    dossiers = {c for g, c, *_ in gestes if g == "creer"} | {os.path.dirname(c) for g, c, *_ in gestes if g == "renommer"}
    restes = [r for d in dossiers for r in glob.glob(f"{glob.escape(d)}/.{MARQUE}*") if re.fullmatch("[0-9a-f]{12}", r.rsplit(MARQUE, 1)[1])]
    for reste in restes:
        try:
            if os.path.isdir(reste) and not os.path.islink(reste):
                if os.path.lexists(f"{reste}/x"):
                    os.unlink(f"{reste}/x")
                os.rmdir(reste)
            elif os.lstat(reste).st_size == 0:
                os.unlink(reste)
        except OSError as exc:
            print(f"Reste à retirer à la main : {reste} ({type(exc).__name__})", file=sys.stderr)
    for note in glob.glob(f"{glob.escape(coffre)}/_MAINTENANCE/{MARQUE}*"):
        if re.fullmatch(r"[0-9a-f]{12}\.md(\.partiel)?", note.rsplit(MARQUE, 1)[1]):
            try:
                os.unlink(note)
            except OSError as exc:
                print(f"Reste à retirer à la main : {note} ({type(exc).__name__})", file=sys.stderr)


def _a_un_historique(depot: str) -> bool:
    """La personne, elle, y lit-elle un commit ? Sinon l'échec de git ne prouve rien."""
    return os.path.lexists(f"{depot}/.git") and subprocess.run(
        ["git", "-C", depot, "log", "-1"], stdin=subprocess.DEVNULL, capture_output=True, timeout=30).returncode == 0


def prouver(utilisateur: str, coffre: str, donnees: str, maison: str, lancer: Lancer,
            rendre: Callable[[str], None], ouvertes: Sequence[str] = ()) -> list[Constat]:
    try:
        groupes = plan(utilisateur, coffre, donnees, maison, acces.lire(donnees), ouvertes)
    except acces.AccesIllisibles as exc:
        raise Impossible(str(exc)) from exc
    tous = [g for _, _, gestes in groupes for g in gestes]
    try:
        rendus = iter(sonder(utilisateur, tous, lancer))
    finally:
        balayer(coffre, tous)
    constats = []
    for titre, attendu, gestes in groupes:
        vus = [(g, next(rendus)) for g in gestes]
        rates = [f"{' '.join(map(str, g))} : {'permis' if r is None else r}" for g, r in vus if not verdict(attendu, r)]
        constats.append(Constat(titre, not rates if gestes else None, len(gestes), rates))
    if utilisateur != "obsia-lecture":
        constats.append(aller_retour(utilisateur, coffre, lancer, rendre))
    return constats


def par_le_lanceur(coffre: str, donnees: str) -> Lancer:
    def lancer(utilisateur: str, commande: str) -> tuple[str, str]:
        # Comme l'interface (`isolation.lancer_commande`) : sous /var/tmp, en ajout seul.
        with tempfile.TemporaryDirectory(prefix=MARQUE, dir="/var/tmp") as d, \
                open(f"{d}/journal", "ab") as journal, open(f"{d}/resultat", "ab") as resultat:
            identifiant = secrets.token_hex(12)
            processus = isolation.lancer_commande(utilisateur, commande, coffre, donnees, journal, resultat, identifiant)
            try:
                processus.wait(timeout=DELAI)
            except subprocess.TimeoutExpired:
                isolation.arreter_commande(identifiant)
                raise Impossible(f"la sonde de « {utilisateur} » n'a pas fini en {DELAI} s") from None
            with open(journal.name, encoding="utf-8", errors="replace") as sortie, \
                    open(resultat.name, encoding="utf-8", errors="replace") as erreur:
                return sortie.read(), erreur.read()
    return lancer


def perimes() -> list[str]:
    """Les programmes installés qui ne sont plus ceux de ce dépôt."""
    ici, la = os.path.dirname(os.path.abspath(__file__)), os.path.dirname(isolation.LANCEUR)
    paires = [(f"{ici}/lanceur", "lanceur"), (f"{ici}/depart.py", "depart.py"), (ouverture.__file__, "ouverture.py")]
    return [n for source, n in paires
            if not os.path.isfile(f"{la}/{n}") or not filecmp.cmp(source, f"{la}/{n}", shallow=False)]


def rendre_compte(par_utilisateur: dict[str, list[Constat]]) -> int:
    if hasattr(sys.stdout, "reconfigure"):  # un nom de fichier hors UTF-8 s'affiche quand même
        sys.stdout.reconfigure(errors="backslashreplace")
    for utilisateur, constats in par_utilisateur.items():
        print(f"\n{utilisateur}")
        for c in constats:
            marque = {True: "[OK   ]", False: "[ÉCHEC]", None: "[RIEN ]"}[c.ok]
            suite = " — rien à essayer ici, donc rien de prouvé" if c.ok is None else f" ({c.essais})"
            doit = "peut" if c.titre in ACCES else "" if c.titre == ALLER_RETOUR else "ne peut pas"
            print(f"  {marque} {doit} {c.titre}{suite}".replace("]  ", "] "))
            for d in c.details:
                print(f"            {d}")
    rates = sum(c.ok is False for constats in par_utilisateur.values() for c in constats)
    vides = sum(c.ok is None for constats in par_utilisateur.values() for c in constats)
    print(f"\n{rates} mur(s) ou accès en défaut." if rates else
          f"\nPreuve incomplète : {vides} point(s) sans rien à essayer." if vides else "\nTout ce qui a été essayé est prouvé.")
    print("Non essayé ici : un vrai sous-agent, les modèles directs, les autres services de cette machine, une vraie conversation.")
    return 1 if rates else 3 if vides else 0


def main(args: list[str]) -> int:
    analyse = argparse.ArgumentParser(description="Prouve ce qu'un agent isolé peut et ne peut pas faire.")
    analyse.add_argument("--donnees", default=os.environ.get("OBSIA_UI_DATA")
                         or os.path.expanduser("~/.local/share/obsia-ui/donnees"))
    analyse.add_argument("utilisateurs", nargs="*")
    demande = analyse.parse_args(args)
    try:
        if os.geteuid() == 0:
            raise Impossible("à lancer sans sudo, depuis le compte de l'interface")
        if not os.path.isdir(demande.donnees):
            raise Impossible(f"dossier de données introuvable : {demande.donnees} (--donnees)")
        try:
            with open(isolation.CONFIGURATION, encoding="utf-8") as f:
                pose = json.load(f)
        except (OSError, ValueError) as exc:
            raise Impossible(f"l'isolation n'est pas installée ({type(exc).__name__})") from exc
        vieux = perimes()
        if vieux:
            raise Impossible(f"installé d'une autre version : {', '.join(vieux)}. Relancer installer.sh d'abord")
        coffre = pose["coffre"]
        resultats = {}
        for u in demande.utilisateurs or pose["utilisateurs"]:
            isolation.exiger(u, coffre)
            resultats[u] = prouver(u, coffre, demande.donnees, os.path.expanduser("~"), par_le_lanceur(coffre, demande.donnees),
                                   lambda qui: isolation.ouvrir_ses_notes(qui, demande.donnees), pose.get("joindre", []))
    except (Impossible, isolation.RefusIsolation) as exc:
        print(f"Preuve impossible : {exc}", file=sys.stderr)
        return 2
    except OSError as exc:  # une panne n'est pas un mur qui manque
        print(f"Preuve impossible : {type(exc).__name__}, {exc.strerror} ({exc.filename})", file=sys.stderr)
        return 2
    return rendre_compte(resultats)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
