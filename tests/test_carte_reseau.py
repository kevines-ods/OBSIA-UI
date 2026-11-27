"""Tranche 3 du chantier « carte réseau » (docs/CADRAGE-identite-session-relais.md).

Aux niveaux Confiance et Autonome, une destination hors de la liste du pont
devient une **carte** posée à la personne ; le relais ne retient jamais la
connexion. Ce que cette suite fige :

  1. l'arbitre par niveau : Prudent refuse, Confiance/Autonome posent une carte,
     Dangereux et le cran « sorties assumées » accordent, un sous-agent non inscrit refuse
     (D3, D4 bis, D9 bis) ;
  2. une seule carte par (pont, destination) et par tour : les demandes
     suivantes disent « carte déjà posée » ; le pont est dans la clé ;
  3. aucun tour de cet agent en vol → refus « aucun tour en cours » (D5) ;
  4. l'accord « une fois » : vaut ce tour et le suivant, jamais un troisième,
     jamais plus de 30 minutes ; un refus tient de même (D4) ;
  5. la route `carte-reseau` : autoriser, refuser, second clic, carte expirée ;
  6. de bout en bout par le relais : 403 « carte posée » → la personne autorise
     → la relance passe ;
  7. rien n'entre dans la liste blanche persistante ; le cadre du prompt dit de
     relancer après la réponse.
"""
import os
import socket
import sys
import tempfile
import threading
import time
import types
from datetime import datetime, timezone

FAUX_XDG = tempfile.mkdtemp(prefix="obsia-xdg-carte-")
os.environ["XDG_RUNTIME_DIR"] = FAUX_XDG
RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, RACINE)

from obsia_ui import arbitre_reseau, memoire, niveaux, relais, sous_agents  # noqa: E402
from obsia_ui.gestionnaire import routage  # noqa: E402
from obsia_ui.gestionnaire.sessions import SessionsMixin  # noqa: E402
from obsia_ui.session import DUREE_ACCORD_RESEAU, MagasinDeSessions, Reveils  # noqa: E402

echecs = 0


def verifier(libelle: str, condition: bool, detail="") -> None:
    global echecs
    if condition:
        print(f"OK    {libelle}")
    else:
        echecs += 1
        print(f"ÉCHEC {libelle} — {detail}")


donnees = os.path.join(FAUX_XDG, "donnees")
magasin = MagasinDeSessions(os.path.join(donnees, "sessions"))
arbitre = arbitre_reseau.fabriquer(magasin)


def session_au_niveau(niveau: str, agent: str = "batisseur"):
    s = magasin.creer(agent, "direct", "m", niveau=niveau if niveau != "dangereux" else "prudent")
    s.niveau = niveau
    return s


def qui(s, agent="batisseur"):
    return arbitre_reseau.identite(s.id, agent)


# 1. l'arbitre par niveau
for niveau in ("prudent", "confiance", "autonome", "dangereux"):
    s = session_au_niveau(niveau)
    magasin.demarrer_tour(s, "cherche")
    verdict, motif = arbitre(qui(s), "direct", "exemple.org", 443)
    attendu = {"prudent": "refuse", "dangereux": "accorde"}.get(niveau, "carte_posee")
    verifier(f"{niveau} : verdict {attendu}", verdict == attendu, (verdict, motif))
    if attendu == "carte_posee":
        verifier(f"{niveau} : le motif dit de relancer après la réponse",
                 "carte est posée" in motif and "relance" in motif and "message suivant" in motif, motif)
        verifier(f"{niveau} : la carte est sur le tour, à part de la permission",
                 len(s.tours[-1].cartes_reseau) == 1 and s.tours[-1].permission is None,
                 s.tours[-1].cartes_reseau)
        c = s.tours[-1].cartes_reseau[0]
        verifier(f"{niveau} : la carte nomme destination, pont, outil",
                 c["destination"] == "exemple.org:443" and c["pont"] == "direct"
                 and c["outil"] and c["statut"] == "en_attente", c)
    if niveau == "prudent":
        verifier("prudent : aucune carte posée", s.tours[-1].cartes_reseau == [])

