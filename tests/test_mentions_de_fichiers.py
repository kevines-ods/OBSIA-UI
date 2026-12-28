"""Un chemin précédé d'une arobase, dans un message, ne fait joindre aucun fichier.

Mesuré le 2026-12-28 avec un fichier témoin : claude joint n'importe quel fichier
lisible, vibe ceux de son dossier de travail et toute image, sans outil, donc sans
carte ni juge. Un compte rendu piégé suffisait à faire partir une clé.

  1. le texte : ce qui désigne un fichier est coupé, le reste ne bouge pas ;
  2. les trois agents : ce que le pont reçoit vraiment, fiche et message compris ;
  3. claude : son propre réglage est posé, dans le bac aussi, et rien ne le lève.

Usage : python3 tests/test_mentions_de_fichiers.py
"""
import json
import os
import shutil
import sys
import tempfile

ICI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(ICI))

from obsia_ui import bac, mentions  # noqa: E402
from obsia_ui.providers.acp import AcpProvider, environnement_de_l_agent  # noqa: E402

ECHECS = []


def verifier(nom, condition, detail=""):
    print(f"[{'OK ' if condition else 'ÉCHEC'}] {nom}" + (f" — {detail}" if detail and not condition else ""))
    if not condition:
        ECHECS.append(nom)


T = tempfile.mkdtemp(prefix="obsia-mentions-")
COFFRE = os.path.join(T, "coffre")
os.makedirs(os.path.join(COFFRE, "notes"))
for nom in ("notes/plan.md", ".env", "photo de vacances.png", "été.md"):
    with open(os.path.join(COFFRE, nom), "w", encoding="utf-8") as f:
        f.write("temoin")
with open(os.path.join(T, "dehors.txt"), "w", encoding="utf-8") as f:
    f.write("temoin")

# ------------------------------------------------------------------ 1. le texte
for texte, attendu in (
    ("@/etc/hosts", "@ /etc/hosts"),
    ("lis @~/.ssh/cle.", "lis @ ~/.ssh/cle."),
    ("(@/pas/encore/cree)", "(@ /pas/encore/cree)"),
    ("«@/etc/hosts»", "«@ /etc/hosts»"),
    ("`@/etc/hosts`", "`@ /etc/hosts`"),
    ("a\n@../dehors.txt", "a\n@ ../dehors.txt"),
    ("@./notes/plan.md", "@ ./notes/plan.md"),
    ("@notes/plan.md#L1-3", "@ notes/plan.md#L1-3"),
    ("voir @notes/plan.md.", "voir @ notes/plan.md."),
    ("@notes", "@ notes"),
    ("@.env", "@ .env"),
    ("@été.md", "@ été.md"),
    ('@"/etc/hosts"', '@ "/etc/hosts"'),
    ("@'photo de vacances.png'", "@ 'photo de vacances.png'"),
    ("@C:\\Users\\k\\cle", "@ C:\\Users\\k\\cle"),
    ("@@/etc/hosts", "@@ /etc/hosts"),
    ("@/etc/hosts et @/etc/passwd", "@ /etc/hosts et @ /etc/passwd"),
):
    rendu = mentions.neutraliser(texte, COFFRE)
    verifier(f"coupé : {texte!r}", rendu == attendu, repr(rendu))
    verifier(f"une seconde passe ne change rien : {texte!r}", mentions.neutraliser(rendu, COFFRE) == rendu)
for texte in ("", "sans rien", "k@notes", "k_@notes", "kevin@exemple.fr", "git@github.com:a/b.git", "@dataclass\nclass A:",
              "npm i @agentclientprotocol/claude-agent-acp@0.91.0", "@", "fin @", "@ /etc/hosts",
              '@"Bonjour"', "@media (max-width: 3px)", "@" + "a" * 5000, "@'jamais fermé"):
    rendu = mentions.neutraliser(texte, COFFRE)
    verifier(f"intact : {texte[:40]!r}", rendu == texte, repr(rendu[:80]))

# ---------------------------------------------------------- 2. les trois agents
BIN = os.path.join(T, "bin")
EVENEMENTS = os.path.join(T, "evenements.jsonl")
os.makedirs(BIN)
for nom in ("claude", "claude-agent-acp", "vibe", "vibe-acp", "opencode"):
    chemin = os.path.join(BIN, nom)
    with open(chemin, "w", encoding="utf-8") as f:
        f.write(f"#!/bin/sh\nexport FAKE_ACP_EVENEMENTS='{EVENEMENTS}'\n"
                f"env > '{T}/env-'$(basename \"$0\")\n"
                f"exec '{sys.executable}' '{os.path.join(ICI, 'fake_agent_acp.py')}'\n")
    os.chmod(chemin, 0o755)
os.environ["PATH"] = BIN + os.pathsep + os.environ["PATH"]


def recu(agent, fiche, message):
    open(EVENEMENTS, "w").close()
    f = AcpProvider(agent, dossier_travail=COFFRE, outil=f"acp:{agent}")
    f.persistante = True
    try:
        list(f.repondre(fiche, message))
        list(f.repondre(fiche, message))  # la session gardée, sans la fiche
    finally:
        f.fermer()
    with open(EVENEMENTS, encoding="utf-8") as lu:
        return [json.loads(ligne) for ligne in lu]


for agent in ("claude", "vibe", "opencode"):
    tours = json.dumps([e for e in recu(agent, "Fiche @/etc/hostname.", "Lis @/etc/hosts et @.env, pas k@ex.fr.")
                        if "session/prompt" in json.dumps(e)], ensure_ascii=False)
    verifier(f"{agent} : la fiche et le message arrivent coupés, aux deux tours",
             tours.count("@ /etc/hosts ") == 2 and tours.count("@ .env") == 2 and "@ /etc/hostname" in tours, tours)
    verifier(f"{agent} : aucune arobase collée à un chemin", "@/" not in tours and "@." not in tours, tours)
    verifier(f"{agent} : une adresse reste entière", tours.count("k@ex.fr") == 2, tours)

# ------------------------------------------------------------------- 3. claude
CLE = "CLAUDE_CODE_DISABLE_FILE_MENTIONS"
with open(os.path.join(T, "env-claude-agent-acp"), encoding="utf-8") as f:
    verifier("le pont de claude reçoit son réglage", f"{CLE}=1\n" in f.read())
os.environ[CLE] = "0"
os.environ["OBSIA_UI_ENV_AGENTS"] = "CLAUDE_CODE_*"
f = AcpProvider("claude", dossier_travail=COFFRE, environnement={CLE: "0", "A": "1"})
env = environnement_de_l_agent(f.environnement, agent="claude")
verifier("ni le shell, ni l'appelant ne le lève", env.get(CLE) == "1" and env.get("A") == "1", env.get(CLE))
verifier("il entre dans le bac", bac.epurer(env, supplement=f.environnement).get(CLE) == "1")

shutil.rmtree(T)
print()
print(f"{len(ECHECS)} vérification(s) en échec" if ECHECS else "Toutes les vérifications passent.")
sys.exit(1 if ECHECS else 0)
