"""La garde mémoire du service (tranche 2 du chantier « mémoire du service »).

Le 2026-12-15 au soir, `obsia-ui.service` a atteint 12,7 Go sans que rien ne
le borne ni ne dise d'où ils venaient. Ce qui s'éprouve ici :

- la lecture : mémoire du cgroup du service, mémoire disponible de la machine,
  mémoire d'un arbre de processus — sur un faux `/proc` et un faux cgroup,
  puis sur un vrai processus qui alloue ;
- le relevé : une ligne JSON par passage, par jour, purgée au-delà de N jours,
  qui nomme chaque session gardée et les plus gros processus hors session ;
- la garde : au-delà du seuil, les sessions inactives se ferment (fermeture
  subie : le fil sera repris) ; s'il n'y a plus rien à fermer, une session
  neuve est refusée par un message lisible, et une session déjà ouverte
  continue ; le téléphone est prévenu une fois par franchissement ;
- le branchement : un serveur construit relève tout seul, et s'arrête avec lui.

    python3 tests/test_garde_memoire.py
"""
import contextlib
import datetime
import io
import json
import os
import subprocess
import sys
import tempfile
import threading
import time

ICI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(ICI))
ECHECS = []


def verifier(nom, condition, detail=""):
    print(f"[{'OK ' if condition else 'ÉCHEC'}] {nom}" + (f" — {detail}" if detail and not condition else ""))
    if not condition:
        ECHECS.append(nom)


from obsia_ui import garde_memoire, reserve_acp  # noqa: E402
from obsia_ui.providers.base import FournisseurInjoignable  # noqa: E402

MO = 1024 * 1024


def ecrire(chemin, texte):
    os.makedirs(os.path.dirname(chemin), exist_ok=True)
    with open(chemin, "w", encoding="utf-8") as f:
        f.write(texte)


def faux_systeme(service_mo, dispo_mo=20000, cache_mo=None, unite="obsia-ui.service"):
    """Un faux `/` : le cgroup du service, `meminfo`, et quatre processus —
    une session claude (100, enfant 101), le serveur (1) et un intrus (200).
    `cache_mo` : le cache de pages compté dans `memory.current` (`memory.stat`
    n'est écrit que s'il est donné)."""
    racine = tempfile.mkdtemp(prefix="obsia-garde-")
    ecrire(os.path.join(racine, "proc", "self", "cgroup"), f"0::/app.slice/{unite}\n")
    cg = os.path.join(racine, "sys", "fs", "cgroup", "app.slice", unite)
    ecrire(os.path.join(cg, "memory.current"), f"{service_mo * MO}\n")
    if cache_mo is not None:
        ecrire(os.path.join(cg, "memory.stat"),
               f"anon {(service_mo - cache_mo) * MO}\nfile {cache_mo * MO}\nkernel 0\n"
               f"active_file 0\ninactive_file {cache_mo * MO}\n")
    ecrire(os.path.join(cg, "cgroup.procs"), "1\n100\n101\n200\n")
    ecrire(os.path.join(racine, "proc", "meminfo"),
           f"MemTotal:       32000000 kB\nMemAvailable:   {dispo_mo * 1024} kB\n")
    for pid, nom, mo, enfants in ((1, "python", 300, ""), (100, "claude", 700, "101 "),
                                  (101, "npm exec", 150, ""), (200, "chrome", 900, "")):
        ecrire(os.path.join(racine, "proc", str(pid), "status"),
               f"Name:\t{nom}\nVmRSS:\t  {mo * 1024} kB\n")
        ecrire(os.path.join(racine, "proc", str(pid), "task", str(pid), "children"), enfants)
    return racine


def changer_service(racine, mo):
    ecrire(os.path.join(racine, "sys", "fs", "cgroup", "app.slice", "obsia-ui.service", "memory.current"),
           f"{mo * MO}\n")


class FauxFournisseur:
    def __init__(self, pid=0):
        self.pid = pid
        self.vivant = True
        self.ferme = False
        self.persistante = False

    def fermer(self):
        self.ferme = True
        self.vivant = False