s = session_au_niveau("autonome")
magasin.demarrer_tour(s, "x")
s.sorties_assumees = datetime.fromtimestamp(time.time() + 3600, timezone.utc).isoformat()
verifier("autonome + sorties assumées : accordé sans carte (D4 bis)",
         arbitre(qui(s), "direct", "exemple.org", 443)[0] == "accorde" and not s.tours[-1].cartes_reseau)

s = session_au_niveau("confiance")
magasin.demarrer_tour(s, "x")
verifier("sous-agent d'une conversation Confiance : inconnu du magasin, refusé, sans carte (D9 bis)",
         arbitre(arbitre_reseau.identite(s.id, "v1", sous_agent=True), "direct", "exemple.org", 443)[0]
         == "refuse" and not s.tours[-1].cartes_reseau)

# 2. une seule carte par (pont, destination) et par tour
s = session_au_niveau("confiance")
magasin.demarrer_tour(s, "x")
verdicts = []
fils = [threading.Thread(target=lambda: verdicts.append(arbitre(qui(s), "direct", "exemple.org", 443)))
        for _ in range(40)]
for f in fils:
    f.start()
for f in fils:
    f.join()
verifier("40 connexions simultanées : une seule carte", len(s.tours[-1].cartes_reseau) == 1,
         len(s.tours[-1].cartes_reseau))
verifier("… les 39 autres disent « carte déjà posée »",
         sum("déjà posée" in m for _, m in verdicts) == 39 and all(v == "carte_posee" for v, _ in verdicts))
arbitre(qui(s), "mcp:searxng", "exemple.org", 443)
verifier("le pont est dans la clé : mcp:searxng pose sa propre carte",
         len(s.tours[-1].cartes_reseau) == 2 and "serveur MCP" in s.tours[-1].cartes_reseau[1]["outil"],
         s.tours[-1].cartes_reseau)

# 3. aucun tour en vol pour cet agent
s = session_au_niveau("confiance")
verdict, motif = arbitre(qui(s), "direct", "exemple.org", 443)
verifier("aucun tour en cours : refusé, et dit pourquoi (pour cet agent)",
         verdict == "refuse" and "aucun tour" in motif and "batisseur" in motif, motif)
t = magasin.demarrer_tour(s, "délégué", agent="assistant")
verdict, motif = arbitre(qui(s), "direct", "exemple.org", 443)
verifier("seul le tour d'un autre agent vole : refusé (tour de l'agent de l'identité)",
         verdict == "refuse" and not t.cartes_reseau, motif)

# 4. le cycle de l'accord « une fois »
s = session_au_niveau("confiance")
t1 = magasin.demarrer_tour(s, "tour 1")
arbitre(qui(s), "direct", "hf.co", 443)
carte = t1.cartes_reseau[0]
code, _ = magasin.decider_carte_reseau(s, t1.id, carte["id"], True)
verifier("autoriser : ok", code == "ok" and carte["statut"] == "autorisee", code)
verifier("tour de pose : la relance passe", arbitre(qui(s), "direct", "hf.co", 443)[0] == "accorde")
verifier("… sur un autre pont, non", arbitre(qui(s), "admin", "hf.co", 443)[0] == "carte_posee")
verifier("… vers un autre port, non", arbitre(qui(s), "direct", "hf.co", 80)[0] == "carte_posee")
magasin.terminer_tour(s, t1)
t2 = magasin.demarrer_tour(s, "tour 2")
verifier("tour suivant : l'accord sert encore", arbitre(qui(s), "direct", "hf.co", 443)[0] == "accorde")
verifier("… sans reposer de carte", t2.cartes_reseau == [], t2.cartes_reseau)
code, _ = magasin.decider_carte_reseau(s, t1.id, carte["id"], False)
verifier("une carte déjà tranchée ne se retranche pas", code == "deja_tranchee", code)
magasin.terminer_tour(s, t2)
t3 = magasin.demarrer_tour(s, "tour 3")
verifier("troisième tour : l'accord a disparu, une carte neuve se pose",
         arbitre(qui(s), "direct", "hf.co", 443)[0] == "carte_posee" and len(t3.cartes_reseau) == 1)

