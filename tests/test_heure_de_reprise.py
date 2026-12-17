"""Quotas et relais, tranche R2 (US-97) — l'heure de reprise.

La limite de claude est lue dans le message d'erreur du tour : un objet
`{fournisseur, reprise, heure, texte}`, posé sur le tour et gardé sur le
disque. Les messages réels relevés le 2026-12-16 donnent leur heure ; un
message inconnu, tronqué ou d'un autre fournisseur ne porte aucune heure —
elle ne s'invente jamais.

Usage : python3 tests/test_heure_de_reprise.py
"""

import os
import shutil
import sys
import tempfile
from dataclasses import asdict
from datetime import datetime
from zoneinfo import ZoneInfo

RACINE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, RACINE)

from obsia_ui import limites  # noqa: E402
from obsia_ui.session import MagasinDeSessions, Session  # noqa: E402

ECHECS = []
PARIS = ZoneInfo("Europe/Paris")
#: Les messages réels, tels que l'erreur du tour les a gardés (le pont ajoute
#: sa sortie d'erreur à la suite).
REEL_1 = ("L'agent « claude » n'a pas tenu le tour : Internal error: You've hit your session limit · "
          "resets 10:50pm (Europe/Paris) Ce que son pont a écrit sur sa sortie d'erreur : [authStatus] "
          "session account carries no identity signal")
REEL_2 = ("L'agent « claude » n'a pas tenu le tour : Internal error: You've hit your session limit · "
          "resets 8:50pm (Europe/Paris) Ce que son pont a écrit sur sa sortie d'erreur : Unexpected case: {}")
REEL_SEUL = "You've hit your session limit · resets 10:50pm (Europe/Paris)"


def verifier(nom, condition, detail=""):
    marque = "OK " if condition else "ÉCHEC"
    print(f"[{marque}] {nom}" + (f" — {detail}" if detail and not condition else ""))
    if not condition:
        ECHECS.append(nom)


def moment(texte):
    return datetime.fromisoformat(texte).replace(tzinfo=PARIS).timestamp()