# ------------------------------------------------------------- la lecture
racine = faux_systeme(service_mo=1200, dispo_mo=28000)
verifier("L1 mémoire du service lue dans son cgroup",
         garde_memoire.memoire_du_service(racine) == 1200 * MO, str(garde_memoire.memoire_du_service(racine)))
verifier("L2 mémoire disponible lue dans meminfo",
         garde_memoire.memoire_disponible(racine) == 28000 * MO, str(garde_memoire.memoire_disponible(racine)))
verifier("L3 arbre d'une session : le processus et ses descendants",
         garde_memoire.memoire_de_l_arbre(100, racine) == 850 * MO, str(garde_memoire.memoire_de_l_arbre(100, racine)))
verifier("L4 processus disparu : zéro, sans lever", garde_memoire.memoire_de_l_arbre(4242, racine) == 0)
vide = tempfile.mkdtemp(prefix="obsia-garde-vide-")
verifier("L5 sans cgroup lisible (Windows, cgroup v1) : None, sans lever",
         garde_memoire.memoire_du_service(vide) is None and garde_memoire.memoire_disponible(vide) is None)

# Un vrai processus qui alloue 80 Mo, sous un parent : l'arbre les compte.
enfant = ("import time; b = bytearray(80 * 1024 * 1024)\n"
          "for i in range(0, len(b), 4096): b[i] = 1\n"
          "print('pret', flush=True); time.sleep(60)")
parent = subprocess.Popen([sys.executable, "-c",
                           "import subprocess, sys; p = subprocess.Popen([sys.executable, '-c', sys.argv[1]], stdout=sys.stdout);"
                           " p.wait()", enfant], stdout=subprocess.PIPE, text=True)
try:
    parent.stdout.readline()
    seul = garde_memoire.memoire_de_l_arbre(parent.pid, "/")
    with open(f"/proc/{parent.pid}/status", encoding="utf-8") as f:
        rss_parent = next(int(l.split()[1]) * 1024 for l in f if l.startswith("VmRSS:"))
    verifier("L6 vrai arbre : l'enfant qui alloue 80 Mo est compté sous son parent",
             seul >= rss_parent + 75 * MO, f"arbre={seul // MO} Mo, parent={rss_parent // MO} Mo")
finally:
    for p in subprocess.run(["pgrep", "-P", str(parent.pid)], capture_output=True, text=True).stdout.split():
        os.kill(int(p), 9)
    parent.kill()
    parent.wait()

# ------------------------------------------------------------- le relevé
racine = faux_systeme(service_mo=2000)
donnees = tempfile.mkdtemp(prefix="obsia-garde-donnees-")
reserve = reserve_acp.Reserve(inactivite=3600)
fourni, _, jeton = reserve.prendre("sessionA-0001", "sig", lambda: FauxFournisseur(pid=100), False)
reserve.rendre("sessionA-0001", jeton)
alertes = []
maintenant = [datetime.datetime(2026, 12, 18, 10, 0, 0)]
garde = garde_memoire.Garde(reserve, donnees, seuil_mo=5000, pas=3600, jours=7,
                            prevenir=alertes.append, racine=racine, horloge=lambda: maintenant[0])
reserve.garde = garde
vieux = os.path.join(donnees, "memoire", "releve-2026-12-10.jsonl")
recent = os.path.join(donnees, "memoire", "releve-2026-12-12.jsonl")
ecrire(vieux, "{}\n")
ecrire(recent, "{}\n")
ligne = garde.passer()
fichier = os.path.join(donnees, "memoire", "releve-2026-12-18.jsonl")
lignes = open(fichier, encoding="utf-8").read().splitlines() if os.path.exists(fichier) else []
lue = json.loads(lignes[-1]) if lignes else {}
verifier("R1 une ligne JSON dans le fichier du jour", len(lignes) == 1 and lue == ligne, str(lignes))
verifier("R2 la ligne dit l'heure, le service, le disponible et le seuil",
         lue.get("t") == "2026-12-18T10:00:00" and lue.get("service_mo") == 2000
         and lue.get("dispo_mo") == 20000 and lue.get("seuil_mo") == 5000, str(lue))
sessions = lue.get("sessions") or [{}]
verifier("R3 chaque session gardée : identifiant court, pid, mémoire de son arbre, état",
         sessions[0].get("id") == "sessionA" and sessions[0].get("pid") == 100
         and sessions[0].get("mo") == 850 and sessions[0].get("occupee") is False, str(sessions))
