"""RG3 (US-139) : une commande longue et son réveil survivent au redémarrage de l'interface.

Deux vrais serveurs successifs sur les mêmes données. « Tuer » l'interface : son client de
lancement meurt avec elle, comme sous systemd, et ses fils ne publient plus rien.
Doublures : `systemd-run`, `systemctl`, et le tour de réveil, noté sans appeler de modèle.

  1. coupée pendant, coupée après la fin : le vrai résultat, une fois ;
  2. ce qui ne repart pas : réveil déjà remis, poste redémarré, conversation disparue ou arrêtée ;
  3. « Arrêter » et l'effacement après le retour ;
  4. un état illisible, une autre interface, une unité sans état ;
  5. l'échéance et le silence (RG4) courent pendant la coupure ;
  6. une vérification répétée (RG5) reprend, sauf arrêt, échéance ou poste redémarré ;
  7. le réseau du bac : la socket recréée se retrouve au même endroit.

Usage : python3 tests/test_reveil_apres_redemarrage.py
"""
import contextlib
import errno
import fcntl
import http.client
import io
import json
import os
import shutil
import signal
import socket
import stat
import subprocess
import sys
import tempfile
import threading
import time

ICI = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.dirname(ICI), ICI]
import faux_systemd  # noqa: E402
from obsia_ui import (commandes_gardees as gardees, commandes_longues as longues, config, harnais,  # noqa: E402
                      isolation, relais, reveil_de_commande as reveil, server, ssh_admin)
from obsia_ui.gestionnaire import Gestionnaire  # noqa: E402

ECHECS = []


def verifier(nom, condition, detail=""):
    print(f"[{'OK ' if condition else 'ÉCHEC'}] {nom}" + (f" — {detail}" if detail and not condition else ""))
    if not condition:
        ECHECS.append(nom)


def attendre(condition, limite=10.0):
    fin = time.monotonic() + limite
    while not condition() and time.monotonic() < fin:
        time.sleep(0.02)
    return condition()


T = os.path.realpath(tempfile.mkdtemp(prefix="obsia-reprise-"))
COFFRE, DONNEES = f"{T}/coffre", f"{T}/donnees"
os.makedirs(f"{COFFRE}/OBSIA/IA/agents")
os.makedirs(f"{COFFRE}/EN-VRAC")
with open(f"{COFFRE}/OBSIA/IA/agents/assistant.md", "w", encoding="utf-8") as f:
    f.write("---\nname: assistant\ndescription: un agent\nread_only: false\n---\n\nBonjour.\n")
lancer, arreter, UNITES = faux_systemd.poser(T)
longues.SYSTEMD_RUN, longues.SYSTEMCTL, longues.DOSSIER = [lancer], [arreter], f"{T}/journaux"
longues.PAS_REPRISE = 0.05
avant = dict(os.environ)
os.environ.update({"OBSIA_UI_TOKEN": "jeton", "OBSIA_VAULT_PATH": COFFRE, "OBSIA_UI_HOST": "127.0.0.1",
                   "OBSIA_UI_PORT": "0", "OBSIA_UI_DATA": DONNEES, "XDG_RUNTIME_DIR": T,
                   "OBSIA_UI_OPENAI_BASE_URL": "http://127.0.0.1:1", "OBSIA_UI_OPENAI_API_KEY": "cle"})
REVEILS = []
srv = None


def tour_note(self, session, tour, agent, *_, **__):
    REVEILS.append((session.id, tour))
    self.deps.magasin.terminer_tour(session, tour)


Gestionnaire._executer_tour = tour_note
Gestionnaire.log_message = lambda *a: None


MORTES, TENUES = set(), []
terminee = longues.terminee


def terminee_ou_morte(commande):
    """Le fil d'une interface tuée n'existe plus : il s'endort ici pour toujours."""
    while id(commande) in MORTES:
        time.sleep(3600)
    return terminee(commande)


longues.terminee = terminee_ou_morte


def ou_morte(etape):
    """De même entre deux essais d'une vérification, et avant de conclure."""
    def suite(self, session, tour, entree, *a, **k):
        while id(entree) in MORTES:
            time.sleep(3600)
        return etape(self, session, tour, entree, *a, **k)
    return suite


for nom in ("_mener_commande_longue", "_conclure_commande_longue"):
    setattr(Gestionnaire, nom, ou_morte(getattr(Gestionnaire, nom)))


