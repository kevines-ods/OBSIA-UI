"""La garde mémoire du service (tranche 2 du chantier « mémoire du service »).

Le 2026-12-15 au soir, `obsia-ui.service` a pris 12,7 Go : rien ne le bornait,
et rien ne disait d'où ils venaient. Deux choses vivent ici :

- le **relevé** : à chaque passage (une minute par défaut), une ligne JSON dans
  `<données>/memoire/releve-<jour>.jsonl` — la mémoire de travail du cgroup
  du service (`memory.current` moins le cache inactif), son anonyme et son
  cache, la mémoire disponible de la machine, chaque session gardée (mémoire de son
  arbre de processus) et les plus gros processus du service hors session.
  Les fichiers de plus de `jours` jours sont purgés ;
- la **garde** : au-delà du seuil, les sessions inactives se ferment (une
  fermeture subie : le fil sera repris au tour suivant) ; s'il ne reste rien
  à fermer, la réserve refuse toute session neuve (`MemoireSaturee`) jusqu'à
  ce que le service redescende sous 90 % du seuil. Le téléphone est prévenu
  au franchissement, puis au passage au refus. Seuil 0 ou processus hors du
  cgroup d'`obsia-ui.service` : la garde n'agit pas, le relevé continue.

Tout se lit dans `/proc` et dans le cgroup v2 du service : sans eux (Windows,
cgroup v1), le relevé écrit `null` et la garde ne refuse jamais. Derrière elle,
l'unité systemd borne encore (`MemoryHigh`, `MemoryMax`, `lancer-obsia-ui.sh`).
"""

from __future__ import annotations

import datetime
import json
import math
import os
import sys
import threading
from typing import Callable

from .providers.base import FournisseurInjoignable

#: Seuil de la garde, en Mo (`OBSIA_UI_GARDE_MEMOIRE_MO`) : sous le `MemoryHigh`
#: de l'unité (6 Go), pour que l'interface agisse avant que systemd ne freine.
#: 0 coupe la garde ; le relevé continue.
SEUIL_DEFAUT_MO = 5 * 1024
#: L'unité dont la garde mesure le cgroup (`NOM_UNITE` de `lancer-obsia-ui.sh`).
UNITE = "obsia-ui.service"
#: Un passage par minute (`OBSIA_UI_RELEVE_PAS`, en secondes).
PAS_DEFAUT = 60.0
#: Les relevés gardés, en jours.
JOURS_DEFAUT = 7
#: Le refus tombe sous ce ratio du seuil : pas de battement autour de la ligne.
RATIO_RETOUR = 0.9
#: Les processus hors session nommés dans une ligne.
AUTRES_MAX = 8

MO = 1024 * 1024


class MemoireSaturee(FournisseurInjoignable):
    """Une session neuve refusée : le service est au-delà de son seuil et n'a
    plus de session inactive à fermer. Le tour finit en erreur lisible."""


def _lire(chemin: str) -> str | None:
    try:
        with open(chemin, encoding="utf-8") as f:
            return f.read()
    except OSError:
        return None


def _dossier_cgroup(racine: str) -> str | None:
    texte = _lire(os.path.join(racine, "proc", "self", "cgroup"))
    for ligne in (texte or "").splitlines():
        if ligne.startswith("0::"):
            return os.path.join(racine, "sys", "fs", "cgroup", ligne[3:].strip().lstrip("/"))
    return None


def _stat_du_cgroup(dossier: str) -> dict[str, int]:
    stat = {}
    for ligne in (_lire(os.path.join(dossier, "memory.stat")) or "").splitlines():
        mots = ligne.split()
        if len(mots) == 2 and mots[1].isdigit():
            stat[mots[0]] = int(mots[1])
    return stat


def memoire_du_cgroup(racine: str = "/") -> dict | None:
    """`{"travail", "anon", "file"}` du cgroup du service, en octets ; None si
    illisible. Le cache de pages compte dans `memory.current`, et fermer une
    session ne le rend pas (relecture #344) : la garde juge sur la mémoire de
    travail, `memory.current` moins `inactive_file`. Sans `memory.stat`,
    `memory.current` tel quel, `anon` et `file` à None."""
    dossier = _dossier_cgroup(racine)
    texte = _lire(os.path.join(dossier, "memory.current")) if dossier else None
    try:
        courant = int(texte.strip()) if texte else None
    except ValueError:
        courant = None
    if courant is None:
        return None
    stat = _stat_du_cgroup(dossier)
    return {"travail": max(courant - stat.get("inactive_file", 0), 0),
            "anon": stat.get("anon"), "file": stat.get("file")}


def memoire_du_service(racine: str = "/") -> int | None:
    """La mémoire de travail du cgroup du service, en octets ; None si illisible."""
    lue = memoire_du_cgroup(racine)
    return lue["travail"] if lue else None


