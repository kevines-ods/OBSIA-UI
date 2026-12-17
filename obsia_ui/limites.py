"""Quotas et relais, R2 (US-97) : la limite d'un fournisseur, lue dans
l'erreur du tour.

Seul le format de claude est reconnu, tel que relevé le 2026-12-16 :
« You've hit your session limit · resets 10:50pm (Europe/Paris) ». La limite
est un objet `{fournisseur, reprise, heure, texte}` : `reprise` l'instant ISO
avec son décalage, `heure` ce que la page affiche, `texte` la phrase brute.
Une heure qu'on ne sait pas lire reste absente (`None`) — elle ne s'invente
jamais, et la phrase brute dit le reste.
"""

from __future__ import annotations

import re
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

#: La phrase brute gardée sur le tour : assez pour la relire, jamais tout un
#: message de plusieurs centaines de kilo-octets.
TEXTE_MAX = 300

#: Les fournisseurs dont on sait lire la limite — claude seul (décision Q5 du
#: 2026-12-16) ; les autres attendent une capture réelle.
_PHRASE = {"claude": re.compile(r"You've hit your [^·\n]{0,60}?limit")}
#: La suite de la phrase : bornée, ancrée, sans retour en arrière coûteux.
_REPRISE = re.compile(r"\s*·\s*resets\s+(\d{1,2})(?::(\d{2}))?\s*(am|pm)\s*\(([^()\s]{1,64})\)", re.IGNORECASE)
_SUITE = 120


def cle_fournisseur(fournisseur: str, modele: str) -> str:
    """La clé sous laquelle on lit la limite : l'outil pour un pont ACP (le
    « modèle » d'une session ACP est l'agent en ligne de commande), le
    fournisseur sinon."""
    return modele if fournisseur == "acp" else fournisseur


def lire_limite(erreur: str | None, fournisseur: str, moment: float,
                fuseau_serveur: str | None = None) -> dict | None:
    """La limite que porte `erreur`, ou `None` si ce n'en est pas une.

    `moment` est l'instant de l'erreur : l'heure lue est la prochaine à venir
    après lui, le lendemain si elle est déjà passée (« resets 1am » lu à
    21 h). `fuseau_serveur` nomme le fuseau du serveur (celui de la machine
    sans lui) ; un décalage autre que le sien se nomme dans `heure`.
    """
    motif = _PHRASE.get(fournisseur)
    if not motif or not erreur:
        return None
    trouve = motif.search(erreur)
    if not trouve:
        return None
    suite = erreur[trouve.end():trouve.end() + _SUITE]
    reprise = _REPRISE.match(suite)
    fin = trouve.end() + (reprise.end() if reprise else len(suite.split("\n", 1)[0]))
    limite = {"fournisseur": fournisseur, "reprise": None, "heure": None,
              "texte": erreur[trouve.start():fin].strip()[:TEXTE_MAX]}
    if not reprise:
        return limite
    heures, minutes, demi, nom_fuseau = reprise.groups()
    h, m = int(heures), int(minutes or 0)
    if not 1 <= h <= 12 or m > 59:
        return limite
    h = h % 12 + (12 if demi.lower() == "pm" else 0)
    try:
        fuseau = ZoneInfo(nom_fuseau)
    except (ZoneInfoNotFoundError, ValueError, OSError):
        return limite
    depart = datetime.fromtimestamp(moment, fuseau)
    instant = depart.replace(hour=h, minute=m, second=0, microsecond=0)
    if instant <= depart:
        instant += timedelta(days=1)
    heure = instant.strftime("%H:%M")
    if instant.date() != depart.date():
        heure += instant.strftime(" le %d/%m")
    # Par le décalage, jamais par le nom : Europe/Berlin et Europe/Paris
    # disent la même heure (relecture du contradicteur).
    serveur = instant.astimezone(ZoneInfo(fuseau_serveur)) if fuseau_serveur else instant.astimezone()
    if instant.utcoffset() != serveur.utcoffset():
        heure += f" ({nom_fuseau})"
    limite.update(reprise=instant.isoformat(), heure=heure)
    return limite