def demarrer():
    global srv
    with contextlib.redirect_stderr(io.StringIO()) as dit:
        srv = server.construire_serveur(config.charger())
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return dit.getvalue()


def tuer():
    """L'interface meurt : rien de ce qu'elle tenait ne publie ni n'écrit plus."""
    deps = srv.dependances
    vivantes = list(deps.commandes_longues._vivantes.values())
    muet = lambda *a, **k: None  # noqa: E731
    deps.magasin._sauvegarder = deps.magasin._publier = muet
    for e in vivantes:
        MORTES.update((id(e), id(e["commande"])))
        TENUES.append(e)
        if e["commande"] is not None and e["commande"].processus is not None:
            e["commande"].processus.send_signal(signal.SIGTERM)
            e["commande"].processus.wait()
    srv.shutdown()
    srv.server_close()
    ssh_admin.arreter()


def poster(chemin, corps, jeton="jeton"):
    c = http.client.HTTPConnection("127.0.0.1", srv.server_address[1], timeout=30)
    c.request("POST", chemin, json.dumps(corps), {"Content-Type": "application/json",
                                                  **({"Authorization": f"Bearer {jeton}"} if jeton else {})})
    r = c.getresponse()
    brut = r.read()
    return r.status, json.loads(brut) if brut else {}


def confier(commande, fournisseur="acp", finir=True, version="", **autres):
    """Une conversation dont l'agent confie `commande` et finit son tour ; rend son identifiant."""
    m = srv.dependances.magasin
    s = m.creer("assistant", fournisseur, "claude", version_id=version)
    m.regler_niveau(s, "autonome", a_la_creation=True)
    tour = m.demarrer_tour(s, "lance les tests")
    adresse = "/" + srv.dependances.pupitre.entree_commande_longue(s.id)["url"].split("/", 3)[3]
    poster(adresse, {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {
        "name": reveil.NOM_FONCTION, "arguments": {"commande": commande, "explication": "un essai", **autres}}}, jeton="")
    if carte(s.id).get("statut") == "a_valider":
        poster(f"/sessions/{s.id}/commande-longue/{carte(s.id)['id']}", {"accorde": True})

    def partie():
        """Son unité existe : tuée avant, l'interface n'aurait rien lancé."""
        ids = [e["identifiant"] for e in gardees.lire_tout(DONNEES) if e["session"] == s.id]
        return carte(s.id).get("finie_le") or (ids and os.path.exists(f"{UNITES}/{longues.unite(ids[0])}"))
    attendre(partie)
    if finir:
        m.terminer_tour(s, tour)
    return s.id


def carte(ids):
    return next((c for t in srv.dependances.magasin.obtenir(ids).tours for c in t.commandes_longues), {})


def reveils(ids):
    return [t for i, t in REVEILS if i == ids]


def etats():
    d = os.path.join(DONNEES, gardees.DOSSIER)
    return sorted(n for n in os.listdir(d) if n.endswith(".json")) if os.path.isdir(d) else []


def reste():
    return etats() + (os.listdir(longues.DOSSIER) if os.path.isdir(longues.DOSSIER) else [])


# ------------------------------------------------- 1. pendant, et après la fin
demarrer()
pendant = confier("echo debut; sleep 2; echo fin; exit 6")
apres = confier("echo court; sleep 0.6; exit 4")
modes = {stat.S_IMODE(os.stat(os.path.join(DONNEES, gardees.DOSSIER, n)).st_mode) for n in etats()}
verifier("l'état se garde, lisible de l'interface seule", len(etats()) == 2 and modes == {0o600}, (etats(), modes))
with open(os.path.join(DONNEES, gardees.DOSSIER, etats()[0]), encoding="utf-8") as f:
    verifier("… sans explication, résultat ni constat : de quoi retrouver la commande, rien d'autre",
             set(json.load(f)) == set(gardees.CHAMPS))
tuer()
time.sleep(0.9)  # la seconde finit pendant la coupure
verifier("coupée, elle ne dit rien", not REVEILS)
demarrer()
verifier("au retour, la carte est de nouveau en cours, sans l'avis de coupure",
         carte(pendant).get("statut") == "en_cours" and not carte(pendant).get("raison"), carte(pendant))
verifier("finie pendant la coupure : réveil avec le vrai code", attendre(lambda: reveils(apres))
         and "code 4" in reveils(apres)[0].instruction and "court" in reveils(apres)[0].instruction, carte(apres))
