"""Tranche 4 du chantier « carte réseau » (docs/CADRAGE-identite-session-relais.md,
D9 et D9 bis) — la carte réseau des sous-agents.

Ce que cette suite fige :

  1. une identité par lancement (`sa-<version>-<jeton>`), le jeton gardé à la coupe ;
  2. l'arbitre lit le niveau **du sous-agent**, inscrit au magasin : Prudent
     refuse, Confiance/Autonome posent une carte, Dangereux accorde ; une
     identité sa- inconnue (jamais inscrite, ou retirée) refuse ;
  3. la carte va sur le tour en vol de l'agent principal, jamais sur celui d'un
     délégué ; aucun tour du principal en vol → refus qui le dit ; elle porte
     l'identité et le nom du sous-agent ;
  4. aucune fuite d'accord : deux sous-agents de la même version, parent →
     sous-agent, sous-agent → parent ;
  5. le pont `admin` refusé à toute identité sa- (arbitre et socket) ;
  6. le retrait du magasin à la fin de l'exécution : succès, erreur au départ,
     erreur en cours, arrêt ;
  7. de bout en bout par le relais, sous bwrap : 403 carte posée → la personne
     autorise → la relance du sous-agent passe ; le parent reste refusé.
"""
import json
import os
import shutil
import socket
import sys
import tempfile
import threading
import time
import types

FAUX_XDG = tempfile.mkdtemp(prefix="obsia-xdg-carte-sa-")
os.environ["XDG_RUNTIME_DIR"] = FAUX_XDG
RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, RACINE)

from obsia_ui import arbitre_reseau, harnais, relais, sous_agents  # noqa: E402
from obsia_ui.session import MagasinDeSessions  # noqa: E402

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


def session(niveau_parent="prudent", agent="batisseur"):
    return magasin.creer(agent, "direct", "m", niveau=niveau_parent)


def lancer_sa(s, niveau, nom="relecteur", version="v1"):
    """Ce que fait le gestionnaire au lancement : identité par lancement, inscription."""
    qui = arbitre_reseau.identite(s.id, version, sous_agent=True, jeton=os.urandom(3).hex())
    magasin.inscrire_sous_agent_reseau(qui, niveau, nom)
    return qui


def parent(s):
    return arbitre_reseau.identite(s.id, s.agent)


# 1. identité par lancement
s = session()
a = arbitre_reseau.identite(s.id, "v1", sous_agent=True, jeton="a1b2c3")
b = arbitre_reseau.identite(s.id, "v1", sous_agent=True, jeton="d4e5f6")
verifier("identité par lancement : sa-<version>-<jeton>", a == f"{s.id}/sa-v1-a1b2c3", a)
verifier("deux lancements de la même version : deux identités", a != b)
longue = arbitre_reseau.identite(s.id, "x" * 200, sous_agent=True, jeton="a1b2c3")
verifier("version longue : le jeton survit à la coupe, format accepté par le relais",
         longue.endswith("-a1b2c3") and relais._IDENTITE_VALIDE.match(longue), longue)

# 2. l'arbitre au niveau du sous-agent — le parent est Prudent : ce n'est pas lui qu'on lit
for niveau in ("prudent", "confiance", "autonome", "dangereux"):
    s = session("prudent")
    t = magasin.demarrer_tour(s, "délègue")
    qui = lancer_sa(s, niveau)
    verdict, motif = arbitre(qui, "direct", "exemple.org", 443)
    attendu = {"prudent": "refuse", "dangereux": "accorde"}.get(niveau, "carte_posee")
    verifier(f"sous-agent {niveau} (parent prudent) : {attendu}", verdict == attendu, (verdict, motif))
    if attendu == "carte_posee":
        c = t.cartes_reseau[0] if t.cartes_reseau else {}
        verifier(f"sous-agent {niveau} : la carte est sur le tour du parent, nommée",
                 len(t.cartes_reseau) == 1 and c.get("sous_agent") == "relecteur"
                 and c.get("identite") == qui.partition("/")[2], t.cartes_reseau)
    else:
        verifier(f"sous-agent {niveau} : aucune carte", t.cartes_reseau == [])
    verdict, _ = arbitre(qui, "mcp:searxng", "exemple.org", 443)
    verifier(f"sous-agent {niveau} : un pont mcp:* suit la même règle",
             verdict == attendu, verdict)

# parent Dangereux, sous-agent Prudent : refusé
s = session("prudent")
s.niveau = "dangereux"
magasin.demarrer_tour(s, "x")
verifier("parent dangereux, sous-agent prudent : refusé",
         arbitre(lancer_sa(s, "prudent"), "direct", "exemple.org", 443)[0] == "refuse")

