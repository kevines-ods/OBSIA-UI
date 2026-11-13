"""T3a — un message non lu du courrier ouvre un tour neuf de l'agent.

Sur les **vraies** méthodes de décision du serveur (`SessionsMixin._courrier_apres_tour`),
avec un vrai `MagasinDeSessions`, un vrai coffre de test et un `self` d'emprunt
qui remplace le seul maillon non mesurable ici — l'exécution d'un vrai tour :

  1. l'injection est **éteinte par défaut** : rien ne part, la boîte n'est pas
     touchée, `lu:` ne bouge pas — la tranche T3a ne change aucun comportement en
     service tant que T3b n'existe pas ;
  2. éteinte, un message non lu ne marque rien : le message reste pour plus tard ;
  3. allumée, un message non lu ouvre **un tour neuf** de l'agent, `seul=True`,
     porteur de `reveil={"courrier": [...]}` ;
  4. le tour porte l'en-tête de provenance et les bornes à nonce : le message est
     une donnée, pas une consigne de la personne ;
  5. à l'injection, `lu:` reçoit une ligne par (message, conversation) ; le corps
     n'est pas touché et aucun aperçu n'est écrit ;
  6. la même conversation ne reçoit **jamais deux fois** le même message ;
  7. une autre conversation reçoit le sien : deux marques, deux receveurs ;
  8. une conversation sans projet ne reçoit pas un message adressé au projet
     (« Conversation sans chantier : `pour:` seul s'applique ») ;
  9. le projet vient du champ déclaré, et du chemin du chantier **en repli** ;
 10. les réveils de courrier comptent dans le **même plafond** que les comptes
     rendus : au-delà de `MAX_REVEILS`, plus de tour de courrier ;
 11. un tour en vol : le courrier n'interrompt rien et repart au tour suivant ;
 12. la boîte illisible n'emporte ni le fil ni le tour suivant ;
 13. le branchement est réel : `_executer_tour` appelle la décision en fin de
     tour (sinon rien de tout cela n'arriverait en service) ;
 14. la **clôture** du texte injecté nomme le geste de la personne — « Traiter »,
     daté, signé, rangé dans l'archive — et ne renvoie plus à un « plus tard » que
     la T3b a remplacé par ce geste.

Usage : python3 tests/test_reveil_courrier.py
"""

import contextlib
import datetime
import inspect
import os
import sys
import tempfile
import threading
import time
import types

RACINE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, RACINE)

from obsia_ui import courrier  # noqa: E402
from obsia_ui.gestionnaire.sessions import SessionsMixin  # noqa: E402
from obsia_ui.session import MagasinDeSessions, Reveils  # noqa: E402
from obsia_ui import sous_agents  # noqa: E402

ECHECS = []
JOUR = "2026-11-12"
ATTENTE = 3.0


def verifier(nom, condition, detail=""):
    marque = "OK " if condition else "ÉCHEC"
    print(f"[{marque}] {nom}" + (f" — {detail}" if detail and not condition else ""))
    if not condition:
        ECHECS.append(nom)
    return condition


def attendre(condition, limite=ATTENTE):
    """Attend qu'une condition devienne vraie — jamais un `sleep` fixe."""
    fin = time.monotonic() + limite
    while time.monotonic() < fin:
        if condition():
            return True
        time.sleep(0.02)
    return condition()


def coffre_de_test():
    """Un coffre minimal, réel : les tours du courrier relisent la fiche de
    l'agent au coffre avant d'ouvrir le tour — on ne double pas ce maillon."""
    coffre = tempfile.mkdtemp(prefix="obsia-t3a-coffre-")
    agents = os.path.join(coffre, "OBSIA", "IA", "agents")
    os.makedirs(agents, exist_ok=True)
    for nom in ("assistant", "batisseur", "administrateur"):
        with open(os.path.join(agents, f"{nom}.md"), "w", encoding="utf-8") as f:
            f.write(f"---\nname: {nom}\ndescription: {nom}\nread_only: false\n---\n\nFICHE.\n")
    return coffre