verifier("finie après le retour : le vrai code et tout le journal", attendre(lambda: reveils(pendant))
         and "code 6" in reveils(pendant)[0].instruction and "debut\nfin" in reveils(pendant)[0].instruction, carte(pendant))
verifier("… la commande entière, pas l'extrait", "$ echo debut; sleep 2; echo fin; exit 6" in reveils(pendant)[0].instruction)
verifier("remis, plus rien ne reste", attendre(lambda: not reste()), reste())

# ------------------------------------------------- 2. ce qui ne repart pas
occupee = confier("exit 3", finir=False)
attendre(lambda: carte(occupee).get("finie_le"))
srv.dependances.magasin._sauvegarder(srv.dependances.magasin.obtenir(occupee))
tuer()
demarrer()
verifier("finie, mais pas encore remise avant la coupure : remise au retour",
         attendre(lambda: reveils(occupee)) and "code 3" in reveils(occupee)[0].instruction, carte(occupee))
garde, gardees.oublier = gardees.oublier, lambda *a: None  # tuée entre la remise et l'effacement
remise = confier("exit 2")
attendre(lambda: reveils(remise))
time.sleep(0.2)
gardees.oublier = garde
tuer()
demarrer()
time.sleep(0.5)
verifier("un réveil déjà remis ne repart pas", len(reveils(remise)) == 1 and attendre(lambda: not reste()), (len(reveils(remise)), reste()))

poste = confier("sleep 60")
tuer()
subprocess.run([arreter, "stop", longues.unite(gardees.lire_tout(DONNEES)[0]["identifiant"])])
garde, gardees.demarrage_du_poste = gardees.demarrage_du_poste, lambda: "un-autre-demarrage"
lancees = len(os.listdir(UNITES))
demarrer()
verifier("poste redémarré : interrompue, la raison dite, l'agent réveillé", attendre(lambda: reveils(poste))
         and carte(poste)["statut"] == "interrompue" and "le poste a redémarré" in reveils(poste)[0].instruction, carte(poste))
verifier("… et rien n'est relancé", len(os.listdir(UNITES)) == lancees)
gardees.demarrage_du_poste = garde

perdue, arretee = confier("sleep 60; true perdue"), confier("sleep 1.2")
gardees.taire(DONNEES, arretee)
tuer()
os.unlink(os.path.join(DONNEES, f"{perdue}.json"))
demarrer()
verifier("conversation disparue : la commande s'arrête, rien ne reste, personne n'est réveillé",
         attendre(lambda: len(etats()) <= 1) and not reveils(perdue), etats())
verifier("conversation arrêtée par la personne avant la coupure : pas de réveil, et la carte le dit",
         attendre(lambda: carte(arretee).get("reveil")) and "arrêté cette conversation" in carte(arretee)["reveil"]
         and not reveils(arretee), carte(arretee))
verifier("… rien ne reste", attendre(lambda: not reste()), reste())

# La même commande, reconfiée dans le même tour avant le réveil de la première.
registre = reveil.Registre()  # d'abord sans course : l'ordre de reprise, lui, est tiré au hasard
registre.ouvrir("s", "x", "un")
verifier("une commande retrouvée se suit à côté de sa jumelle, une nouvelle reste refusée",
         registre.ouvrir("s", "x", "deux") is not None and registre.ouvrir("s", "x") is None)
double = confier("sleep 1; exit 7", finir=False)
attendre(lambda: carte(double).get("finie_le"))
poster("/" + srv.dependances.pupitre.entree_commande_longue(double)["url"].split("/", 3)[3], {
    "jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {
        "name": reveil.NOM_FONCTION, "arguments": {"commande": "sleep 1; exit 7", "explication": "encore"}}}, jeton="")
attendre(lambda: len(etats()) == 2 and all(os.path.exists(f"{UNITES}/{longues.unite(e['identifiant'])}")
                                            for e in gardees.lire_tout(DONNEES)))
verifier("deux états pour le même texte", len(etats()) == 2, etats())
srv.dependances.magasin._sauvegarder(srv.dependances.magasin.obtenir(double))
tuer()
demarrer()
verifier("la même commande confiée deux fois : les deux réveils, avec leur vrai code", attendre(lambda: len(reveils(double)) == 2)
         and all("code 7" in t.instruction for t in reveils(double)), [t.instruction for t in reveils(double)])
verifier("… et rien ne reste", attendre(lambda: not reste()), reste())