def main():
    # L1 — les messages réels donnent leur heure, le jour même.
    l = limites.lire_limite(REEL_1, "claude", moment("2026-12-16T18:12:00"), "Europe/Paris")
    verifier("L1 message réel 10:50pm → 22:50 le jour même",
             l and l["reprise"] == "2026-12-16T22:50:00+01:00" and l["heure"] == "22:50"
             and l["fournisseur"] == "claude" and "resets 10:50pm" in l["texte"], f"{l}")
    l = limites.lire_limite(REEL_2, "claude", moment("2026-12-15T17:03:00"), "Europe/Paris")
    verifier("L1b message réel 8:50pm → 20:50", l and l["heure"] == "20:50"
             and l["reprise"] == "2026-12-15T20:50:00+01:00", f"{l}")
    l = limites.lire_limite(REEL_SEUL, "claude", moment("2026-12-16T18:12:00"), "Europe/Paris")
    verifier("L1c la phrase seule, sans le cadre du pont", l and l["heure"] == "22:50", f"{l}")
    verifier("L1d le texte brut ne garde que la phrase de la limite",
             l and l["texte"] == REEL_SEUL, f"{l}")

    # L2 — l'heure du lendemain : « resets 1am » lu après 21 h.
    l = limites.lire_limite("You've hit your session limit · resets 1am (Europe/Paris)", "claude",
                            moment("2026-12-16T21:40:00"), "Europe/Paris")
    verifier("L2 « resets 1am » à 21:40 → le lendemain, dit comme tel",
             l and l["reprise"] == "2026-12-17T01:00:00+01:00" and l["heure"] == "01:00 le 17/12", f"{l}")
    l = limites.lire_limite("You've hit your session limit · resets 12pm (Europe/Paris)", "claude",
                            moment("2026-12-16T09:00:00"), "Europe/Paris")
    verifier("L2b 12pm = midi, 12am = minuit", l and l["heure"] == "12:00", f"{l}")
    l = limites.lire_limite("You've hit your session limit · resets 12am (Europe/Paris)", "claude",
                            moment("2026-12-16T21:00:00"), "Europe/Paris")
    verifier("L2c 12am à 21:00 → 00:00 le lendemain", l and l["heure"] == "00:00 le 17/12", f"{l}")

    # L3 — un fuseau autre que celui du serveur se nomme ; un fuseau inconnu ne donne rien.
    l = limites.lire_limite("You've hit your session limit · resets 7am (Asia/Tokyo)", "claude",
                            moment("2026-12-16T18:00:00"), "Europe/Paris")
    verifier("L3 fuseau étranger : l'heure dans ce fuseau, nommé",
             l and l["reprise"] == "2026-12-17T07:00:00+09:00" and l["heure"] == "07:00 (Asia/Tokyo)", f"{l}")
    l = limites.lire_limite("You've hit your session limit · resets 10:50pm (Europe/Berlin)", "claude",
                            moment("2026-12-16T18:00:00"), "Europe/Paris")
    verifier("L3d autre nom, même décalage que le serveur : rien à nommer",
             l and l["heure"] == "22:50", f"{l}")
    l = limites.lire_limite("You've hit your session limit · resets 7am (Mars/Olympus)", "claude",
                            moment("2026-12-16T18:00:00"), "Europe/Paris")
    verifier("L3b fuseau inconnu → limite reconnue, aucune heure",
             l and l["reprise"] is None and l["heure"] is None and "Mars/Olympus" in l["texte"], f"{l}")
    l = limites.lire_limite("You've hit your session limit · resets 7am", "claude",
                            moment("2026-12-16T18:00:00"), "Europe/Paris")
    verifier("L3c fuseau absent → aucune heure", l and l["reprise"] is None and l["heure"] is None, f"{l}")

    # L4 — inconnu, tronqué, autre fournisseur : aucune heure inventée.
    l = limites.lire_limite("You've hit your session limit · resets", "claude",
                            moment("2026-12-16T18:00:00"), "Europe/Paris")
    verifier("L4 message tronqué → limite sans heure", l and l["heure"] is None and l["reprise"] is None, f"{l}")
    l = limites.lire_limite("You've hit your session limit · resets Dec 18, 3pm (Europe/Paris)", "claude",
                            moment("2026-12-16T18:00:00"), "Europe/Paris")
    verifier("L4b format inconnu (une date) → aucune heure", l and l["heure"] is None, f"{l}")
    l = limites.lire_limite("You've hit your session limit · resets 25:70pm (Europe/Paris)", "claude",
                            moment("2026-12-16T18:00:00"), "Europe/Paris")
    verifier("L4c heure impossible → aucune heure", l and l["heure"] is None, f"{l}")
    verifier("L4d erreur ordinaire → pas de limite",
             limites.lire_limite("L'agent « claude » n'a pas tenu le tour : connexion refusée", "claude",
                                 moment("2026-12-16T18:00:00"), "Europe/Paris") is None)
    verifier("L4e même phrase chez un autre fournisseur → pas de limite",
             limites.lire_limite(REEL_1, "opencode", moment("2026-12-16T18:00:00"), "Europe/Paris") is None)
    verifier("L4f erreur vide → pas de limite",
             limites.lire_limite("", "claude", moment("2026-12-16T18:00:00"), "Europe/Paris") is None)

    # L5 — un message très long : lu sans peine, texte brut borné.
    long_ = "x" * 400_000 + " You've hit your session limit · resets 10:50pm (Europe/Paris) " + "y" * 400_000
    l = limites.lire_limite(long_, "claude", moment("2026-12-16T18:12:00"), "Europe/Paris")
    verifier("L5 message très long : l'heure est lue, le texte brut reste court",
             l and l["heure"] == "22:50" and len(l["texte"]) <= limites.TEXTE_MAX, f"{l and len(l['texte'])}")
    piege = "You've hit your " + "session " * 50_000 + "limit"
    l = limites.lire_limite(piege, "claude", moment("2026-12-16T18:12:00"), "Europe/Paris")
    verifier("L5b message forgé très long : limite sans heure, texte borné",
             l is None or (l["heure"] is None and len(l["texte"]) <= limites.TEXTE_MAX), f"{l and len(l['texte'])}")

    # M — le magasin pose la limite sur le tour qui se termine en erreur, et la garde.
    donnees = tempfile.mkdtemp(prefix="obsia-heure-reprise-")
    try:
        magasin = MagasinDeSessions(donnees)
        s = magasin.creer(agent="batisseur", fournisseur="acp", modele="claude")
        tour = magasin.demarrer_tour(s, "Une demande.")
        magasin.terminer_tour(s, tour, erreur=REEL_1)
        verifier("M1 tour claude en erreur de limite → `limite` posée",
                 isinstance(tour.limite, dict) and tour.limite.get("fournisseur") == "claude"
                 and (tour.limite.get("heure") or "").startswith("22:50"), f"{tour.limite}")
        relu = MagasinDeSessions(donnees).obtenir(s.id)
        verifier("M2 la limite survit au disque", relu and relu.tours[-1].limite == tour.limite,
                 f"{relu and relu.tours[-1].limite}")
        tour2 = magasin.demarrer_tour(s, "Une autre.")
        magasin.terminer_tour(s, tour2, erreur="L'agent « claude » n'a pas tenu le tour : connexion refusée")
        verifier("M3 erreur ordinaire → aucune limite", tour2.limite is None, f"{tour2.limite}")
        tour3 = magasin.demarrer_tour(s, "Encore.")
        magasin.terminer_tour(s, tour3)
        verifier("M4 tour réussi → aucune limite", tour3.limite is None)
        autre = magasin.creer(agent="batisseur", fournisseur="acp", modele="opencode")
        tour4 = magasin.demarrer_tour(autre, "Ailleurs.")
        magasin.terminer_tour(autre, tour4, erreur=REEL_1)
        verifier("M5 même message sous opencode → aucune limite", tour4.limite is None, f"{tour4.limite}")
        # Relecture du contradicteur : le tour délégué tourne sur son propre
        # fournisseur, pas sur celui de la session.
        tour5 = magasin.demarrer_tour(s, "Délégué.", agent="assistant")
        magasin.terminer_tour(s, tour5, erreur=REEL_1, outil="opencode")
        verifier("M7 tour délégué à opencode dans une session claude → aucune limite",
                 tour5.limite is None, f"{tour5.limite}")
        tour6 = magasin.demarrer_tour(autre, "Délégué à claude.", agent="assistant")
        magasin.terminer_tour(autre, tour6, erreur=REEL_1, outil="claude")
        verifier("M8 tour délégué à claude dans une session opencode → limite lue",
                 isinstance(tour6.limite, dict) and tour6.limite.get("fournisseur") == "claude", f"{tour6.limite}")
        verifier("M9 la clé d'un fournisseur : le pont ACP par son outil, le reste tel quel",
                 limites.cle_fournisseur("acp", "claude") == "claude"
                 and limites.cle_fournisseur("openai_compat", "modele-a") == "openai_compat")
        # Une lecture qui casse ne retient jamais le tour « en vol ».
        vraie = limites.lire_limite
        limites.lire_limite = lambda *a, **k: (_ for _ in ()).throw(OSError("lecture cassée"))
        try:
            tour7 = magasin.demarrer_tour(s, "Casse.")
            magasin.terminer_tour(s, tour7, erreur=REEL_1)
        finally:
            limites.lire_limite = vraie
        verifier("M10 une lecture de limite qui lève : tour terminé, plus en vol, limite absente",
                 tour7.termine and tour7.limite is None and not magasin.tour_en_cours(s.id), f"{tour7.limite}")
        ancien = Session.depuis_dict({**s.vers_dict(), "tours": [
            {k: v for k, v in asdict(t).items() if k != "limite"} for t in s.tours]})
        verifier("M6 un document d'avant R2 (sans `limite`) se relit", ancien.tours[0].limite is None)
    finally:
        shutil.rmtree(donnees, ignore_errors=True)


if __name__ == "__main__":
    main()
    print(f"\n{len(ECHECS)} échec(s)" + (" :\n  - " + "\n  - ".join(ECHECS) if ECHECS else "."))
    sys.exit(1 if ECHECS else 0)
