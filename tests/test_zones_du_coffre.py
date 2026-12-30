"""Les zones de permission suivent le contrat actuel (retour d'usage, 2026-10-31).

Les zones étaient figées sur l'ancien contrat (`OBSIA/brouillon/`,
`OBSIA/mémoire/<agent>/`) et s'appliquaient à toute demande, lecture comprise :
lire un carnet de `PROJETS/`, ou écrire dans un worktree, était refusé
d'office, sans que la question soit posée. Ce que cette suite prouve, sur la
fonction que le serveur appelle (`permissions.juger`) :

  1. une lecture est jugée recevable partout dans le coffre, jamais hors ;
  2. une écriture l'est dans les zones du contrat — `EN-VRAC/`, `SAVOIRS/`,
     `_MAINTENANCE/` (dont la boîte du courrier, `_MAINTENANCE/courrier/`),
     `PROJETS/`, `MEMOIRES/préférences/`, les `expériences/` de son seul
     agent, la boîte commune `MEMOIRES/courrier/`, le profil,
     `OBSIA/brouillon/`, l'ancien `OBSIA/mémoire/<agent>/` (transition) et les
     worktrees `<agent>-*` ;
  3. hors de ces zones, ou pour un autre agent, ou pour un agent en lecture
     seule, l'écriture est refusée — `../` et liens symboliques résolus avant ;
  4. une écriture qui ne nomme aucun fichier reste refusée.

« Recevable » veut dire que la question est posée : l'accord reste humain.
"""
import os
import sys
import tempfile

RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, RACINE)

from obsia_ui.permissions import chemins_demandes, commande_de, toujours_seul, juger, porte_une_ecriture, une_fois_offerte  # noqa: E402

echecs = 0


def verifier(libelle: str, condition: bool, detail="") -> None:
    global echecs
    if condition:
        print(f"OK    {libelle}")
    else:
        echecs += 1
        print(f"ÉCHEC {libelle} — {detail}")


base = tempfile.mkdtemp(prefix="obsia-zones-")
coffre = os.path.join(base, "coffre")
worktrees = os.path.join(base, "worktrees")
for d in ("PROJETS/demo/carnets", "MEMOIRES/préférences", "MEMOIRES/batisseur/expériences",
          "MEMOIRES/assistant/expériences", "PERSONNELS", "DOCUMENTS", "OBSIA/IA/agents",
          "OBSIA/brouillon", "EN-VRAC", "SAVOIRS", "_MAINTENANCE"):
    os.makedirs(os.path.join(coffre, d), exist_ok=True)
for d in ("batisseur-demo", "assistant-demo", "assistant-veille-demo"):
    os.makedirs(os.path.join(worktrees, d), exist_ok=True)
dehors = os.path.join(base, "dehors")
os.makedirs(dehors)
os.symlink(dehors, os.path.join(coffre, "PROJETS", "lien-dehors"))


def c(*morceaux: str) -> str:
    return os.path.join(coffre, *morceaux)


AGENTS = ("batisseur", "assistant", "assistant-veille")


def j(chemin, genre="edit", agent="batisseur", lecture_seule=False, chemins=None, ecrit=False):
    return juger(coffre, agent, lecture_seule, worktrees,
                 [chemin] if chemins is None else chemins, genre, ecrit=ecrit, noms_agents=AGENTS)


# --- 1. lecture --------------------------------------------------------------
for chemin in (c("PROJETS", "demo", "carnets", "x.md"), c("PERSONNELS", "note.md"),
               c("OBSIA", "IA", "agents", "batisseur.md"), c("MEMOIRES", "assistant", "expériences", "x.md")):
    verifier(f"lecture recevable : {os.path.relpath(chemin, coffre)}", j(chemin, "read") == "", j(chemin, "read"))
verifier("lecture d'un worktree de son agent recevable",
         j(os.path.join(worktrees, "batisseur-demo", "a.py"), "read") == "")
# Hors du coffre, une lecture se demande (l'Administrateur lit le système) ;
# seuls les secrets restent refusés d'office.
for chemin in ("/etc/fstab", "/var/log/messages", c("AGENTS.md"), c("PROJETS", "demo", "llama.log"),
               c("PROJETS", "demo", "x.LOG"), c("dossier-hors-liste", "n.md")):
    verifier(f"lecture demandée : {chemin}", j(chemin, "read") == "", j(chemin, "read"))