# ------------------------------------------------- 3. arrêter, effacer, après le retour
stop, efface, demandee = confier("echo a; sleep 60"), confier("sleep 60; true b"), confier("sleep 60; true c")
ident = carte(demandee)["id"]
gardees.marquer(DONNEES, ident, arret="arrêtée par la personne")
unite = longues.unite(next(e["identifiant"] for e in gardees.lire_tout(DONNEES) if e["carte"] == ident))
tuer()
subprocess.run([arreter, "stop", unite])
demarrer()
verifier("arrêt demandé juste avant la coupure : dite arrêtée, pas interrompue",
         attendre(lambda: reveils(demandee)) and carte(demandee)["statut"] == "arretee", carte(demandee))
tetue = confier("sleep 60; true e")
gardees.marquer(DONNEES, carte(tetue)["id"], arret="arrêtée par la personne")
tuer()  # avant que l'ordre atteigne systemd : l'unité tourne encore
demarrer()
verifier("arrêt demandé, unité encore vivante au retour : l'arrêt est refait",
         attendre(lambda: reveils(tetue)) and carte(tetue)["statut"] == "arretee", carte(tetue))
r = poster(f"/sessions/{stop}/commande-longue/{carte(stop)['id']}/arret", {})
verifier("« Arrêter » marche encore après le retour", r[0] == 200 and attendre(lambda: reveils(stop))
         and "arrêtée par la personne" in reveils(stop)[0].instruction, (r, carte(stop)))
poster(f"/sessions/{efface}/suppression", {})
verifier("effacer la conversation l'arrête, sans réveil ni reste", attendre(lambda: not reste()) and not reveils(efface), reste())

# ------------------------------------------------- 4. illisible, autre interface, orpheline
casse, saine = confier("sleep 60; true d"), confier("sleep 1.5; exit 8")
perdue = longues.CommandeLongue(next(e["identifiant"] for e in gardees.lire_tout(DONNEES) if e["session"] == casse))
vivait = not longues.terminee(perdue)
tuer()
for n in etats():
    chemin = os.path.join(DONNEES, gardees.DOSSIER, n)
    with open(chemin, encoding="utf-8") as f:
        if json.load(f)["session"] == casse:
            open(chemin, "w").write("{tronqué")
dit = demarrer()
verifier("état illisible : le service démarre, et le dit", "illisible" in dit, dit)
verifier("… la carte aussi, et sa commande ne tourne plus à l'insu de tous", carte(casse)["statut"] == "interrompue"
         and "retrouv" in carte(casse)["raison"] and vivait and attendre(lambda: longues.terminee(perdue)), (vivait, carte(casse)))
verifier("… sans emporter les autres", attendre(lambda: reveils(saine)) and "code 8" in reveils(saine)[0].instruction)
for faux in ({"identifiant": "../../etc/passwd"}, {"session": 3}, {"arret": None}, {"limite": "demain"}, {"limite": True},
             {"limite": float("inf")}, {"limite": 10 ** 400}, {"limite": -1}):
    e = {**{c: "" for c in gardees.CHAMPS}, "carte": "a" * 32, "session": "b" * 32, "tour": "c" * 32, "isolee": False,
         "muette": False, "limite": 1.0, "identifiant": isolation._identifiant(DONNEES), **faux}
    with open(os.path.join(DONNEES, gardees.DOSSIER, "a" * 32 + ".json"), "w", encoding="utf-8") as f:
        json.dump(e, f)
    with contextlib.redirect_stderr(io.StringIO()):
        verifier(f"un état falsifié est écarté : {faux}", gardees.lire_tout(DONNEES) == [])

deux = confier("sleep 2; exit 5")
menages, ranger_les_restes = [], isolation.arreter_les_restants
isolation.arreter_les_restants = lambda *a, **k: menages.append(a)
with contextlib.redirect_stderr(io.StringIO()) as dit:
    autre = server.construire_serveur(config.charger())
isolation.arreter_les_restants = ranger_les_restes
verifier("… ni à ses agents isolés, bien vivants", menages == [], menages)
verifier("une seconde interface sur les mêmes données ne touche pas à ses commandes", "autre interface" in dit.getvalue()
         and not autre.dependances.commandes_longues._vivantes and carte(deux)["statut"] == "en_cours", dit.getvalue())
threading.Thread(target=autre.serve_forever, daemon=True).start()
autre.shutdown()
autre.server_close()
verifier("… et n'est pas réveillée deux fois", attendre(lambda: reveils(deux)) and time.sleep(0.4) is None and len(reveils(deux)) == 1)