def _cgroup_du_service(racine: str, unite: str) -> bool:
    """Vrai si le processus vit dans le cgroup de l'unité : lancé à la main ou
    sous un autre superviseur, il mesurerait autre chose que le service."""
    dossier = _dossier_cgroup(racine)
    return bool(dossier) and os.path.basename(dossier.rstrip("/")) == unite


def memoire_disponible(racine: str = "/") -> int | None:
    """`MemAvailable` de la machine, en octets ; None si illisible."""
    for ligne in (_lire(os.path.join(racine, "proc", "meminfo")) or "").splitlines():
        if ligne.startswith("MemAvailable:"):
            try:
                return int(ligne.split()[1]) * 1024
            except (IndexError, ValueError):
                return None
    return None


def _statut(pid: int, racine: str) -> tuple[str, int]:
    """(nom, RSS en octets) d'un processus ; ("", 0) s'il a disparu."""
    nom, rss = "", 0
    for ligne in (_lire(os.path.join(racine, "proc", str(pid), "status")) or "").splitlines():
        if ligne.startswith("Name:"):
            nom = ligne.split(":", 1)[1].strip()
        elif ligne.startswith("VmRSS:"):
            try:
                rss = int(ligne.split()[1]) * 1024
            except (IndexError, ValueError):
                rss = 0
    return nom, rss


def _enfants(pid: int, racine: str) -> list[int]:
    dossier = os.path.join(racine, "proc", str(pid), "task")
    try:
        taches = os.listdir(dossier)
    except OSError:
        return []
    enfants = []
    for tache in taches:
        for mot in (_lire(os.path.join(dossier, tache, "children")) or "").split():
            if mot.isdigit():
                enfants.append(int(mot))
    return enfants


def _arbre(pid: int, racine: str) -> list[int]:
    vus, a_voir = [], [pid]
    while a_voir:
        courant = a_voir.pop()
        if courant in vus:
            continue
        vus.append(courant)
        a_voir.extend(_enfants(courant, racine))
    return vus


def memoire_de_l_arbre(pid: int, racine: str = "/") -> int:
    """La RSS d'un processus et de tous ses descendants, en octets."""
    if not pid:
        return 0
    return sum(_statut(p, racine)[1] for p in _arbre(pid, racine))


def _processus_du_service(racine: str) -> list[int]:
    dossier = _dossier_cgroup(racine)
    texte = _lire(os.path.join(dossier, "cgroup.procs")) if dossier else None
    return [int(m) for m in (texte or "").split() if m.isdigit()]


def _go(octets_ou_mo: float) -> str:
    return f"{octets_ou_mo / 1024:.1f}".replace(".", ",") + " Go"