s = session_au_niveau("autonome")
t1 = magasin.demarrer_tour(s, "tour 1")
arbitre(qui(s), "direct", "hf.co", 443)
c = t1.cartes_reseau[0]
magasin.decider_carte_reseau(s, t1.id, c["id"], True)
c["pose"] -= DUREE_ACCORD_RESEAU + 1
verifier("au-delà de 30 minutes : l'accord ne sert plus",
         arbitre(qui(s), "direct", "hf.co", 443)[0] == "carte_posee" and len(t1.cartes_reseau) == 2)
c2 = t1.cartes_reseau[1]
code, rendu = magasin.decider_carte_reseau(s, t1.id, c2["id"], False)
verdict, motif = arbitre(qui(s), "direct", "hf.co", 443)
verifier("refuser : la relance est refusée, et le dit", verdict == "refuse" and "refusé" in motif, motif)
c2["pose"] -= DUREE_ACCORD_RESEAU + 1
verifier("un refus expiré laisse reposer une carte", arbitre(qui(s), "direct", "hf.co", 443)[0] == "carte_posee")
c3 = t1.cartes_reseau[-1]
c3["pose"] -= DUREE_ACCORD_RESEAU + 1
code, rendu = magasin.decider_carte_reseau(s, t1.id, c3["id"], True)
verifier("trancher une carte trop vieille : expirée", code == "expiree" and rendu["statut"] == "expiree", code)

s = session_au_niveau("confiance")
t1 = magasin.demarrer_tour(s, "tour 1")
arbitre(qui(s), "direct", "hf.co", 443)
c = t1.cartes_reseau[0]
magasin.terminer_tour(s, t1)
for i in (2, 3):
    magasin.terminer_tour(s, magasin.demarrer_tour(s, f"tour {i}"))
code, _ = magasin.decider_carte_reseau(s, t1.id, c["id"], True)
verifier("deux tours plus tard, la carte n'est plus tranchable : expirée", code == "expiree", code)
verifier("… et le démarrage du tour l'a déjà marquée expirée (D5, visible à l'écran)",
         c["statut"] == "expiree", c)

# Relecture de #293 : un délégué lancé pendant le tour (sans `seul`) ne tue
# ni l'accord ni la carte — l'invariant « un seul tour ajouté en vol ».
s = session_au_niveau("confiance")
t1 = magasin.demarrer_tour(s, "tour 1")
arbitre(qui(s), "direct", "hf.co", 443)
c = t1.cartes_reseau[0]
delegue = magasin.demarrer_tour(s, "délégué", agent="assistant")
verifier("délégué en vol : la carte reste tranchable", c["statut"] == "en_attente", c)
code, _ = magasin.decider_carte_reseau(s, t1.id, c["id"], True)
verifier("délégué en vol : autoriser passe", code == "ok", code)
verifier("délégué en vol : la relance du tour de pose passe, sans carte neuve",
         arbitre(qui(s), "direct", "hf.co", 443)[0] == "accorde" and len(t1.cartes_reseau) == 1,
         t1.cartes_reseau)
magasin.terminer_tour(s, delegue)
magasin.terminer_tour(s, t1)
t3 = magasin.demarrer_tour(s, "tour suivant de la personne")
verifier("deux tours plus loin (délégué compris) : l'accord autorisé se marque expiré, décision gardée",
         c["statut"] == "expiree" and c.get("decision") == "autorisee", c)

# Contre-relecture de #293 : un délégué lancé pendant le tour **suivant**.
s = session_au_niveau("confiance")
t0 = magasin.demarrer_tour(s, "tour 0")
arbitre(qui(s), "direct", "hf.co", 443)
c = t0.cartes_reseau[0]
magasin.terminer_tour(s, t0)
code, _ = magasin.decider_carte_reseau(s, t0.id, c["id"], True)
verifier("aucun tour en vol : la personne tranche entre deux tours", code == "ok", code)
t1 = magasin.demarrer_tour(s, "tour 1")
delegue = magasin.demarrer_tour(s, "délégué du tour 1", agent="assistant")
verifier("délégué pendant le tour suivant : l'accord n'est pas expiré", c["statut"] == "autorisee", c)
verifier("… la relance du tour suivant passe, sans carte neuve",
         arbitre(qui(s), "direct", "hf.co", 443)[0] == "accorde" and t1.cartes_reseau == [],
         t1.cartes_reseau)
