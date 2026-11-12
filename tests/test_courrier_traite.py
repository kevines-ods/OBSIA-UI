#!/usr/bin/env python3
"""T3b — le geste « Traiter » : `traité:` daté et signé, puis l'archivage §7.4.

La loi est l'annexe `contrat-courrier.md` (`traité: "2026-11-11 utilisateur"`) et
le §7.4 du contrat (aperçu, copie datée, exécution, consignation). Ce fichier
éprouve, et dit pourquoi chaque épreuve peut tomber :

  1. la marque : `traité:` reçoit **une** ligne, datée et signée de la personne,
     et le corps comme `lu:` restent identiques — l'écriture ne touche qu'un
     champ ;
  2. l'archivage §7.4 : le message **quitte** la boîte, arrive dans
     `0-MEMOIRES/courrier/` sous le même nom et les mêmes octets, avec son
     aperçu, sa copie datée et sa ligne de journal — et aucun temporaire ne
     reste ;
  3. les refus, un par un : nom absent ou chemin déguisé, nom déjà pris dans
     l'archive, secret reconnu, marque impossible, trace impossible, dépôt
     impossible, journal impossible — chacun avec son code, sa phrase, et son
     état du coffre (rien d'écrit, ou le message intact dans la boîte) ;
  4. la reprise : un message marqué resté dans la boîte se traite à nouveau,
     sans doubler la marque ;
  5. le filtre : un message traité n'est **plus jamais** injecté ;
  6. la route : `courrier-traite` est branchée, elle n'accepte que les noms
     qu'un tour de cette conversation a réellement reçus, et le second clic se
     refuse.

Usage : python3 tests/test_courrier_traite.py
"""

import datetime
import hashlib
import os
import sys
import tempfile
import threading
import types

RACINE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, RACINE)

from obsia_ui import courrier  # noqa: E402
from obsia_ui.gestionnaire import routage  # noqa: E402
from obsia_ui.gestionnaire.sessions import SessionsMixin  # noqa: E402
from obsia_ui.session import MagasinDeSessions, Reveils  # noqa: E402
from obsia_ui import sous_agents  # noqa: E402

ECHECS = []
JOUR = "2026-11-12"
QUAND = datetime.datetime(2026, 11, 12, 9, 30)

def verifier(nom, condition, detail=""):
    marque = "OK " if condition else "ÉCHEC"
    print(f"[{marque}] {nom}" + (f" — {detail}" if detail else ""))
    if not condition:
        ECHECS.append(nom)
    return condition

# --- le coffre de test ------------------------------------------------------

AGENT_MD = """---
name: {nom}
description: agent de test
read_only: false
---

Tu es l'agent de test « {nom} ».
"""

def coffre_de_test():
    racine = os.path.realpath(tempfile.mkdtemp(prefix="obsia-t3b-coffre-"))
    agents = os.path.join(racine, "OBSIA", "IA", "agents")
    os.makedirs(agents)
    for nom in ("assistant", "batisseur", "administrateur"):
        with open(os.path.join(agents, f"{nom}.md"), "w", encoding="utf-8") as f:
            f.write(AGENT_MD.format(nom=nom))
    os.makedirs(os.path.join(racine, "0-PROJETS", "obsia"))
    boite = os.path.join(racine, "_MAINTENANCE", "courrier")
    os.makedirs(boite)
    os.makedirs(os.path.join(racine, "0-MEMOIRES", "courrier"))
    with open(os.path.join(racine, "_MAINTENANCE", "journal.md"),
              "w", encoding="utf-8") as f:
        f.write("---\nschema: 1\ntype: maintenance\n---\n\n## Journal\n\n")
    return racine

def poser_message(coffre, nom, pour="assistant", projet="obsia", sujet="Essai",
                  corps="Le corps du message.", lu=None, traite=""):
    boite = os.path.join(coffre, "_MAINTENANCE", "courrier")
    os.makedirs(boite, exist_ok=True)
    tete = ["---", "kind: message", f"date: {JOUR}", "de: administrateur",
            f"pour: {pour}", f"projet: {projet}", f'sujet: "{sujet}"']
    if lu is None:
        tete.append("lu: []")
    else:
        tete.append("lu:")
        tete.extend(f"- {entree}" for entree in lu)
    tete.append(f'traité: "{traite}"' if traite else "traité:")
    tete.append("---")
    chemin = os.path.join(boite, nom)
    with open(chemin, "w", encoding="utf-8") as f:
        f.write("\n".join(tete) + "\n\n" + corps + "\n")
    return chemin