class Garde:
    def __init__(self, reserve, dossier_donnees: str, *, seuil_mo: int = SEUIL_DEFAUT_MO,
                 pas: float = PAS_DEFAUT, jours: int = JOURS_DEFAUT,
                 prevenir: Callable[[str], None] | None = None, racine: str = "/",
                 horloge: Callable[[], datetime.datetime] = datetime.datetime.now,
                 unite: str = UNITE):
        self.reserve = reserve
        self.dossier = os.path.join(dossier_donnees, "memoire")
        self.seuil_mo = seuil_mo
        # Un pas nul, négatif ou non fini ferait tourner le fil à vide
        # (`Event.wait` ne bloque pas) et remplirait le disque (relecture #344).
        self.pas = pas if math.isfinite(pas) and pas > 0 else PAS_DEFAUT
        self.unite = unite
        self.jours = jours
        self.prevenir = prevenir
        self.racine = racine
        self.horloge = horloge
        self._saturee = False
        self._au_dessus = False
        self._service_mo: int | None = None
        self._verrou = threading.Lock()
        self._fin = threading.Event()

    def saturee(self) -> bool:
        with self._verrou:
            return self._saturee

    def message_de_refus(self) -> str:
        with self._verrou:
            service = self._service_mo
        utilise = f"{_go(service)} utilisés, " if service is not None else ""
        return (f"L'interface manque de mémoire ({utilise}seuil {_go(self.seuil_mo)}) : aucune nouvelle "
                "session d'agent ne s'ouvre pour l'instant. Attendez la fin d'un tour en cours, ou "
                "supprimez une conversation dont vous n'avez plus besoin, puis renvoyez le message.")

    def passer(self) -> dict:
        """Un passage : relever, garder, écrire la ligne. Rend la ligne."""
        maintenant = self.horloge()
        lue = memoire_du_cgroup(self.racine)
        service_mo = lue["travail"] // MO if lue else None
        dispo = memoire_disponible(self.racine)
        # Seuil 0 : garde coupée ; hors du cgroup de l'unité, elle mesurerait
        # autre chose que le service. Le relevé, lui, continue.
        active = self.seuil_mo > 0 and _cgroup_du_service(self.racine, self.unite)
        fermees: list[str] = []
        alerte = ""
        if active and service_mo is not None and service_mo > self.seuil_mo:
            fermees = self.reserve.fermer_inactives(
                f"la mémoire de l'interface dépassait {_go(self.seuil_mo)}")
            with self._verrou:
                # Une fermeture vient d'avoir lieu : on mesure au passage suivant.
                devient_saturee = not fermees and not self._saturee
                if not fermees:
                    self._saturee = True
                if not self._au_dessus:
                    self._au_dessus = True
                    alerte = (f"Mémoire de l'interface : {_go(service_mo)} (seuil {_go(self.seuil_mo)}). "
                              f"{len(fermees)} session(s) inactive(s) fermée(s)"
                              + ("." if fermees else " ; les sessions neuves sont refusées."))
                elif devient_saturee:
                    # Le passage au refus est l'état grave : il se dit aussi.
                    alerte = (f"Mémoire de l'interface : {_go(service_mo)} (seuil {_go(self.seuil_mo)}), "
                              "plus de session inactive à fermer : les sessions neuves sont refusées.")
        elif not active or (service_mo is not None and service_mo < self.seuil_mo * RATIO_RETOUR):
            # Une lecture ratée (None) garde l'état : elle ne lève pas le refus.
            with self._verrou:
                self._saturee = False
                self._au_dessus = False
        with self._verrou:
            self._service_mo = service_mo
            saturee = self._saturee

        sessions, dans_une_session = [], set()
        for s in self.reserve.sessions():
            arbre = _arbre(s["pid"], self.racine) if s["pid"] else []
            dans_une_session.update(arbre)
            sessions.append({
                "id": s["id"][:8], "pid": s["pid"],
                "mo": sum(_statut(p, self.racine)[1] for p in arbre) // MO,
                "occupee": s["occupee"], "inactif_s": s["inactif_s"],
            })
        autres = []
        for pid in _processus_du_service(self.racine):
            if pid in dans_une_session:
                continue
            nom, rss = _statut(pid, self.racine)
            if nom:
                autres.append({"pid": pid, "nom": nom, "mo": rss // MO})
        autres.sort(key=lambda a: a["mo"], reverse=True)

        ligne = {
            "t": maintenant.isoformat(timespec="seconds"),
            "service_mo": service_mo,
            "anon_mo": lue["anon"] // MO if lue and lue["anon"] is not None else None,
            "file_mo": lue["file"] // MO if lue and lue["file"] is not None else None,
            "dispo_mo": dispo // MO if dispo is not None else None,
            "seuil_mo": self.seuil_mo,
            "garde": active,
            "saturee": saturee,
            "sessions": sessions,
            "autres": autres[:AUTRES_MAX],
        }
        if fermees:
            ligne["fermees"] = [f[:8] for f in fermees]
        self._ecrire(maintenant, ligne)
        if alerte and self.prevenir is not None:
            try:
                self.prevenir(alerte)
            except Exception:  # noqa: BLE001 — une alerte ratée ne casse pas la garde
                print("garde mémoire : le téléphone n'a pas pu être prévenu.", file=sys.stderr)
        return ligne

    def _ecrire(self, maintenant: datetime.datetime, ligne: dict) -> None:
        try:
            os.makedirs(self.dossier, exist_ok=True)
            with open(os.path.join(self.dossier, f"releve-{maintenant:%Y-%m-%d}.jsonl"), "a",
                      encoding="utf-8") as f:
                f.write(json.dumps(ligne, ensure_ascii=False) + "\n")
        except OSError as exc:
            print(f"garde mémoire : relevé non écrit ({exc.strerror}).", file=sys.stderr)
        # La purge à part, fichier par fichier : disque plein, c'est là qu'elle
        # sert (relecture #344).
        limite = (maintenant - datetime.timedelta(days=self.jours)).strftime("%Y-%m-%d")
        try:
            noms = os.listdir(self.dossier)
        except OSError:
            return
        for nom in noms:
            if nom.startswith("releve-") and nom.endswith(".jsonl") and nom[7:17] < limite:
                try:
                    os.remove(os.path.join(self.dossier, nom))
                except OSError as exc:
                    print(f"garde mémoire : relevé {nom} non purgé ({exc.strerror}).", file=sys.stderr)

    def demarrer(self) -> None:
        threading.Thread(target=self._veiller, name="garde-memoire", daemon=True).start()

    def arreter(self) -> None:
        self._fin.set()

    def _veiller(self) -> None:
        while True:
            try:
                self.passer()
            except Exception as exc:  # noqa: BLE001 — le fil ne meurt pas en silence
                print(f"garde mémoire : passage manqué ({type(exc).__name__}).", file=sys.stderr)
            if self._fin.wait(self.pas):
                return