# Un disque sans verrou n'est pas une autre interface : ses commandes se suivent quand même.
verrouiller, fcntl.flock = fcntl.flock, lambda *a: (_ for _ in ()).throw(OSError(errno.ENOLCK, "sans verrou"))
with contextlib.redirect_stderr(io.StringIO()) as dit:
    pris = gardees.prendre(f"{T}/sans-verrou")
fcntl.flock = verrouiller
verifier("sans verrou possible, les commandes se suivent, et cela se dit", pris is not None and "verrou" in dit.getvalue(), dit.getvalue())
if pris:
    pris.close()

orpheline = longues.lancer("sleep 60", COFFRE, DONNEES, {"PATH": "/usr/bin:/bin"})
attendre(lambda: os.path.exists(f"{UNITES}/{longues.unite(orpheline.identifiant)}"))
tuer()
demarrer()
verifier("une unité sans état s'arrête au démarrage", attendre(lambda: orpheline.processus.poll() is not None)
         and not os.path.exists(orpheline.journal))

# Le client de lancement meurt, l'unité non : l'interface ne conclut rien.
c = longues.lancer("sleep 1; exit 9", COFFRE, DONNEES, {"PATH": "/usr/bin:/bin"})
attendre(lambda: os.path.exists(f"{UNITES}/{longues.unite(c.identifiant)}"))
c.processus.kill()
c.processus.wait()
verifier("client tué, unité vivante : le vrai code, pas « interrompue »", longues.attendre(c, pas=0.05)["code"] == 9)
longues.oublier(c)

# ------------------------------------------------- 5. l'échéance et le silence
courte = confier("echo a; sleep 60; true f", echeance_heures=2.5 / 3600)
tuer()
time.sleep(2.6)
demarrer()
verifier("échéance passée pendant la coupure : arrêtée au retour, et dite comme telle", attendre(lambda: reveils(courte))
         and carte(courte)["statut"] == "echeance" and "échéance" in reveils(courte)[0].instruction, carte(courte))
echue = confier("sleep 60; true g")
e = next(x for x in gardees.lire_tout(DONNEES) if x["session"] == echue)
gardees.marquer(DONNEES, e["carte"], arret=longues.ECHEANCE)
tuer()
subprocess.run([arreter, "stop", longues.unite(e["identifiant"])])
demarrer()
verifier("coupée pendant l'arrêt à l'échéance : l'échéance reste dite", attendre(lambda: reveils(echue))
         and carte(echue)["statut"] == "echeance", carte(echue))
ancienne = confier("sleep 1.5; exit 7")
chemin = os.path.join(DONNEES, gardees.DOSSIER, carte(ancienne)["id"] + ".json")
with open(chemin, encoding="utf-8") as f:
    e = json.load(f)
tuer()
del e["limite"]
with open(chemin, "w", encoding="utf-8") as f:
    json.dump(e, f)
demarrer()
neuf = next((x["limite"] for x in gardees.lire_tout(DONNEES) if x["session"] == ancienne), 0) - time.monotonic()
verifier("un état d'avant l'échéance en reçoit une, gardée : six heures", 6 * 3600 - 30 < neuf <= 6 * 3600, neuf)
verifier("… et se reprend quand même", attendre(lambda: reveils(ancienne))
         and "code 7" in reveils(ancienne)[0].instruction, carte(ancienne))
garde, longues.SILENCE = longues.SILENCE, 1.0
muette = confier("echo a; sleep 7; exit 5")
verifier("muette, l'agent est prévenu", attendre(lambda: reveils(muette)) and reveils(muette)[0].reveil.get("silence"))
tuer()
demarrer()
verifier("cet avis ne passe pas pour le réveil de fin : la commande continue après le retour",
         time.sleep(0.5) is None and carte(muette)["statut"] == "en_cours", carte(muette))
verifier("… l'avis ne repart pas, et le vrai code arrive", attendre(lambda: len(reveils(muette)) > 1)
         and "code 5" in reveils(muette)[1].instruction and len(reveils(muette)) == 2, [t.instruction for t in reveils(muette)])
longues.SILENCE = 4.0
muette = confier("sleep 9; exit 5")
debut = time.monotonic()
tuer()
time.sleep(max(0, 4.0 - (time.monotonic() - debut)))
demarrer()
verifier("le silence compte la coupure", attendre(lambda: reveils(muette), 2.5) and reveils(muette)[0].reveil.get("silence"), carte(muette))
attendre(lambda: len(reveils(muette)) == 2)
longues.SILENCE = 60.0
muette = confier("sleep 3; exit 5")
os.utime(longues.CommandeLongue(next(x["identifiant"] for x in gardees.lire_tout(DONNEES) if x["session"] == muette)).journal,
         (time.time() - 7200,) * 2)