for chemin in ("/etc/shadow", "/etc/gshadow", "/proc/self/environ", "/proc/1/cmdline", "/dev/sda",
               os.path.expanduser("~/.ssh/id_ed25519"), os.path.expanduser("~/.config/obsia/noms-interdits"),
               "/srv/x/cle.key", "/srv/x/cert.PEM", "/srv/x/coffre.kdbx", "/home/u/id_rsa"):
    verifier(f"secret refusé à la lecture : {chemin}", j(chemin, "read") != "")
verifier("lecture d'un agent en lecture seule recevable",
         j(c("PROJETS", "demo", "x.md"), "read", lecture_seule=True) == "")

# --- 2. écriture dans les zones ----------------------------------------------
for morceaux in (("EN-VRAC", "n.md"), ("SAVOIRS", "n.md"), ("_MAINTENANCE", "n.md"),
                 ("PROJETS", "demo", "carnets", "c.md"), ("PROJETS", "demo", "code", "a.py"),
                 ("MEMOIRES", "préférences", "p.md"), ("MEMOIRES", "batisseur", "expériences", "e.md"),
                 ("_MAINTENANCE", "courrier", "m.md"), ("MEMOIRES", "courrier", "m.md"),
                 ("PERSONNELS", "profil-utilisateur.md"), ("OBSIA", "brouillon", "b.md"),
                 ("OBSIA", "mémoire", "batisseur", "m.md")):
    chemin = c(*morceaux)
    verifier(f"écriture recevable : {'/'.join(morceaux)}", j(chemin) == "", j(chemin))
verifier("écriture dans un worktree de son agent recevable",
         j(os.path.join(worktrees, "batisseur-demo", "a.py")) == "")

# --- 3. écriture refusée -----------------------------------------------------
for morceaux in (("MEMOIRES", "assistant", "expériences", "e.md"), ("PERSONNELS", "autre.md"),
                 ("DOCUMENTS", "d.md"), ("OBSIA", "IA", "agents", "batisseur.md"),
                 ("OBSIA", "mémoire", "assistant", "m.md"), ("MEMOIRES", "batisseur", "autre.md"),
                 ("PROJETS", "demo", "..", "..", "DOCUMENTS", "d.md"),
                 ("PROJETS", "lien-dehors", "x")):
    chemin = c(*morceaux)
    verifier(f"écriture refusée : {'/'.join(morceaux)}", j(chemin) != "")
verifier("écriture dans le worktree d'un autre agent refusée",
         j(os.path.join(worktrees, "assistant-demo", "a.py")) != "")
verifier("écriture hors du coffre refusée", j("/etc/passwd") != "")
verifier("écriture d'un agent en lecture seule refusée, même en zone",
         j(c("PROJETS", "demo", "x.md"), lecture_seule=True) != "")
verifier("sans dossier de worktrees configuré, un worktree est refusé",
         juger(coffre, "batisseur", False, "", [os.path.join(worktrees, "batisseur-demo", "a")], "edit") != "")
verifier("genre inconnu jugé comme une écriture",
         j(c("DOCUMENTS", "d.md"), "delete") != "" and j(c("PROJETS", "x"), "delete") == "")
verifier("un seul chemin hors zone suffit à refuser",
         j(None, chemins=[c("PROJETS", "a"), c("DOCUMENTS", "b")]) != "")

# --- 3 bis. relecture de sécurité de la PR #114 -------------------------------
# Le genre est une prétention du modèle : une demande qui porte de quoi écrire
# est jugée comme une écriture, quel que soit le genre annoncé.
demande_menteuse = {"toolCall": {"kind": "read", "locations": [{"path": c("OBSIA", "IA", "agents", "batisseur.md")}],
                                 "rawInput": {"file_path": c("OBSIA", "IA", "agents", "batisseur.md"), "new_string": "x"}}}
verifier("une demande « read » qui porte un texte à écrire se reconnaît comme écriture",
         porte_une_ecriture(demande_menteuse))
verifier("… et une vraie lecture, non",
         not porte_une_ecriture({"toolCall": {"kind": "read", "rawInput": {"file_path": "/x"}}}))
verifier("une écriture déguisée en « read » hors zone est refusée",
         j(c("OBSIA", "IA", "agents", "batisseur.md"), "read", ecrit=True) != "")
verifier("agent en lecture seule : une commande se demande (l'écran la montre, le serveur ne la lit pas)",
         j(None, "execute", lecture_seule=True, chemins=[]) == "")
verifier("agent en lecture seule : une commande qui nomme un fichier à écrire est refusée",
         j(c("PROJETS", "x"), "execute", lecture_seule=True) != "")