# identité inconnue, puis retirée
s = session("confiance")
magasin.demarrer_tour(s, "x")
inconnu = arbitre_reseau.identite(s.id, "v1", sous_agent=True, jeton="ffffff")
verdict, motif = arbitre(inconnu, "direct", "exemple.org", 443)
verifier("identité sa- inconnue du magasin : refusée", verdict == "refuse" and "inconnu" in motif, motif)
qui = lancer_sa(s, "dangereux")
magasin.retirer_sous_agent_reseau(qui)
verifier("identité retirée à la fin : refusée",
         arbitre(qui, "direct", "exemple.org", 443)[0] == "refuse")

# 3. le tour du principal, pas celui du délégué ; sans tour du principal
s = session("confiance")
t_principal = magasin.demarrer_tour(s, "principal")
t_delegue = magasin.demarrer_tour(s, "délégué", agent="assistant")
qui = lancer_sa(s, "confiance")
arbitre(qui, "direct", "hf.co", 443)
verifier("délégué en vol : la carte va au tour du principal",
         len(t_principal.cartes_reseau) == 1 and t_delegue.cartes_reseau == [],
         (t_principal.cartes_reseau, t_delegue.cartes_reseau))
magasin.terminer_tour(s, t_principal)
qui2 = lancer_sa(s, "confiance", nom="chercheur")
verdict, motif = arbitre(qui2, "direct", "hf.co", 443)
verifier("seul le délégué vole : refusé, et le refus nomme le sous-agent",
         verdict == "refuse" and "chercheur" in motif and "plus de tour" in motif
         and t_delegue.cartes_reseau == [], motif)
magasin.terminer_tour(s, t_delegue)
verifier("aucun tour en vol : refusé", arbitre(qui2, "direct", "hf.co", 443)[0] == "refuse")

# 4. aucune fuite d'accord
s = session("confiance")
t = magasin.demarrer_tour(s, "tour")
sa1 = lancer_sa(s, "confiance", nom="relecteur")
sa2 = lancer_sa(s, "confiance", nom="relecteur")
arbitre(sa1, "direct", "hf.co", 443)
magasin.decider_carte_reseau(s, t.id, t.cartes_reseau[0]["id"], True)
verifier("accord du sous-agent 1 : sa relance passe", arbitre(sa1, "direct", "hf.co", 443)[0] == "accorde")
verdict, motif = arbitre(sa2, "direct", "hf.co", 443)
verifier("… même version, autre lancement : carte neuve, pas d'accord",
         verdict == "carte_posee" and "déjà" not in motif and len(t.cartes_reseau) == 2, motif)
verdict, motif = arbitre(parent(s), "direct", "hf.co", 443)
verifier("… le parent : carte neuve, pas d'accord",
         verdict == "carte_posee" and "déjà" not in motif and len(t.cartes_reseau) == 3, motif)
parent_carte = t.cartes_reseau[2]
verifier("la carte du parent porte son identité, sans nom de sous-agent",
         parent_carte.get("identite") == s.agent and "sous_agent" not in parent_carte, parent_carte)
magasin.decider_carte_reseau(s, t.id, parent_carte["id"], True)
sa3 = lancer_sa(s, "autonome", nom="autre")
verdict, motif = arbitre(sa3, "direct", "hf.co", 443)
verifier("accord du parent : ne sert pas à un sous-agent",
         verdict == "carte_posee" and "déjà" not in motif, motif)
# refus d'un sous-agent : ne tient pas pour le parent
s = session("confiance")
t = magasin.demarrer_tour(s, "tour")
sa = lancer_sa(s, "confiance")
arbitre(sa, "direct", "pypi.org", 443)
magasin.decider_carte_reseau(s, t.id, t.cartes_reseau[0]["id"], False)
verifier("refus du sous-agent : tient pour lui", arbitre(sa, "direct", "pypi.org", 443)[0] == "refuse")
verifier("… pas pour le parent (carte neuve)",
         arbitre(parent(s), "direct", "pypi.org", 443)[0] == "carte_posee")

# 5. pont admin
s = session("confiance")
magasin.demarrer_tour(s, "x")
qui = lancer_sa(s, "dangereux")
verdict, motif = arbitre(qui, "admin", "exemple.org", 22)
verifier("pont admin : refusé à un sous-agent, même Dangereux",
         verdict == "refuse" and "admin" in motif, motif)

# 6. retrait à la fin de l'exécution, sur tous les chemins
class FauxFournisseur:
    def __init__(self, erreur=None, attendre=None):
        self.erreur, self.attendre = erreur, attendre

    def repondre(self, *a):
        if self.attendre:
            self.attendre.wait(5)
        if self.erreur:
            raise RuntimeError(self.erreur)
        yield types.SimpleNamespace(type="reponse", texte="fini", donnees=None)

    def fermer(self):
        if self.attendre:
            self.attendre.set()