magasin.terminer_tour(s, delegue)
magasin.terminer_tour(s, t1)
magasin.demarrer_tour(s, "tour d'après")
verifier("… et l'accord s'éteint au tour d'après", c["statut"] == "expiree", c)

# 5. la route
class FauxServeur(SessionsMixin):
    def __init__(self):
        self.deps = types.SimpleNamespace(magasin=magasin, reveils=Reveils(),
                                          pupitre=sous_agents.Pupitre(),
                                          arretables={}, verrou_arretables=threading.Lock())
        self.reponses = []

    def _json(self, statut, corps):
        self.reponses.append((statut, corps))


verifier("la route `carte-reseau` est branchée",
         routage.SESSIONS_POST.get("carte-reseau") == "_post_carte_reseau")
faux = FauxServeur()
s = session_au_niveau("confiance")
t1 = magasin.demarrer_tour(s, "tour 1")
arbitre(qui(s), "direct", "hf.co", 443)
c = t1.cartes_reseau[0]
faux._post_carte_reseau("", ["sessions", s.id, "carte-reseau"], {"tour": t1.id, "carte": c["id"], "decision": "peut-être"})
verifier("route : décision inconnue → 400", faux.reponses[-1][0] == 400, faux.reponses[-1])
faux._post_carte_reseau("", ["sessions", s.id, "carte-reseau"], {"tour": t1.id, "carte": "zzz", "decision": "autoriser"})
verifier("route : carte inconnue → 409", faux.reponses[-1][0] == 409, faux.reponses[-1])
faux._post_carte_reseau("", ["sessions", "inconnue", "carte-reseau"], {"tour": t1.id, "carte": c["id"], "decision": "autoriser"})
verifier("route : session inconnue → 404", faux.reponses[-1][0] == 404, faux.reponses[-1])
faux._post_carte_reseau("", ["sessions", s.id, "carte-reseau"], {"tour": t1.id, "carte": c["id"], "decision": "refuser"})
verifier("route : refuser → 200, carte refusée",
         faux.reponses[-1][0] == 200 and faux.reponses[-1][1]["carte"]["statut"] == "refusee", faux.reponses[-1])
faux._post_carte_reseau("", ["sessions", s.id, "carte-reseau"], {"tour": t1.id, "carte": c["id"], "decision": "autoriser"})
verifier("route : second clic → 409 déjà tranchée",
         faux.reponses[-1][0] == 409 and faux.reponses[-1][1]["code"] == "deja_tranchee", faux.reponses[-1])

# 6. de bout en bout par le relais — avec une liste blanche réelle, pour
# prouver qu'un accord n'y écrit rien (le test tombe si le fichier manque).
LISTE = os.path.join(donnees, relais.LISTE_BLANCHE_NOM)
with open(LISTE, "w", encoding="utf-8") as f:
    f.write('{"direct": ["pypi.org:443"]}\n')
r = relais.Relais(donnees, ports_de_l_interface=())
r.demarrer()
# Le relais complète la liste par ses défauts au démarrage : la photo se prend après.
avant_liste = open(LISTE, encoding="utf-8").read()
r.arbitre = arbitre
ecoute = socket.socket()
ecoute.bind(("127.0.0.1", 0))
ecoute.listen(8)
port = ecoute.getsockname()[1]
threading.Thread(target=lambda: [ecoute.accept() for _ in range(8)], daemon=True).start()