tuer()
demarrer()
verifier("muette depuis deux heures au retour : l'avis dit deux heures, pas le seuil", attendre(lambda: reveils(muette))
         and "depuis 120 min" in reveils(muette)[0].instruction, [t.instruction for t in reveils(muette)])
longues.SILENCE = garde
attendre(lambda: len(reveils(muette)) == 2)
# Le disque lâche en donnant son échéance à un état ancien : la place n'est pas perdue.
pleine = confier("sleep 60; true h")
gardees.marquer(DONNEES, carte(pleine)["id"], limite=0.0)
tuer()
marquer, gardees.marquer = gardees.marquer, lambda *a, **k: (_ for _ in ()).throw(OSError(errno.ENOSPC, "disque plein"))
with contextlib.redirect_stderr(io.StringIO()):
    demarrer()
gardees.marquer = marquer
verifier("une reprise qui échoue ne garde pas de place", not srv.dependances.commandes_longues._vivantes)
verifier("… et sa commande s'arrête", attendre(lambda: not etats()), etats())

# ------------------------------------------------- 6. une vérification répétée (RG5)
pas, reveil.PAS_VERIFICATION = reveil.PAS_VERIFICATION, 1.0


def veiller(nom, avant="", **autres):
    return confier(f"{avant}cat {T}/{nom}", jusqu_au_succes=True, **autres)


def poser(nom):
    with open(f"{T}/{nom}", "w", encoding="utf-8") as f:
        f.write("pret\n")


for nom, avant_, attente in (("entre-deux", "", 0.5), ("en-vol", "sleep 1; ", 0)):
    v = veiller(nom, avant_)
    time.sleep(attente)
    tuer()
    time.sleep(1.2)
    demarrer()
    verifier(f"coupée ({nom}), la vérification reprend : toujours en cours, personne n'est réveillé",
             time.sleep(1.5) is None and carte(v)["statut"] == "en_cours" and not reveils(v), carte(v))
    poser(nom)
    verifier("… et le succès réveille, une fois", attendre(lambda: reveils(v)) and time.sleep(1.3) is None
             and len(reveils(v)) == 1 and "succès (code 0)" in reveils(v)[0].instruction, [t.instruction for t in reveils(v)])
    verifier("… sans rien laisser", attendre(lambda: not reste()), reste())
v = veiller("tue")
tuer()
for e in gardees.lire_tout(DONNEES):  # l'essai suivant était écrit, son unité pas encore née
    gardees.marquer(DONNEES, e["carte"], identifiant=isolation._identifiant(DONNEES))
demarrer()
poser("tue")
verifier("coupée au départ d'un essai : le suivant part", attendre(lambda: reveils(v)) and "succès (code 0)" in reveils(v)[0].instruction, carte(v))
v = veiller("echue", echeance_heures=1.5 / 3600)
tuer()
time.sleep(1.6)
demarrer()
verifier("échéance passée pendant la coupure : dite, sans essai de plus", attendre(lambda: reveils(v)) and carte(v)["statut"] == "echeance", carte(v))
v = veiller("tue-stop")
gardees.marquer(DONNEES, carte(v)["id"], arret="arrêtée par la personne")
tuer()
demarrer()
verifier("arrêt demandé juste avant la coupure : elle ne reprend pas", attendre(lambda: reveils(v)) and carte(v)["statut"] == "arretee", carte(v))
v = veiller("muette")
gardees.taire(DONNEES, v)
time.sleep(1.5)
verifier("un essai de plus n'efface pas le silence demandé par la personne", [e["muette"] for e in gardees.lire_tout(DONNEES)] == [True])
tuer()
demarrer()
poser("muette")
verifier("… et le retour non plus", attendre(lambda: carte(v).get("reveil")) and not reveils(v), carte(v))
v = veiller("poste")
time.sleep(0.4)
tuer()
garde, gardees.demarrage_du_poste = gardees.demarrage_du_poste, lambda: "un-autre-demarrage"
lancees = len(os.listdir(UNITES))
demarrer()
verifier("poste redémarré : interrompue, même entre deux essais, et rien n'est relancé", attendre(lambda: reveils(v)) and time.sleep(1.2) is None
         and carte(v)["statut"] == "interrompue" and "le poste a redémarré" in reveils(v)[0].instruction
         and len(os.listdir(UNITES)) == lancees, carte(v))