def executer(fournisseur=None, leve=False, arreter=False):
    s = session("confiance")
    p = sous_agents.Pupitre()
    demande = p.ouvrir(s.id)
    vu = {}

    def lancer(dossier, version_id, demande=None):
        vu["qui"] = lancer_sa(s, "confiance")
        demande.setdefault("a_la_fin", []).append(
            lambda: magasin.retirer_sous_agent_reseau(vu["qui"]))
        vu["pendant"] = magasin.sous_agent_reseau(vu["qui"])
        if leve:
            raise ValueError("départ raté")
        return fournisseur, "p", "i"

    if arreter:
        demande["arret"].set()
    p._executer(demande, {"id": demande["id"]}, "v1", lambda e: None, lancer)
    return vu


vu = executer(FauxFournisseur())
verifier("succès : inscrit pendant, retiré après",
         vu["pendant"] == {"niveau": "confiance", "nom": "relecteur"}
         and magasin.sous_agent_reseau(vu["qui"]) is None, vu)
vu = executer(leve=True)
verifier("départ raté : retiré", magasin.sous_agent_reseau(vu["qui"]) is None)
vu = executer(FauxFournisseur(erreur="boum"))
verifier("erreur en cours : retiré", magasin.sous_agent_reseau(vu["qui"]) is None)
vu = executer(FauxFournisseur(attendre=threading.Event()), arreter=True)
verifier("arrêt : retiré", magasin.sous_agent_reseau(vu["qui"]) is None)

# 7. de bout en bout par le relais, sous bwrap
r = relais.Relais(donnees, ports_de_l_interface=())
r.demarrer()
r.arbitre = arbitre
principal = r.chemin
s = session("confiance")
t = magasin.demarrer_tour(s, "délègue")
sa = lancer_sa(s, "autonome", nom="relecteur")
verifier("socket du pont admin : refusée à une identité sa-",
         relais.socket_du_pont(principal, "admin", identite=sa) == "")
verifier("… accordée au parent", relais.socket_du_pont(principal, "admin", identite=parent(s)) != "")
relais.liberer_pont(principal, "admin", identite=parent(s))

if shutil.which("bwrap"):
    ecoute = socket.socket()
    ecoute.bind(("127.0.0.1", 0))
    ecoute.listen(8)
    port = ecoute.getsockname()[1]
    threading.Thread(target=lambda: [ecoute.accept() for _ in range(8)], daemon=True).start()
    cible = f"127.0.0.1:{port}"
    travail = tempfile.mkdtemp(prefix="obsia-carte-sa-", dir="/var/tmp")
    sonde = (f"python3 -c \"import socket; s=socket.create_connection(('127.0.0.1',3128));"
             f" s.sendall(b'CONNECT {cible} HTTP/1.1\\r\\n\\r\\n'); print('REPONSE', s.recv(400).decode())\"")

    def commande(qui):
        ctx = harnais.ContexteTerminal(dossier=travail, socket_relais=principal, identite_relais=qui)
        return harnais.lancer(json.dumps({"commande": sonde}), lambda d: True, ctx)

    rep = commande(sa)
    verifier("bac, sous-agent autonome : 403 « carte posée »",
             "REPONSE HTTP/1.1 403" in rep and "carte_posee" in rep, rep[-400:])
    cartes = [c for c in t.cartes_reseau if c.get("destination") == cible]
    verifier("… la carte est sur le tour du parent, nommée",
             len(cartes) == 1 and cartes[0].get("sous_agent") == "relecteur", t.cartes_reseau)
    magasin.decider_carte_reseau(s, t.id, cartes[0]["id"], True)
    rep = commande(sa)
    verifier("bac : après « Autoriser une fois », la relance du sous-agent passe (200)",
             "REPONSE HTTP/1.1 200" in rep, rep[-300:])
    rep = commande(parent(s))
    verifier("bac : le parent, lui, reçoit sa propre carte (pas l'accord du sous-agent)",
             "REPONSE HTTP/1.1 403" in rep and "carte_posee" in rep, rep[-300:])
    magasin.retirer_sous_agent_reseau(sa)
    rep = commande(sa)
    verifier("bac : le sous-agent retiré est refusé",
             "REPONSE HTTP/1.1 403" in rep and "inconnu" in rep, rep[-300:])
    journal = open(os.path.join(donnees, "relais-journal.jsonl"), encoding="utf-8").read()
    verifier("le journal porte l'identité du lancement", sa in journal, journal[-300:])
    shutil.rmtree(travail, ignore_errors=True)
else:
    verifier("bwrap absent : la preuve de bout en bout est sautée", True)
r.arreter()

print(f"\n{echecs} échec(s)." if echecs else "\nToutes les vérifications passent.")
sys.exit(1 if echecs else 0)