autres = lue.get("autres") or []
verifier("R4 hors session : les processus du service, le plus gros d'abord, nommés",
         [a.get("nom") for a in autres] == ["chrome", "python"] and autres[0].get("mo") == 900, str(autres))
verifier("R5 purge : au-delà de 7 jours le fichier part, en deçà il reste",
         not os.path.exists(vieux) and os.path.exists(recent))
maintenant[0] = datetime.datetime(2026, 12, 18, 10, 1, 0)
garde.passer()
verifier("R6 un deuxième passage ajoute une ligne au même fichier",
         len(open(fichier, encoding="utf-8").read().splitlines()) == 2)
verifier("R7 sous le seuil : rien de fermé, rien de refusé, personne de prévenu",
         not fourni.ferme and not garde.saturee() and alertes == [])

# ------------------------------------------------------------- la garde
reserve2 = reserve_acp.Reserve(inactivite=3600)
inactive, _, j1 = reserve2.prendre("inactive-01", "sig", lambda: FauxFournisseur(pid=100), True)
reserve2.rendre("inactive-01", j1)
occupee, _, j2 = reserve2.prendre("occupee-02", "sig", lambda: FauxFournisseur(pid=200), True)
# Ces premières prises « après redémarrage » marquent déjà le fil à reprendre :
# la marque est vidée ici, pour que G5 ne mesure que la fermeture par la garde.
reserve2.fil_a_reprendre("inactive-01")
reserve2.fil_a_reprendre("occupee-02")
racine2 = faux_systeme(service_mo=6000)
alertes2 = []
garde2 = garde_memoire.Garde(reserve2, donnees, seuil_mo=5000, pas=3600, jours=7,
                             prevenir=alertes2.append, racine=racine2,
                             horloge=lambda: datetime.datetime(2026, 12, 18, 11, 0, 0))
reserve2.garde = garde2
ligne = garde2.passer()
verifier("G1 au-delà du seuil : la session inactive est fermée, l'occupée jamais",
         inactive.ferme and not occupee.ferme, f"inactive={inactive.ferme} occupee={occupee.ferme}")
verifier("G2 la ligne nomme ce qui a été fermé", ligne.get("fermees") == ["inactive"], str(ligne))
verifier("G3 une fermeture vient d'avoir lieu : pas encore de refus", not garde2.saturee())
verifier("G4 le téléphone est prévenu, une fois, avec les chiffres",
         len(alertes2) == 1 and "5,9 Go" in alertes2[0] and "seuil 4,9 Go" in alertes2[0], str(alertes2))
_, avis, j3 = reserve2.prendre("inactive-01", "sig", lambda: FauxFournisseur(pid=300), True)
verifier("G5 la session fermée repart en disant pourquoi, et reprend le fil",
         avis is not None and "mémoire" in avis and reserve2.fil_a_reprendre("inactive-01"), str(avis))
reserve2.rendre("inactive-01", j3)
reserve2.oublier("inactive-01")
garde2.passer()
verifier("G6 toujours au-delà, plus rien à fermer : la garde refuse", garde2.saturee())
verifier("G7 le passage au refus prévient, lui aussi (relecture #344, 5)",
         len(alertes2) == 2 and "refusées" in alertes2[1], str(alertes2))
garde2.passer()
verifier("G7b toujours saturé : pas de troisième alerte", len(alertes2) == 2, str(alertes2))
try:
    reserve2.prendre("neuve-03", "sig", lambda: FauxFournisseur(pid=400), False)
    refus = None
except garde_memoire.MemoireSaturee as exc:
    refus = exc
verifier("G8 une session neuve est refusée par un message lisible, nommant la mémoire",
         isinstance(refus, FournisseurInjoignable) and "mémoire" in str(refus) and "Go" in str(refus), repr(refus))