def poser_message(coffre, nom, pour="assistant", projet="obsia", sujet="Essai",
                  corps="Le corps.", lu=None):
    boite = os.path.join(coffre, "_MAINTENANCE", "courrier")
    os.makedirs(boite, exist_ok=True)
    tete = ["---", "kind: message", f"date: {JOUR}", "de: administrateur",
            f"pour: {pour}" if pour else "pour:",
            f"projet: {projet}" if projet else "projet:",
            f'sujet: "{sujet}"']
    if lu is None:
        tete.append("lu: []")
    else:
        tete.append("lu:")
        tete.extend(f"- {e}" for e in lu)
    tete += ["traité:", "---"]
    chemin = os.path.join(boite, nom)
    with open(chemin, "w", encoding="utf-8") as f:
        f.write("\n".join(tete) + "\n\n" + corps + "\n")
    return chemin


def lire(chemin):
    with open(chemin, encoding="utf-8") as f:
        return f.read()


class FauxServeur(SessionsMixin):
    """Le `self` que réclame la décision de courrier : `deps` et
    `_executer_tour`. Le vrai serveur HTTP n'a aucun rôle ici ; le faire tourner
    cacherait ce qu'on mesure sous du réseau et des agents."""

    def __init__(self, magasin, coffre, injection=True):
        self.deps = types.SimpleNamespace(
            magasin=magasin,
            reveils=Reveils(),
            config=types.SimpleNamespace(chemin_coffre=coffre,
                                         courrier_injection=injection),
            pupitre=sous_agents.Pupitre(),
            arretables={}, verrou_arretables=threading.Lock())
        self.lances = []
        self.verrou = threading.Lock()

    def _json(self, statut, corps):
        pass

    def _executer_tour(self, session, tour, agent, fournisseur, modele,
                       autoriser_delegation, modele_outil=""):
        with self.verrou:
            self.lances.append(tour)
        self.deps.magasin.terminer_tour(session, tour)


def un_tour(faux, id_session):
    """Appelle la vraie décision, comme la fin d'un tour le fait."""
    faux._courrier_apres_tour(faux.deps.magasin.obtenir(id_session))


# L'horloge du test, **fixée** : la marque `lu:` dit le jour où le geste de
# marquage a eu lieu (voir `marquer_lus`, qui accepte `quand`), et un test qui
# lirait l'heure du jour ne serait vert que le jour de sa rédaction — c'est le
# défaut daté qui l'a fait rougir au premier minuit. La marque injectée dans la
# chaîne suit donc cette horloge-là, et l'attendu dur reste dur.
HORLOGE = datetime.datetime(2026, 11, 12, 10, 0)


@contextlib.contextmanager
def horloge_fixee():
    """Passe l'horloge fixée à chaque marque posée par la chaîne d'injection.

    Le patch vit le temps du test et rend la main toujours (même en échec) :
    une horloge oubliée docilement fausserait une lecture. Le code de
    production ne change pas : c'est lui qui reçoit `quand`, comme le
    service réel reçoit l'heure d'aujourd'hui.
    """
    original = courrier.marquer_lus

    def fixee(coffre, noms, agent, conversation, quand=None):
        return original(coffre, noms, agent, conversation, quand=HORLOGE)

    courrier.marquer_lus = fixee
    try:
        yield
    finally:
        courrier.marquer_lus = original