def connect(chemin: str) -> bytes:
    c = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    c.settimeout(6)
    try:
        for _ in range(100):  # file d'écoute de 16 : un client en trop réessaie
            try:
                c.connect(chemin)
                break
            except BlockingIOError:
                time.sleep(0.05)
        c.sendall(f"CONNECT 127.0.0.1:{port} HTTP/1.1\r\n\r\n".encode())
        bout = b""
        while len(bout) < 4000:
            suite = c.recv(1000)
            if not suite:
                break
            bout += suite
            if bout.startswith(b"HTTP/1.1 200"):
                break
        return bout
    finally:
        c.close()


s = session_au_niveau("confiance")
t1 = magasin.demarrer_tour(s, "lis la page")
chemin = relais.socket_du_pont(r.chemin, "direct", identite=qui(s))
debut = time.monotonic()
rep = connect(chemin).decode("utf-8", "replace")
verifier("bout en bout : 403 « carte posée », tout de suite",
         rep.startswith("HTTP/1.1 403") and "X-Obsia-Refus: carte_posee" in rep
         and "carte est posée" in rep and time.monotonic() - debut < 3, rep[:400])
rep = connect(chemin).decode("utf-8", "replace")
verifier("bout en bout : la seconde demande dit « carte déjà posée »", "déjà posée" in rep, rep[:400])
faux._post_carte_reseau("", ["sessions", s.id, "carte-reseau"],
                        {"tour": t1.id, "carte": t1.cartes_reseau[0]["id"], "decision": "autoriser"})
rep = connect(chemin).decode("utf-8", "replace")
verifier("bout en bout : après « Autoriser une fois », la relance passe (200)",
         rep.startswith("HTTP/1.1 200"), rep[:300])
relais.liberer_pont(r.chemin, "direct", identite=qui(s))

# Relecture de #293 : la concurrence par les vraies sockets du relais.
s40 = session_au_niveau("autonome")
t40 = magasin.demarrer_tour(s40, "page à 40 connexions")
chemin40 = relais.socket_du_pont(r.chemin, "direct", identite=qui(s40))
reponses = []
fils = [threading.Thread(target=lambda: reponses.append(connect(chemin40).decode("utf-8", "replace")))
        for _ in range(40)]
for f in fils:
    f.start()
for f in fils:
    f.join()
verifier("40 connexions par le relais : une seule carte posée", len(t40.cartes_reseau) == 1,
         t40.cartes_reseau)
verifier("… toutes reçoivent un 403 carte_posee, dont 39 « déjà posée »",
         len(reponses) == 40 and all("carte_posee" in x for x in reponses)
         and sum("déjà posée" in x for x in reponses) == 39,
         [x[:80] for x in reponses if "carte_posee" not in x][:3])
relais.liberer_pont(r.chemin, "direct", identite=qui(s40))
journal = open(os.path.join(donnees, "relais-journal.jsonl"), encoding="utf-8").read()
verifier("le journal consigne le verdict carte_posee avec la session, pas comme un refus",
         '"verdict": "carte_posee"' in journal and '"refus": "carte_posee"' not in journal
         and s.id in journal, journal[-400:])
from obsia_ui.gestionnaire.relais import lire_relais_journal  # noqa: E402
lues = lire_relais_journal(os.path.join(donnees, "relais-journal.jsonl"))
verifier("la route du relevé laisse passer le champ verdict",
         any(l.get("verdict") == "carte_posee" and not l.get("refus") for l in lues), lues[-2:])
r.arreter()

# 7. rien dans la liste blanche ; le cadre du prompt
verifier("rien n'entre dans relais-liste-blanche.json (fichier présent, inchangé)",
         os.path.exists(LISTE) and open(LISTE, encoding="utf-8").read() == avant_liste
         and "127.0.0.1" not in avant_liste,
         open(LISTE, encoding="utf-8").read() if os.path.exists(LISTE) else "absent")
cadre = memoire.CONSIGNE_CADRE
verifier("le cadre dit de relancer un 403 « carte posée » après la réponse",
         "carte posée" in cadre and "relance" in cadre and "message suivant" in cadre, cadre)

print(f"\n{echecs} échec(s)." if echecs else "\nToutes les vérifications passent.")
sys.exit(1 if echecs else 0)