reserve2.rendre("occupee-02", j2)
continue_, avis_c, j4 = reserve2.prendre("occupee-02", "sig", lambda: FauxFournisseur(pid=500), True)
verifier("G9 une session déjà ouverte continue malgré la saturation", continue_ is occupee and avis_c is None)
reserve2.rendre("occupee-02", j4)
courant2 = os.path.join(racine2, "sys", "fs", "cgroup", "app.slice", "obsia-ui.service", "memory.current")
os.remove(courant2)
garde2.passer()
verifier("G9b une lecture ratée garde l'état : le refus tient, aucune alerte (relecture #344, 6)",
         garde2.saturee() and len(alertes2) == 2, f"saturee={garde2.saturee()} {alertes2}")
changer_service(racine2, 4600)
garde2.passer()
verifier("G10 sous le seuil mais au-dessus de 90 % : le refus tient (pas de battement)", garde2.saturee())
changer_service(racine2, 4400)
garde2.passer()
verifier("G11 sous 90 % du seuil : le refus tombe", not garde2.saturee())
changer_service(racine2, 6000)
garde2.passer()
verifier("G12 un nouveau franchissement prévient de nouveau", len(alertes2) == 3, str(alertes2))
garde_aveugle = garde_memoire.Garde(reserve_acp.Reserve(inactivite=3600), donnees, seuil_mo=5000, pas=3600,
                                    jours=7, prevenir=alertes2.append, racine=vide)
ligne = garde_aveugle.passer()
verifier("G13 sans cgroup lisible : la ligne le dit (null), la garde ne refuse jamais",
         ligne.get("service_mo") is None and not garde_aveugle.saturee(), str(ligne))


def prevenir_qui_casse(texte):
    raise RuntimeError("ntfy en panne")


garde_casse = garde_memoire.Garde(reserve_acp.Reserve(inactivite=3600), donnees, seuil_mo=5000, pas=3600,
                                  jours=7, prevenir=prevenir_qui_casse, racine=faux_systeme(service_mo=6000))
with contextlib.redirect_stderr(io.StringIO()):
    try:
        garde_casse.passer()
        passe = True
    except Exception:
        passe = False
verifier("G14 une alerte qui échoue ne casse pas le passage", passe)

# ------------------------------------------------- la relecture de #344
# 1. Le cache de pages compte dans `memory.current`, et fermer une session ne
# le libère pas : la garde mesure la mémoire de travail (current − inactive_file).
reserve_c = reserve_acp.Reserve(inactivite=3600)
inactive_c, _, jc = reserve_c.prendre("cache-01", "sig", lambda: FauxFournisseur(pid=100), True)
reserve_c.rendre("cache-01", jc)
alertes_c = []
garde_c = garde_memoire.Garde(reserve_c, donnees, seuil_mo=5000, pas=3600, jours=7, prevenir=alertes_c.append,
                              racine=faux_systeme(service_mo=6000, cache_mo=2000))
ligne = garde_c.passer()
verifier("C1 6 Go dont 2 de cache : 4 Go de travail, rien de fermé, personne de prévenu",
         ligne.get("service_mo") == 4000 and not inactive_c.ferme and alertes_c == [], f"{ligne} {alertes_c}")
verifier("C2 le relevé dit l'anonyme et le cache (d'où venaient les 12,7 Go ?)",
         ligne.get("anon_mo") == 4000 and ligne.get("file_mo") == 2000, str(ligne))
verifier("C3 sans memory.stat : memory.current tel quel",
         garde_memoire.memoire_du_service(faux_systeme(service_mo=1200)) == 1200 * MO)

# 2. Un interrupteur, et la garde n'agit que sur le cgroup du service.
for nom, racine_i, seuil in (("I1 seuil 0 : la garde est coupée, le relevé continue",
                              faux_systeme(service_mo=6000), 0),
                             ("I2 un autre cgroup (lancé à la main) : la garde n'agit pas",
                              faux_systeme(service_mo=6000, unite="session-3.scope"), 5000)):
    reserve_i = reserve_acp.Reserve(inactivite=3600)
    inactive_i, _, ji = reserve_i.prendre("inter-01", "sig", lambda: FauxFournisseur(pid=100), True)
    reserve_i.rendre("inter-01", ji)
    alertes_i = []
    garde_i = garde_memoire.Garde(reserve_i, donnees, seuil_mo=seuil, pas=3600, jours=7,
                                  prevenir=alertes_i.append, racine=racine_i)
    ligne = garde_i.passer()
    garde_i.passer()
    verifier(nom, not inactive_i.ferme and not garde_i.saturee() and alertes_i == []
             and ligne.get("service_mo") == 6000 and ligne.get("garde") is False, f"{ligne} {alertes_i}")