def main():
    racine = tempfile.mkdtemp(prefix="obsia-t3a-")
    magasin = MagasinDeSessions(os.path.join(racine, "donnees"))

    # -- 1 et 2. Éteinte par défaut : rien ne part, rien n'est marqué ----------
    coffre = coffre_de_test()
    chemin = poser_message(coffre, "2026-11-12-09h00-eteinte.md", sujet="éteinte")
    avant = lire(chemin)
    session = magasin.creer("assistant", "acp", "opencode", projet="obsia")
    faux = FauxServeur(magasin, coffre, injection=False)
    un_tour(faux, session.id)
    time.sleep(0.3)
    verifier("1. l'injection est éteinte par défaut : aucun tour de courrier",
             faux.lances == [], [t.instruction[:40] for t in faux.lances])
    verifier("2. éteinte, aucun message n'est marqué", lire(chemin) == avant)

    # -- 3 à 5. Allumée : un tour neuf, borné, et la marque posée ---------------
    session3 = magasin.creer("assistant", "acp", "opencode", projet="obsia")
    faux3 = FauxServeur(magasin, coffre)
    un_tour(faux3, session3.id)
    verifier("3. un message non lu ouvre un tour neuf de l'agent",
             attendre(lambda: faux3.lances), len(faux3.lances))
    tour = faux3.lances[0] if faux3.lances else None
    verifier("3. le tour est un tour de courrier : `reveil.courrier` nomme le message",
             bool(tour) and (tour.reveil or {}).get("courrier") == ["2026-11-12-09h00-eteinte.md"],
             f"{getattr(tour, 'reveil', None)}")
    texte = tour.instruction if tour else ""
    verifier("4. le tour dit que c'est une donnée, pas une consigne",
             courrier.ENTETE_COURRIER[:20] in texte and "pas une consigne" in texte,
             texte[:100])
    verifier("4. le tour est borné par un nonce", "--- COURRIER " in texte
             and "--- FIN DU COURRIER " in texte, texte[-120:])
    apres = lire(chemin)
    marque = f"- {JOUR} assistant {session3.id}"
    verifier("5. à l'injection, `lu:` reçoit une ligne par (message, conversation)",
             marque in apres, apres[:220])
    verifier("5. le corps du message n'est pas touché",
             apres.endswith("Le corps.\n") and "lu:" in apres)
    verifier("5. ni aperçu ni journal : la boîte seule a bougé",
             sorted(os.listdir(os.path.join(coffre, "_MAINTENANCE"))) == ["courrier"],
             os.listdir(os.path.join(coffre, "_MAINTENANCE")))

    # -- 6. Jamais deux fois la même conversation ------------------------------
    un_tour(faux3, session3.id)
    time.sleep(0.3)
    verifier("6. la même conversation ne reçoit jamais deux fois le même message",
             len(faux3.lances) == 1, len(faux3.lances))

    # -- 7. Une autre conversation reçoit le sien ------------------------------
    session7 = magasin.creer("assistant", "acp", "opencode", projet="obsia")
    faux7 = FauxServeur(magasin, coffre)
    un_tour(faux7, session7.id)
    verifier("7. une autre conversation reçoit le message à son tour",
             attendre(lambda: faux7.lances), len(faux7.lances))
    verifier("7. deux conversations, deux marques sur le même message",
             lire(chemin).count("- ") == 2, lire(chemin)[:240])

    # -- 8. Conversation sans projet : `pour:` seule s'applique ----------------
    coffre8 = coffre_de_test()
    poser_message(coffre8, "2026-11-12-10h00-au-projet.md", pour="", projet="obsia",
                  sujet="au projet, sans agent")
    session8 = magasin.creer("assistant", "acp", "opencode")
    faux8 = FauxServeur(magasin, coffre8)
    un_tour(faux8, session8.id)
    time.sleep(0.3)
    verifier("8. une conversation sans projet ne reçoit pas un message adressé au projet",
             faux8.lances == [], len(faux8.lances))

    # -- 9. Le projet : champ déclaré, chemin du chantier en repli -------------
    coffre9 = coffre_de_test()
    poser_message(coffre9, "2026-11-12-11h00-repli.md", pour="", projet="obsia",
                  sujet="repli par le chantier")
    session9 = magasin.creer("assistant", "acp", "opencode",
                             chantier="0-PROJETS/obsia/courrier-inter-agents/carnets/x.md")
    faux9 = FauxServeur(magasin, coffre9)
    un_tour(faux9, session9.id)
    verifier("9. sans champ projet, le chemin du chantier sert de repli",
             attendre(lambda: faux9.lances), len(faux9.lances))

    # -- 10. Le même plafond que les comptes rendus ----------------------------
    coffre10 = coffre_de_test()
    poser_message(coffre10, "2026-11-12-12h00-plafond.md", sujet="plafond")
    session10 = magasin.creer("assistant", "acp", "opencode", projet="obsia")
    faux10 = FauxServeur(magasin, coffre10)
    faux10.deps.reveils.consecutifs[session10.id] = sous_agents.MAX_REVEILS
    un_tour(faux10, session10.id)
    time.sleep(0.3)
    verifier("10. au plafond des réveils, plus de tour de courrier",
             faux10.lances == [], len(faux10.lances))
    faux10.deps.reveils.consecutifs[session10.id] = sous_agents.MAX_REVEILS - 1
    un_tour(faux10, session10.id)
    verifier("10. sous le plafond, le coursier passe encore",
             attendre(lambda: faux10.lances), len(faux10.lances))
    verifier("10. le tour de courrier compte dans le même compteur",
             faux10.deps.reveils.consecutifs.get(session10.id) == sous_agents.MAX_REVEILS,
             faux10.deps.reveils.consecutifs)

    # -- 11. Un tour en vol : rien n'est interrompu ----------------------------
    coffre11 = coffre_de_test()
    poser_message(coffre11, "2026-11-12-13h00-en-vol.md", sujet="en vol")
    session11 = magasin.creer("assistant", "acp", "opencode", projet="obsia")
    en_vol = magasin.demarrer_tour(session11, "une longue réponse", seul=True)
    faux11 = FauxServeur(magasin, coffre11)
    un_tour(faux11, session11.id)
    time.sleep(0.3)
    verifier("11. un tour en vol n'est pas interrompu par le courrier",
             faux11.lances == [], len(faux11.lances))
    magasin.terminer_tour(session11, en_vol)

    # -- 12. Boîte illisible : le fil tient ------------------------------------
    coffre12 = coffre_de_test()
    boite = os.path.join(coffre12, "_MAINTENANCE", "courrier")
    os.makedirs(boite, exist_ok=True)
    with open(os.path.join(boite, "casse.md"), "w", encoding="utf-8") as f:
        f.write("pas d'en-tête du tout\n")
    session12 = magasin.creer("assistant", "acp", "opencode", projet="obsia")
    faux12 = FauxServeur(magasin, coffre12)
    try:
        un_tour(faux12, session12.id)
        tenu = True
    except Exception:  # noqa: BLE001 — c'est justement ce qu'on mesure
        tenu = False
    verifier("12. une boîte illisible n'emporte pas le fil", tenu and faux12.lances == [])

    # -- 13. Le branchement est réel -------------------------------------------
    source = inspect.getsource(SessionsMixin._executer_tour)
    verifier("13. `_executer_tour` appelle la décision de courrier en fin de tour",
             "_courrier_apres_tour(" in source, source[-300:])

    # -- 14. La clôture nomme le geste de la personne --------------------------
    texte14 = courrier.message_d_injection(
        [{"de": "assistant", "date": JOUR, "sujet": "contrôle", "corps": "un corps"}],
        [], nonce="abcd1234")
    verifier("14. la clôture nomme le geste « Traiter »", "« Traiter »" in texte14)
    verifier("14. la clôture dit qui traite, et ce que le geste fait",
             "c'est la personne qui les traite" in texte14
             and "les date, les signe et les range" in texte14)
    verifier("14. la clôture ne renvoie plus à un « plus tard »",
             "viendra plus tard" not in texte14)

    print()
    if ECHECS:
        print(f"{len(ECHECS)} échec(s) :")
        for nom in ECHECS:
            print(f"  - {nom}")
        return 1
    print("T3a : filtre, injection et marque — tout est vert.")
    return 0


if __name__ == "__main__":
    # L'horloge du test couvre toute l'épreuve : aucune marque posée par la
    # chaîne ne lit l'heure du jour, et la suite reste verte quelle que soit
    # la date de son exécution.
    with horloge_fixee():
        issue = main()
    sys.exit(1 if ECHECS else (issue or 0))