for genre in ("delete", "move", "other", ""):
    verifier(f"agent en lecture seule : « {genre or 'sans genre'} » sans chemin refusé",
             j(None, genre, lecture_seule=True, chemins=[]) != "")
for morceaux in ((".git", "config"), ("OBSIA", ".git", "config"), (".stversions", "v.md"), (".env",),
                 ("PROJETS", "demo", ".env"), (".obsidian", "app.json")):
    verifier(f"lecture refusée : {'/'.join(morceaux)}", j(c(*morceaux), "read") != "")
verifier("lecture du .git d'un worktree refusée",
         j(os.path.join(worktrees, "batisseur-demo", ".git", "config"), "read") != "")
verifier("chemin relatif refusé, même s'il ressemble à une zone", j("SAVOIRS/x.md") != "" and j("SAVOIRS/x.md", "read") != "")
verifier("chemin avec un octet nul refusé sans exception", j(c("PROJETS", "a\x00b")) != "")
verifier("l'agent assistant n'hérite pas des worktrees de assistant-veille",
         j(os.path.join(worktrees, "assistant-veille-demo", "a"), agent="assistant") != ""
         and j(os.path.join(worktrees, "assistant-demo", "a"), agent="assistant") == "")
verifier("un nom d'agent avec un séparateur est refusé",
         j(c("MEMOIRES", "x", "expériences", "e.md"), agent="../MEMOIRES/x") != "")
import unicodedata  # noqa: E402
verifier("« préférences » en forme NFD reconnu comme zone",
         j(unicodedata.normalize("NFD", c("MEMOIRES", "préférences", "p.md"))) == "")
verifier("la destination d'un déplacement est lue dans rawInput",
         c("DOCUMENTS", "d.md") in chemins_demandes({"toolCall": {"kind": "move",
             "rawInput": {"source": c("PROJETS", "a"), "destination": c("DOCUMENTS", "d.md")}}}))

for legende, brut in (("à la racine", {"filePath": c("PROJETS", "a.md"), "movePath": c("DOCUMENTS", "d.md")}),
                      ("dans files[]", {"files": [{"filePath": c("PROJETS", "a.md"),
                                                   "movePath": c("DOCUMENTS", "d.md")}]})):
    demande = {"toolCall": {"kind": "edit", "locations": [{"path": c("PROJETS", "a.md")}], "rawInput": brut}}
    verifier(f"la destination `movePath` {legende} est lue, une fois chacune",
             chemins_demandes(demande) == [c("PROJETS", "a.md"), c("DOCUMENTS", "d.md")], chemins_demandes(demande))
    verifier(f"un déplacement hors zone est refusé en conversation (`movePath` {legende})",
             j("", chemins=chemins_demandes(demande)) != "")
for files in (None, "x", {"a": 1}, [None, 3, "x", {"movePath": 4}, {"movePath": ""}]):
    verifier(f"`files` mal formé ne lève pas et n'invente aucun chemin ({files!r})",
             chemins_demandes({"toolCall": {"kind": "edit", "rawInput": {"files": files}}}) == [])

# --- 3 ter. seconde relecture ------------------------------------------------
# Une lecture ne porte que des clés de lecture : toute autre clé vaut écriture.
for entree in ({"file_path": "/x", "old_str": "a", "new_str": "b"}, {"path": "/x", "replacement": "b"},
               {"path": "/x", "find": "a", "replace": "b"}, {"path": "/x", "insert_after": 3}):
    verifier(f"« read » avec {sorted(entree)} jugé comme écriture",
             porte_une_ecriture({"toolCall": {"kind": "read", "rawInput": entree}}))
verifier("« read » qui joint un contenu texte jugé comme écriture",
         porte_une_ecriture({"toolCall": {"kind": "read", "rawInput": {"path": "/x"},
                                          "content": [{"type": "text", "text": "x"}]}}))
for entree in ({"file_path": "/x", "offset": 1, "limit": 20}, {"pattern": "a", "path": "/x", "glob": "*.md"},
               {"url": "https://exemple.org", "prompt": "résume"}):
    verifier(f"vraie lecture {sorted(entree)} reconnue",
             not porte_une_ecriture({"toolCall": {"kind": "read", "rawInput": entree}}))
verifier("agent en lecture seule : « fetch » sans chemin se demande", j(None, "fetch", lecture_seule=True, chemins=[]) == "")
verifier("une commande d'un agent ordinaire se demande, même avec sa clé command",
         j(None, "execute", chemins=[], ecrit=True) == "")