gardees.demarrage_du_poste = garde
v = veiller("droits")
time.sleep(0.4)
tuer()
demarrer()
srv.dependances.magasin.regler_niveau(srv.dependances.magasin.obtenir(v), "confiance")
verifier("droits resserrés après le retour : elle s'arrête", attendre(lambda: reveils(v)) and carte(v)["statut"] == "arretee", carte(v))
reveil.PAS_VERIFICATION = pas

# ------------------------------------------------- 7. le réseau du bac
principal = f"{T}/obsia-bac/essai/relais.sock"
os.makedirs(os.path.dirname(principal))


def ecouter(chemin, mot):
    s = socket.socket(socket.AF_UNIX)
    s.bind(chemin)
    s.listen()

    def boucle():
        with contextlib.suppress(OSError):
            while True:
                x, _ = s.accept()
                x.sendall(mot)
                x.close()
    threading.Thread(target=boucle, daemon=True).start()
    return s


def lire(chemin):
    s = socket.socket(socket.AF_UNIX)
    try:
        s.connect(chemin)
        return s.recv(20)
    except OSError as exc:
        return type(exc).__name__
    finally:
        s.close()


pont = f"{T}/obsia-bac/essai/pont-x.sock"
s1 = ecouter(pont, b"avant")
prise = relais.poser_prise(pont, "a" * 24)
dossier = os.path.dirname(prise)
ino = os.stat(dossier).st_ino
verifier("la prise d'une commande joint le pont, dans son propre dossier fermé", lire(prise) == b"avant"
         and stat.S_IMODE(os.stat(dossier).st_mode) == 0o700 and os.listdir(dossier) == [os.path.basename(prise)])
s1.shutdown(socket.SHUT_RDWR)
s1.close()
os.unlink(pont)
s2 = ecouter(pont, b"apres")
verifier("socket recréée : l'ancienne prise est morte", lire(prise) == "ConnectionRefusedError", lire(prise))
verifier("reposée, elle joint la neuve, dans le même dossier", relais.poser_prise(pont, "a" * 24) == prise
         and lire(prise) == b"apres" and os.stat(dossier).st_ino == ino)
argv = harnais.argv_du_bac("/usr/bin/bwrap", COFFRE, "", socket_relais=prise, durable=True)
paires = [argv[n:n + 3] for n in range(len(argv))]
masque = argv.index(f"{T}/obsia-bac")
verifier("le bac monte le dossier de la prise, après le masque des autres sockets",
         ["--ro-bind", dossier, dossier] in paires and argv[masque - 1] == "--tmpfs"
         and masque < paires.index(["--ro-bind", dossier, dossier]) and pont not in argv, argv)
hors = "/srv/x/longue-" + "a" * 24 + "/pont.sock"
argv = harnais.argv_du_bac("/usr/bin/bwrap", COFFRE, "", socket_relais=hors, durable=True)
verifier("hors d'obsia-bac, le masque couvre encore la socket principale", ["--tmpfs", "/srv/x"] in
         [argv[n:n + 2] for n in range(len(argv))], argv)
relais.retirer_prise(pont, "a" * 24)
verifier("finie, sa prise s'efface", not os.path.exists(dossier))
s2.close()