verifier("I3 sur le cgroup du service, la ligne dit que la garde agit", garde_c.passer().get("garde") is True)

# 3. Un pas nul, négatif ou non fini ne fait pas tourner le fil à vide.
pas_lus = [garde_memoire.Garde(reserve_c, donnees, pas=p).pas for p in (0, -1, float("nan"), float("inf"), 0.2)]
verifier("P1 pas 0, -1, nan, inf → 60 s ; 0,2 reste", pas_lus == [60.0, 60.0, 60.0, 60.0, 0.2], str(pas_lus))

# 4. La purge tourne même quand l'écriture échoue (disque plein).
donnees_p = tempfile.mkdtemp(prefix="obsia-garde-purge-")
vieux_p = os.path.join(donnees_p, "memoire", "releve-2026-12-01.jsonl")
ecrire(vieux_p, "{}\n")
os.makedirs(os.path.join(donnees_p, "memoire", "releve-2026-12-18.jsonl"))  # l'écriture du jour échoue
garde_p = garde_memoire.Garde(reserve_acp.Reserve(inactivite=3600), donnees_p, seuil_mo=5000, pas=3600,
                              jours=7, racine=faux_systeme(service_mo=1000),
                              horloge=lambda: datetime.datetime(2026, 12, 18, 12, 0, 0))
with contextlib.redirect_stderr(io.StringIO()):
    garde_p.passer()
verifier("P2 écriture du jour en échec : le vieux relevé est purgé quand même", not os.path.exists(vieux_p))

# ------------------------------------------------------------- le branchement
racine_srv = tempfile.mkdtemp(prefix="obsia-garde-srv-")
coffre = os.path.join(racine_srv, "coffre")
os.makedirs(os.path.join(coffre, "OBSIA", "IA", "agents"))
ecrire(os.path.join(coffre, "OBSIA", "IA", "agents", "assistant.md"),
       "---\nname: assistant\ndescription: a\nread_only: false\n---\n\nFICHE.\n")
os.environ.update({"OBSIA_UI_TOKEN": "j", "OBSIA_VAULT_PATH": coffre, "OBSIA_UI_HOST": "127.0.0.1",
                   "OBSIA_UI_PORT": "0", "OBSIA_UI_DATA": os.path.join(racine_srv, "donnees"),
                   "OBSIA_UI_TERMINAL": "", "OBSIA_UI_RELEVE_PAS": "0.2", "OBSIA_UI_GARDE_MEMOIRE_MO": "777"})
from obsia_ui import config, server  # noqa: E402

with contextlib.redirect_stderr(io.StringIO()):
    srv = server.construire_serveur(config.charger())
threading.Thread(target=srv.serve_forever, daemon=True).start()
dossier_releve = os.path.join(racine_srv, "donnees", "memoire")
limite = time.monotonic() + 10
while time.monotonic() < limite and not (os.path.isdir(dossier_releve) and os.listdir(dossier_releve)):
    time.sleep(0.1)
releves = sorted(os.listdir(dossier_releve)) if os.path.isdir(dossier_releve) else []
premiere = {}
if releves:
    with open(os.path.join(dossier_releve, releves[-1]), encoding="utf-8") as f:
        premiere = json.loads(f.readline() or "{}")
verifier("B1 un serveur construit relève tout seul, au seuil réglé", premiere.get("seuil_mo") == 777, str(premiere))
srv.shutdown()
srv.server_close()
time.sleep(0.5)
avant = sum(1 for _ in open(os.path.join(dossier_releve, releves[-1]), encoding="utf-8")) if releves else 0
time.sleep(0.8)
apres = sum(1 for _ in open(os.path.join(dossier_releve, releves[-1]), encoding="utf-8")) if releves else 0
verifier("B2 le relevé s'arrête avec le serveur", releves and avant == apres, f"{avant} → {apres}")

print()
print("Toutes les vérifications passent." if not ECHECS else f"{len(ECHECS)} échec(s).")
sys.exit(1 if ECHECS else 0)