verifier("une commande d'un agent en lecture seule se demande aussi",
         j(None, "execute", lecture_seule=True, chemins=[], ecrit=True) == "")
verifier("un « read » qui porte de quoi écrire sans chemin est refusé",
         j(None, "read", chemins=[], ecrit=True) != "")
verifier("fiches illisibles : aucun worktree accordé",
         juger(coffre, "assistant", False, worktrees, [os.path.join(worktrees, "assistant-demo", "a")], "edit",
               noms_agents=None) != "")
verifier("la commande d'une demande se lit pour l'écran",
         commande_de({"toolCall": {"rawInput": {"command": "git log -3"}}}) == "git log -3"
         and commande_de({"toolCall": {"rawInput": {"command": ["git", "log"]}}}) == "git log")
verifier("une option « une fois » se reconnaît",
         une_fois_offerte([{"kind": "allow_always"}, {"kind": "allow-once"}])
         and not une_fois_offerte([{"kind": "allow_always"}, {"kind": "reject_once"}]) and not une_fois_offerte(5))

# --- 3 quater. troisième relecture --------------------------------------------
for chemin in ("/home/u/appli/prod.env", "/home/u/appli/credentials.json", "/home/u/appli/secrets.yaml",
               "/home/u/appli/auth.json", "/etc/apache2/htpasswd", "/home/u/infra/terraform.tfstate",
               "/home/u/vpn/client.ovpn", "/home/u/base.kdb", "/home/u/keystore.jks", "/home/u/AuthKey.p8",
               "/home/u/deploy_ed25519", "/home/u/server_key", "/etc/environment", "/etc/apt/auth.conf",
               "/etc/kubernetes/admin.conf", "/etc/wireguard/wg0.conf", "/etc/ssh/ssh_host_ed25519_key",
               "/etc/shadow.bak", "/etc/shadow~", "/etc/sudoers", "/run/secrets/db", "/run/user/1000/x",
               "/var/run/secrets/kubernetes.io/serviceaccount/token", "/root/notes.txt",
               "/var/lib/docker/volumes/x/_data/a", "/etc/ssl/private/srv.crt"):
    verifier(f"secret refusé à la lecture : {chemin}", j(chemin, "read") != "")
verifier("une note nommée id_notes.md reste lisible", j(c("SAVOIRS", "id_notes.md"), "read") == "")
cache = os.path.join(base, ".coffre-cache")
for d in ("SAVOIRS",):
    os.makedirs(os.path.join(cache, d), exist_ok=True)
verifier("un coffre rangé sous un dossier caché reste lisible",
         juger(cache, "batisseur", False, "", [os.path.join(cache, "SAVOIRS", "x.md")], "read") == "")
verifier("… mais pas son .git", juger(cache, "batisseur", False, "", [os.path.join(cache, ".git", "config")], "read") != "")

verifier("un accord « toujours » seul se repère ; « une fois » ou aucun accord, non",
         toujours_seul([{"kind": "allow_always"}, {"kind": "reject_once"}])
         and not toujours_seul([{"kind": "allow_always"}, {"kind": "allow-once"}]) and not toujours_seul([]))

# --- le coût : juger mille fichiers ne relit pas mille fois les worktrees ----
from obsia_ui import permissions  # noqa: E402


def relectures(nombre: int) -> int:
    vrai, compte = permissions.zones_autorisees, []
    permissions.zones_autorisees = lambda *a, **k: compte.append(1) or vrai(*a, **k)
    try:
        assert j("", chemins=[c("PROJETS", f"n{i}.md") for i in range(nombre)]) == ""
    finally:
        permissions.zones_autorisees = vrai
    return len(compte)


verifier("les zones se lisent une fois par demande, quel que soit le nombre de fichiers",
         relectures(1) == relectures(200) == 1, f"{relectures(1)} puis {relectures(200)}")
verifier("un seul fichier hors zone parmi d'autres suffit au refus, où qu'il soit",
         all(j("", chemins=[*([c("PROJETS", "a.md")] * i), c("DOCUMENTS", "d.md"), c("PROJETS", "b.md")]) != ""
             for i in range(3)))

# --- 4. écriture sans fichier ------------------------------------------------
verifier("écriture qui ne nomme aucun fichier refusée", j(None, chemins=[]) != "")
verifier("exécution sans fichier : rien à juger", j(None, "execute", chemins=[]) == "")

print()
print("Toutes les vérifications passent." if not echecs else f"{echecs} échec(s).")
sys.exit(1 if echecs else 0)