# Un modèle direct, de bout en bout : la prise se repose au retour, sur le même pont.
if shutil.which("bwrap") and subprocess.run(["bwrap", "--ro-bind", "/", "/", "--unshare-net", "--unshare-pid", "true"],
                                            capture_output=True).returncode == 0:
    # La commande attend le retour lui-même, pas une durée : une machine lente met plus de 2 s à revenir.
    def attente_du_retour(nom):
        return f"for i in $(seq 300); do [ -e EN-VRAC/{nom} ] && break; sleep 0.1; done; "

    def dire_le_retour(nom):
        with open(f"{COFFRE}/EN-VRAC/{nom}", "w", encoding="utf-8"):
            pass

    direct = confier(attente_du_retour("retour-direct") + "(exec 3<>/dev/tcp/127.0.0.1/3128; printf 'CONNECT hors-liste.example:443 HTTP/1.1\\r\\n\\r\\n' >&3;"
                     " timeout 5 head -c 12 <&3); exit 0", fournisseur="openai_compat")
    e = next((x for x in gardees.lire_tout(DONNEES) if x["session"] == direct), {})
    verifier("l'état garde le pont et l'identité du bac", e.get("pont") == harnais.PONT_RELAIS and direct in e.get("identite", ""), (e, carte(direct)))
    tuer()
    demarrer()
    dire_le_retour("retour-direct")
    verifier("après le retour, le bac joint le relais neuf, qui juge encore l'hôte", attendre(lambda: reveils(direct), 15)
             and "HTTP/1.1 403" in reveils(direct)[0].instruction, (carte(direct), [t.instruction for t in reveils(direct)]))
    verifier("… et la prise s'efface à la fin", attendre(lambda: not [d for d, *_ in os.walk(T) if "/longue-" in d]))

    # Une vérification : chaque essai reprend sa place au relais neuf et la rend.
    pas, reveil.PAS_VERIFICATION = reveil.PAS_VERIFICATION, 1.0
    direct = confier("grep -c . EN-VRAC/direct", fournisseur="openai_compat", jusqu_au_succes=True)
    tuer()
    demarrer()
    verifier("une vérification dans le bac reprend après le retour", time.sleep(2.5) is None and carte(direct)["statut"] == "en_cours", carte(direct))
    with open(f"{COFFRE}/EN-VRAC/direct", "w", encoding="utf-8") as f:
        f.write("a\nb\n")
    verifier("… réussit, et ne laisse aucune prise", attendre(lambda: reveils(direct), 15) and "\n2\n" in reveils(direct)[0].instruction
             and attendre(lambda: not [d for d, *_ in os.walk(T) if "/longue-" in d]), (carte(direct), [t.instruction for t in reveils(direct)]))
    reveil.PAS_VERIFICATION = pas

    # Accès distant : après le retour, une nouvelle session ssh trouve l'agent et la machine.
    cle = f"{T}/id_essai"
    # Reconnue à son commentaire : la clé elle-même, tirée au hasard, est parfois masquée comme un jeton.
    subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-C", "cle-de-l-essai", "-f", cle], check=True)
    ecoute = socket.create_server(("127.0.0.1", 0))
    vues = []

    def faux_sshd():
        with contextlib.suppress(OSError):
            while True:
                x, _ = ecoute.accept()
                x.sendall(b"SSH-2.0-Faux\r\n")
                vues.append(x.recv(200))
                x.close()
    threading.Thread(target=faux_sshd, daemon=True).start()
    ssh_admin.CONFIG_SSH = f"{T}/config_ssh"
    with open(ssh_admin.CONFIG_SSH, "w", encoding="utf-8") as f:
        f.write(f"Host essai\n  HostName 127.0.0.1\n  Port {ecoute.getsockname()[1]}\n  IdentityFile {cle}\n"
                "  StrictHostKeyChecking no\n  UserKnownHostsFile /dev/null\n")
    os.chmod(ssh_admin.CONFIG_SSH, 0o600)
    tuer()
    demarrer()
    version = srv.dependances.registre_versions.creer("distante", "assistant", "openai_compat", "m", "autonome", acces_distant=True)
    distante = confier(attente_du_retour("retour-distant") + "ssh-add -L; ssh -o ConnectTimeout=5 essai true; exit 0", fournisseur="openai_compat", version=version["id"])
    e = next((x for x in gardees.lire_tout(DONNEES) if x["session"] == distante), {})
    tuer()
    avant_retour = len(vues)
    demarrer()
    dire_le_retour("retour-distant")
    verifier("accès distant : après le retour, le bac retrouve l'agent ssh et sa clé", e.get("pont") == ssh_admin.PONT
             and attendre(lambda: reveils(distante), 15) and "cle-de-l-essai" in reveils(distante)[0].instruction,
             (e, carte(distante), [t.instruction for t in reveils(distante)]))
    verifier("… et ouvre une session ssh neuve par le relais neuf", not avant_retour and vues
             and vues[0].startswith(b"SSH-2.0-OpenSSH"), (avant_retour, vues))
    ecoute.close()
else:
    print("[SAUTÉ] bwrap ne tourne pas ici : le bac réel après le retour")
    verifier("en CI, le bac réel est toujours éprouvé", os.environ.get("CI") != "true")

tuer()
os.environ.clear()
os.environ.update(avant)
shutil.rmtree(T, ignore_errors=True)
print(f"\n{len(ECHECS)} échec(s) : {ECHECS}" if ECHECS else "\nTout est vert.")
sys.exit(1 if ECHECS else 0)