def lire(chemin):
    with open(chemin, encoding="utf-8") as f:
        return f.read()

def empreinte(chemin):
    with open(chemin, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()

def arbre(racine):
    etat = {}
    for dossier, _, fichiers in os.walk(racine):
        for nom in fichiers:
            chemin = os.path.join(dossier, nom)
            etat[os.path.relpath(chemin, racine)] = empreinte(chemin)
    return etat

def contenu_dossier(racine, *morceaux):
    dossier = os.path.join(racine, *morceaux)
    return sorted(os.listdir(dossier)) if os.path.isdir(dossier) else []

def journal(racine):
    return lire(os.path.join(racine, "_MAINTENANCE", "journal.md"))

def dossier_archive(racine):
    return os.path.join(racine, "0-MEMOIRES", "courrier")

def nouveau(prefixe="message"):
    """Un nom daté à l'heure, comme ceux que la boîte porte vraiment."""
    return f"{JOUR}-09h30-assistant-{prefixe}.md"

# --- 1. la marque -----------------------------------------------------------

def verifier_la_marque():
    racine = coffre_de_test()
    nom = nouveau("la-marque")
    chemin = poser_message(racine, nom, lu=["2026-11-12 assistant 0f1e-conversation"])
    avant = lire(chemin)
    refus, infos = courrier.traiter(racine, nom, QUAND)
    verifier("1. la marque est posée : aucun refus", refus is None, refus)
    if refus is not None:
        return
    archive = os.path.join(dossier_archive(racine), nom)
    verifier("1. le message a quitté la boîte",
             not os.path.exists(chemin) and os.path.exists(archive))
    texte = lire(archive)
    verifier("1. `traité:` porte la date et la signature de la personne",
             'traité: "2026-11-12 utilisateur"' in texte, texte.split("---")[1])
    verifier("1. la marque est une seule ligne, pas un bloc",
             sum(1 for ligne in texte.split("\n") if ligne.startswith("traité:")) == 1)
    verifier("1. le corps n'est pas touché",
             texte.endswith("Le corps du message.\n"), texte[-40:])
    verifier("1. `lu:` n'est pas touché",
             "- 2026-11-12 assistant 0f1e-conversation" in texte)
    verifier("1. la marque écrite est rendue à l'appelant",
             (infos or {}).get("marque") == "2026-11-12 utilisateur" and (infos or {}).get("nom") == nom,
             infos)
    verifier("1. seule la ligne `traité:` diffère de l'original",
             avant.replace('traité:', 'traité: "2026-11-12 utilisateur"') == texte)

# --- 2. l'archivage §7.4 ----------------------------------------------------

def verifier_l_archive():
    racine = coffre_de_test()
    nom = nouveau("l-archive")
    chemin = poser_message(racine, nom, corps="Un corps à retrouver.")
    avant = empreinte(chemin)
    refus, infos = courrier.traiter(racine, nom, QUAND)
    verifier("2. l'archivage passe : aucun refus", refus is None, refus)
    if refus is not None:
        return
    archive = os.path.join(dossier_archive(racine), nom)
    verifier("2. le fichier arrive dans l'archive, daté et sous le même nom",
             [os.path.basename(archive)] == [nom] and os.path.exists(archive))
    verifier("2. les octets arrivent entiers : le corps est là",
             lire(archive).endswith("Un corps à retrouver.\n"))
    verifier("2. l'original est bien parti de la boîte",
             contenu_dossier(racine, "_MAINTENANCE", "courrier") == [],
             contenu_dossier(racine, "_MAINTENANCE", "courrier"))
    apercus = contenu_dossier(racine, "_MAINTENANCE", "previews")
    verifier("2. l'aperçu est écrit, daté, et dit ce qui a été rangé",
             len(apercus) == 1 and apercus[0].startswith(JOUR)
             and nom.split(".")[0] in apercus[0], apercus)
    if apercus:
        contenu = lire(os.path.join(racine, "_MAINTENANCE", "previews", apercus[0]))
        verifier("2. l'aperçu montre le message et son emplacement d'arrivée",
                 "0-MEMOIRES/courrier" in contenu and "Un corps à retrouver." in contenu,
                 contenu[:200])
        verifier("2. l'aperçu dit qui a appliqué : l'interface, sur le geste de la personne",
                 "interface" in contenu and ("geste" in contenu or "personne" in contenu))
    copies = contenu_dossier(racine, "_MAINTENANCE", "copies")
    verifier("2. la copie datée est écrite", len(copies) == 1 and copies[0].startswith(JOUR), copies)
    if copies:
        copie = lire(os.path.join(racine, "_MAINTENANCE", "copies", copies[0]))
        verifier("2. la copie porte le message tel qu'il est arrivé",
                 copie == lire(archive), copie[:80])
    lignes = journal(racine)
    verifier("2. la ligne de journal consigne le rangement",
             lignes.count("- ") == 1 and nom in lignes and "0-MEMOIRES/courrier" in lignes,
             lignes[-160:])
    verifier("2. aucun temporaire ne reste dans la boîte ni dans l'archive",
             contenu_dossier(racine, "_MAINTENANCE", "courrier") == []
             and contenu_dossier(racine, "0-MEMOIRES", "courrier") == [nom],
             contenu_dossier(racine, "0-MEMOIRES", "courrier"))
    verifier("2. l'empreinte d'arrivée n'est pas celle d'avant la marque",
             empreinte(archive) != avant)

# --- 3. les refus -----------------------------------------------------------

def _cas_de_refus():
    """(code attendu, préparation, attente sur l'état après le refus)."""

    def deja_dans_l_archive(racine):
        nom = nouveau("deja-la")
        poser_message(racine, nom)
        with open(os.path.join(dossier_archive(racine), nom), "w", encoding="utf-8") as f:
            f.write("---\nkind: message\n---\n\ndéjà rangé.\n")
        return nom

    def avec_secret(racine):
        nom = nouveau("secret")
        poser_message(racine, nom,
                      corps="voici la clé\n-----BEGIN RSA PRIVATE KEY-----\nAAAA\n")
        return nom

    def boite_fermee(racine):
        nom = nouveau("boite-fermee")
        poser_message(racine, nom)
        os.chmod(os.path.join(racine, "_MAINTENANCE", "courrier"), 0o500)
        return nom

    def apercus_fermes(racine):
        nom = nouveau("apercus-fermes")
        poser_message(racine, nom)
        os.makedirs(os.path.join(racine, "_MAINTENANCE", "previews"), exist_ok=True)
        os.chmod(os.path.join(racine, "_MAINTENANCE", "previews"), 0o500)
        return nom

    def archive_fermee(racine):
        nom = nouveau("archive-fermee")
        poser_message(racine, nom)
        os.chmod(dossier_archive(racine), 0o500)
        return nom

    def journal_ferme(racine):
        nom = nouveau("journal-ferme")
        poser_message(racine, nom)
        os.chmod(os.path.join(racine, "_MAINTENANCE", "journal.md"), 0o400)
        return nom

    return [
        ("introuvable", lambda racine: nouveau("absent"), "rien"),
        ("introuvable", lambda racine: "../hors-de-la-boite.md", "rien"),
        ("introuvable", lambda racine: "sous/dossier.md", "rien"),
        ("archive_nom_pris", deja_dans_l_archive, "rien"),
        ("secret", avec_secret, "rien"),
        ("marque_en_echec", boite_fermee, "intact"),
        ("trace_en_echec", apercus_fermes, "marque"),
        ("depot_en_echec", archive_fermee, "marque"),
        ("journal_en_echec_depot", journal_ferme, "marque"),
    ]

def verifier_les_refus():
    for code, preparation, attente in _cas_de_refus():
        racine = coffre_de_test()
        nom = preparation(racine)
        chemin = os.path.join(racine, "_MAINTENANCE", "courrier", nom)
        avant = arbre(racine)
        refus, infos = courrier.traiter(racine, nom, QUAND)
        obtenu = (refus or {}).get("code")
        verifier(f"3. refus `{code}` : le bon code, et rien d'écrit",
                 refus is not None and obtenu == code and infos is None,
                 f"{obtenu} / {infos}")
        verifier(f"3. refus `{code}` : la phrase dit ce qui s'est passé",
                 bool((refus or {}).get("motif")))
        if attente == "rien":
            verifier(f"3. refus `{code}` : l'arbre du coffre est identique",
                     arbre(racine) == avant, sorted(set(arbre(racine)) ^ set(avant)))
        elif attente == "intact":
            verifier(f"3. refus `{code}` : le message est intact, octet pour octet",
                     os.path.exists(chemin) and empreinte(chemin) == avant.get(
                         os.path.relpath(chemin, racine)))
            verifier(f"3. refus `{code}` : rien n'est arrivé dans l'archive",
                     contenu_dossier(racine, "0-MEMOIRES", "courrier") == [])
        else:
            verifier(f"3. refus `{code}` : le message reste dans la boîte, marqué",
                     os.path.exists(chemin)
                     and 'traité: "2026-11-12 utilisateur"' in lire(chemin))
            verifier(f"3. refus `{code}` : rien n'est arrivé dans l'archive",
                     contenu_dossier(racine, "0-MEMOIRES", "courrier") == [])
        # on rend les droits pour que le ménage du dossier temporaire passe
        for dossier, droits in (
                (os.path.join(racine, "_MAINTENANCE", "courrier"), 0o700),
                (os.path.join(racine, "_MAINTENANCE", "previews"), 0o700),
                (dossier_archive(racine), 0o700)):
            if os.path.isdir(dossier):
                try:
                    os.chmod(dossier, droits)
                except OSError:
                    pass
        try:
            os.chmod(os.path.join(racine, "_MAINTENANCE", "journal.md"), 0o600)
        except OSError:
            pass

# --- 4. la reprise ----------------------------------------------------------

def verifier_la_reprise():
    racine = coffre_de_test()
    nom = nouveau("reprise")
    chemin = poser_message(racine, nom, traite="2026-11-12 utilisateur",
                           lu=["2026-11-12 assistant 0f1e-conversation"])
    refus, infos = courrier.traiter(racine, nom, QUAND)
    verifier("4. un message marqué resté dans la boîte se traite à nouveau",
             refus is None, refus)
    if refus is None:
        archive = os.path.join(dossier_archive(racine), nom)
        texte = lire(archive)
        verifier("4. la marque n'est pas doublée", texte.count("traité:") == 1, texte[:200])
        verifier("4. la marque d'origine est gardée telle quelle",
                 'traité: "2026-11-12 utilisateur"' in texte)
        verifier("4. `lu:` est toujours là",
                 "- 2026-11-12 assistant 0f1e-conversation" in texte)

# --- 5. le filtre -----------------------------------------------------------

def verifier_le_filtre():
    racine = coffre_de_test()
    nom = nouveau("filtre")
    poser_message(racine, nom, traite="2026-11-12 utilisateur")
    lus, illisibles = courrier.messages(racine)
    choix = courrier.concernes(lus, agent="assistant", projet="obsia",
                              conversation="0f1e-1111-2222-3333-444455556666")
    verifier("5. un message traité n'est jamais injecté",
             choix == [] and not illisibles, [m.get("nom") for m in choix])
    racine5 = coffre_de_test()
    nom5 = nouveau("garde")
    poser_message(racine5, nom5)
    lus5, _ = courrier.messages(racine5)
    avant5 = courrier.concernes(lus5, agent="assistant", projet="obsia",
                                conversation="0f1e-1111-2222-3333-444455556666")
    verifier("5. le même message non traité, lui, est concerné",
             [m["nom"] for m in avant5] == [nom5], [m.get("nom") for m in avant5])

# --- 6. la route ------------------------------------------------------------

class FauxServeur(SessionsMixin):
    """Le `self` que réclame la route : `deps`, `_json`, et la vraie méthode de
    session. Le réseau n'apprendrait rien de plus qu'un appel direct."""

    def __init__(self, magasin, coffre):
        self.deps = types.SimpleNamespace(
            magasin=magasin,
            reveils=Reveils(),
            config=types.SimpleNamespace(chemin_coffre=coffre),
            pupitre=sous_agents.Pupitre(),
            arretables={}, verrou_arretables=threading.Lock())
        self.reponses = []

    def _json(self, statut, corps):
        self.reponses.append((statut, corps))

def verifier_la_route():
    verifier("6. la route `courrier-traite` est branchée sur la méthode",
             routage.SESSIONS_POST.get("courrier-traite") == "_post_courrier_traite",
             routage.SESSIONS_POST.get("courrier-traite"))
    racine = coffre_de_test()
    magasin = MagasinDeSessions(os.path.join(racine, "donnees"))
    session = magasin.creer("assistant", "acp", "opencode", projet="obsia")
    nom = nouveau("par-la-route")
    poser_message(racine, nom)
    tour = magasin.demarrer_tour(session, "courrier reçu", seul=True,
                                 reveil={"courrier": [nom]})
    faux = FauxServeur(magasin, racine)

    faux._post_courrier_traite(f"/sessions/{session.id}/courrier-traite",
                               ["sessions", session.id, "courrier-traite"],
                               {"tour": tour.id, "nom": "../evade.md"})
    statut, corps = faux.reponses[-1] if faux.reponses else (None, {})
    verifier("6. un nom qui n'est pas dans le tour est refusé",
             statut == 409 and corps.get("code") == "non_injecte", (statut, corps))
    verifier("6. et rien n'a bougé dans le coffre",
             contenu_dossier(racine, "0-MEMOIRES", "courrier") == []
             and os.path.exists(os.path.join(racine, "_MAINTENANCE", "courrier", nom)))

    faux._post_courrier_traite(f"/sessions/{session.id}/courrier-traite",
                               ["sessions", session.id, "courrier-traite"],
                               {"tour": tour.id, "nom": nom})
    statut, corps = faux.reponses[-1]
    verifier("6. le geste sur un message reçu passe", statut == 200, (statut, corps))
    verifier("6. la réponse dit où le message est rangé",
             (corps.get("courrier") or {}).get("archive", "").endswith(nom),
             corps.get("courrier"))
    verifier("6. l'archive contient le message, la boîte est vide",
             os.path.exists(os.path.join(dossier_archive(racine), nom))
             and contenu_dossier(racine, "_MAINTENANCE", "courrier") == [])
    session2 = magasin.obtenir(session.id)
    tour2 = next(t for t in session2.tours if t.id == tour.id)
    verifier("6. le tour retient que le message est traité",
             nom in ((tour2.reveil or {}).get("traites") or []), tour2.reveil)

    faux._post_courrier_traite(f"/sessions/{session.id}/courrier-traite",
                               ["sessions", session.id, "courrier-traite"],
                               {"tour": tour.id, "nom": nom})
    statut, corps = faux.reponses[-1]
    verifier("6. le second clic se refuse, il ne réécrit rien",
             statut == 409 and corps.get("code") == "deja_traite", (statut, corps))

    faux._post_courrier_traite("/sessions/inconnue/courrier-traite",
                               ["sessions", "inconnue", "courrier-traite"],
                               {"tour": tour.id, "nom": nom})
    statut, _ = faux.reponses[-1]
    verifier("6. une conversation inconnue rend 404", statut == 404, statut)

    faux._post_courrier_traite(f"/sessions/{session.id}/courrier-traite",
                               ["sessions", session.id, "courrier-traite"],
                               {"tour": "tour-inconnu", "nom": nom})
    statut, _ = faux.reponses[-1]
    verifier("6. un tour qui n'est pas de cette conversation rend 409", statut == 409, statut)

def main():
    verifier_la_marque()
    verifier_l_archive()
    verifier_les_refus()
    verifier_la_reprise()
    verifier_le_filtre()
    verifier_la_route()

    print()
    if ECHECS:
        print(f"{len(ECHECS)} épreuve(s) en échec :")
        for nom in ECHECS:
            print(f"  - {nom}")
        return 1
    print("Toutes les épreuves de la T3b du courrier passent.")
    return 0

if __name__ == "__main__":
    issue = main()
    sys.exit(1 if ECHECS else (issue or 0))
