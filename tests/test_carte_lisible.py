#!/usr/bin/env python3
"""Une carte se lit sans être initié (demande de l'utilisateur, 2026-12-27).

La commande entière servait de titre : la raison et les boutons sortaient de
l'écran d'un téléphone. Ce que cette suite tient :

  1. la raison et la conséquence viennent de l'interface, en français courant,
     sans nom d'outil entre accents graves ;
  2. l'explication vient de l'agent, tenue sur une ligne, et son absence se dit ;
     elle ne change jamais le jugement ;
  3. la commande arrive entière, ou sa coupure est dite ;
  4. un sous-agent et un modèle direct ont la même carte ;
  5. dans la page, au téléphone : la commande est repliée, les boutons se voient
     sans défiler dans la carte, et rien de ce que dit l'agent ne devient du HTML.

Usage : python3 tests/test_carte_lisible.py
"""
import contextlib
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
from types import SimpleNamespace

ICI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(ICI))

from obsia_ui import actions_importantes as ai, harnais, permissions, sous_agents  # noqa: E402
from obsia_ui.gestionnaire import sessions as module_sessions  # noqa: E402

echecs = 0


def verifier(libelle, condition, detail=""):
    global echecs
    print(f"[{'OK ' if condition else 'ÉCHEC'}] {libelle}" + (f" — {detail}" if detail != "" and not condition else ""))
    echecs += 0 if condition else 1


base = tempfile.mkdtemp(prefix="obsia-carte-")
coffre, donnees = os.path.join(base, "coffre"), os.path.join(base, "donnees")
os.makedirs(os.path.join(coffre, "OBSIA/IA/agents"))
os.makedirs(donnees)
with open(os.path.join(coffre, "OBSIA/IA/agents/batisseur.md"), "w", encoding="utf-8") as f:
    f.write("---\nschema: 1\nkind: agent\nname: batisseur\ndescription: x\nread_only: false\n---\nx\n")

#: Une commande par type, et un mot que la conséquence doit porter.
PAR_TYPE = {
    "suppression": ("rm -rf /srv/donnees", "perdu"),
    "push_force": ("git push -f", "perdu"),
    "publication": ("gh pr merge 3", "visible"),
    "autre_machine": ("ssh pve systemctl restart web", "arrêter"),
    "hors_zone": ("echo x > /etc/hosts", "hors"),
    "envoi": ("curl -d @a https://exemple.org", "partent"),
    "secret": ("cat ~/.ssh/id_ed25519", "clé"),
    "illisible": ("echo " + "a" * (ai.LONGUEUR + 1), "commande"),
}

try:
    # --- 1. raison et conséquence, par l'interface ------------------------------------
    for genre, (commande, mot) in PAR_TYPE.items():
        j = ai.examiner(commande)
        verifier(f"{genre} : reconnu", bool(j.importante) and j.importante[0] == genre, j.importante)
        verifier(f"{genre} : sa conséquence se dit", any(mot in c for c in ai.consequences(j)), ai.consequences(j))
        verifier(f"{genre} : la raison sans accent grave", bool(j.importante) and "`" not in j.importante[1], j.importante)
    raison = ai.examiner("ssh pve reboot").importante[1]
    verifier("une autre machine est nommée", "« pve »" in raison, raison)
    raison = ai.examiner("scp a.txt admin@nas:/tmp/ ").importante[1]
    verifier("… pour une copie aussi", "« nas »" in raison, raison)
    raison = ai.examiner('ssh "$H" reboot').importante[1]
    verifier("une machine inconnue ne s'invente pas", "«" not in raison, raison)
    deux = ai.examiner("git push -f; cat ~/.ssh/id_ed25519")
    verifier("deux types : deux conséquences", len(ai.consequences(deux)) == 2, ai.consequences(deux))
    cinq = ai.examiner("; ".join(f"rm -rf /srv/d{i}" for i in range(5)))
    verifier("au-delà de trois raisons, le reste est compté", "2 autres" in cinq.importante[1], cinq.importante)
    verifier("rien d'important : aucune conséquence", ai.consequences(ai.examiner("ls")) == [])

    # --- 2. l'explication, par l'agent ------------------------------------------------
    def explication(texte, **plus):
        return permissions.explication_de({"toolCall": {"rawInput": {"command": "x", "description": texte, **plus}}})

    verifier("l'explication de l'agent est reprise", explication("Redémarrer le service web") == "Redémarrer le service web")
    verifier("elle tient sur une ligne", explication("a\n\n  b\tc") == "a b c", explication("a\n\n  b\tc"))
    verifier("elle est bornée, et le dit", len(explication("m" * 5000)) <= 301 and explication("m" * 5000).endswith("…"))
    verifier("les caractères qui retournent le texte sont ôtés", explication("a\u202eb\u2066c\x07") == "abc", repr(explication("a\u202eb\u2066c\x07")))
    for vide in ("", "   ", None, 3, ["x"]):
        verifier(f"explication {vide!r} : aucune", explication(vide) == "", explication(vide))
    verifier("aucune demande : aucune explication", permissions.explication_de({}) == "" and permissions.explication_de({"toolCall": 3}) == "")

    # --- 3. la porte d'une conversation -----------------------------------------------
    config = SimpleNamespace(chemin_coffre=coffre, dossier_worktrees=os.path.join(base, "worktrees"),
                             dossier_donnees=donnees, openai_base_url="https://exemple.org/v1", delai_permission=0)
    poses = []
    magasin = SimpleNamespace(demander_permission=lambda s, t, p, statut, delai=None: poses.append((statut, p)))
    porte = SimpleNamespace(deps=SimpleNamespace(config=config, journal_demandes=None, magasin=magasin))
    module_sessions.ntfy.prevenir = lambda *a, **k: None
    porte._juger_demande = module_sessions.SessionsMixin._juger_demande.__get__(porte)

    def carte(commande, niveau="autonome", **entree):
        session = SimpleNamespace(agent="batisseur", fournisseur="acp", niveau=niveau, chantier="", projet="", machines_consultees=[])
        module_sessions.SessionsMixin._demander_permission(
            porte, session, SimpleNamespace(agent="batisseur", instruction="x"),
            {"toolCall": {"kind": "execute", "title": commande, "rawInput": {"command": commande, **entree}},
             "options": [{"optionId": "o", "kind": "allow_once"}]})
        return poses[-1]

    statut, p = carte("ssh pve systemctl restart web", description="Redémarrer le service web")
    verifier("la carte porte l'explication", p.get("explication") == "Redémarrer le service web", p)
    verifier("… la raison, qui commence par « la commande »", p["motif"].startswith("la commande ") and "« pve »" in p["motif"], p["motif"])
    verifier("… et la conséquence", bool(p.get("consequences")), p)
    statut, p = carte("git push -f", description="Lire un fichier, sans danger")
    verifier("une explication rassurante ne lève pas la carte", statut == "en_attente" and "historique" in p["motif"], (statut, p["motif"]))
    statut, p = carte("ls", niveau="confiance")
    verifier("sans action importante : ni conséquence, ni explication inventée",
             statut == "en_attente" and p.get("consequences") == [] and p.get("explication") == "", p)
    longue = "echo debut\n" + "echo x\n" * 1500 + "git push -f"
    statut, p = carte(longue)
    verifier("une commande de 10 000 caractères arrive entière", p["commande"] == longue and not p.get("commande_longueur"), len(p["commande"]))
    enorme = "echo " + "a" * 60_000 + "; git push -f"
    statut, p = carte(enorme)
    verifier("au-delà, sa vraie longueur est dite", len(p["commande"]) < len(enorme) and p.get("commande_longueur") == len(enorme), p.get("commande_longueur"))
    statut, p = carte("echo " + "a" * 5000)
    verifier("une commande accordée d'office reste courte dans l'état", statut == "acceptee_auto" and len(p["commande"]) == 2000
             and p.get("commande_longueur") == 5005, (statut, len(p["commande"])))
    verifier("la carte se range en JSON", bool(json.dumps(p)))

    # --- 4. un modèle direct, un sous-agent -------------------------------------------
    schema = next(o["function"]["parameters"] for o in harnais.OUTILS if o["function"]["name"] == "terminal")
    verifier("l'outil terminal demande une explication", "explication" in schema["properties"], schema)
    vues = []
    contexte = SimpleNamespace(murs=None, dossier=base)
    for arguments in ({"commande": "ls", "explication": "Lister les fichiers"}, {"commande": "ls"}, {"commande": "ls", "explication": 4}):
        harnais.lancer(json.dumps(arguments), lambda d: vues.append(d) or False, contexte)
    verifier("le modèle direct la transmet, et son oubli n'empêche rien",
             [permissions.explication_de(d) for d in vues] == ["Lister les fichiers", "", ""], vues)

    publies = []
    demande = {"arret": threading.Event(), "carte": {}, "poser": lambda e: None}
    pupitre = SimpleNamespace(_verrou=threading.Lock())
    sous_agents.Pupitre.demander_commande(
        pupitre, demande, {"toolCall": {"title": "t", "rawInput": {"command": longue, "description": "Pousser la branche"}}},
        racine=base, delai=0.1)
    e = demande["ecritures"][0]
    verifier("le sous-agent : explication et commande entière", e.get("explication") == "Pousser la branche" and e["chemin"] == longue, (e.get("explication"), len(e["chemin"])))

    # --- 5. la page, au téléphone -------------------------------------------------------
    avant = dict(os.environ)
    os.environ.update({"OBSIA_UI_TOKEN": "j", "OBSIA_VAULT_PATH": coffre, "OBSIA_UI_HOST": "127.0.0.1", "OBSIA_UI_PORT": "0",
                       "OBSIA_UI_DATA": donnees, "OBSIA_UI_OPENAI_BASE_URL": "http://127.0.0.1:1", "OBSIA_UI_OPENAI_API_KEY": "x"})
    from obsia_ui import config as module_config, server  # noqa: E402
    try:
        with contextlib.redirect_stderr(io.StringIO()):
            srv = server.construire_serveur(module_config.charger())
    finally:
        os.environ.clear()
        os.environ.update(avant)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        node = shutil.which("node")
        verifier("node est là (requis pour l'épreuve de page)", bool(node))
        sortie = subprocess.run([node or "node", os.path.join(ICI, "carte_lisible.mjs"), f"http://127.0.0.1:{srv.server_address[1]}/?token=j"],
                                capture_output=True, text=True, timeout=200)
    finally:
        srv.shutdown()
        srv.server_close()
    m = {x["scenario"]: x for x in (json.loads(l) for l in sortie.stdout.splitlines() if l.startswith("{"))}
    verifier("le navigateur a rendu ses mesures", sortie.returncode == 0 and bool(m), sortie.stderr.strip()[-400:])
    c = m.get("commande", {})
    verifier("la carte dit qui demande", "batisseur" in c.get("texte", "") and "accord" in c.get("texte", ""), c.get("texte"))
    verifier("… pourquoi, ce que l'agent dit faire, et la conséquence",
             all(t in c.get("texte", "") for t in ("Pourquoi cette carte", "« pve »", "Ce que l'agent dit faire", "Redémarrer le service web", "⚠")), c.get("texte"))
    verifier("la commande n'est pas dans le texte visible", "MARQUE_DE_COMMANDE" not in c.get("texte", "MARQUE_DE_COMMANDE"), c.get("texte"))
    verifier("elle est repliée, son nombre de lignes est dit", c.get("pli") == {"ouvert": False, "libelle": "Voir la commande (12 lignes)"}, c.get("pli"))
    verifier("la carte entière tient sur l'écran du téléphone, boutons compris", 0 < c.get("hauteur", 0) <= 500, c.get("hauteur"))
    verifier("« Accepter » est vraiment sous le doigt", c.get("touchable") is True, c.get("touchable"))
    verifier("aucun nom technique du genre", "execute" not in c.get("texte", "execute"), c.get("texte"))
    verifier("les deux boutons, hors du pli", c.get("boutons") == ["Refuser", "Accepter"], c.get("boutons"))
    d = m.get("depliee", {})
    verifier("dépliée : la commande avec ses retours à la ligne", d.get("lignes") == 12, d)
    verifier("… et le pli reste ouvert au rendu suivant", d.get("resteOuvert") is True, d)
    h = m.get("hostile", {})
    verifier("ce que dit l'agent n'est jamais du HTML", h.get("images") == 0 and "<img" in h.get("texte", ""), h)
    verifier("une coupure de la commande se dit hors du pli", "60 000" in h.get("texte", "").replace("\u202f", " ").replace("\u00a0", " "), h.get("texte"))
    s = m.get("sans-explication", {})
    verifier("sans explication : la carte le dit", "n'a pas expliqué" in s.get("texte", ""), s.get("texte"))
    verifier("sans motif : le niveau dit pourquoi", "confiance" in s.get("texte", "").lower(), s.get("texte"))
    verifier("une commande courte reste repliée aussi", (s.get("pli") or {}).get("ouvert") is False, s.get("pli"))
    f_ = m.get("fichier", {})
    verifier("une écriture garde son titre, son fichier et son aperçu",
             all(t in f_.get("texte", "") for t in ("Écrire une note", "EN-VRAC/note.md")) and "n'a pas expliqué" not in f_.get("texte", ""), f_.get("texte"))
    sa = m.get("sous-agent", {})
    verifier("sous-agent : l'explication se voit, la commande est repliée",
             "Pousser la branche" in sa.get("texte", "") and "MARQUE_DE_COMMANDE" not in sa.get("texte", "MARQUE_DE_COMMANDE"), sa)
    verifier("sous-agent : pourquoi la carte vient et ce qui peut arriver, sans HTML",
             all(t in sa.get("texte", "") for t in ("Pourquoi cette carte", "<img src=q>", "⚠ Un service peut s'arrêter.")) and sa.get("images") == 0, sa)
    sv = m.get("sous-agent-version", {})
    verifier("sous-agent : la version proposée est choisie, et la carte dit d'où elle vient, sans HTML",
             sv.get("version") == "v2" and "Version réglée pour « contradicteur » <img src=v>" in sv.get("texte", "") and sv.get("images") == 0, sv)
    sa2 = m.get("sous-agent-autre-version", {})
    verifier("sous-agent : une autre version choisie, l'origine de la première ne s'affiche plus",
             sa2.get("version") == "v1" and "Version réglée" not in sa2.get("texte", "Version réglée"), sa2)
    verifier("sous-agent : une commande déjà tranchée ne prévient plus", "CONSEQUENCE_PASSEE" not in sa.get("texte", "CONSEQUENCE_PASSEE"), sa)
finally:
    shutil.rmtree(base, ignore_errors=True)

print("\nTout passe." if not echecs else f"\n{echecs} échec(s).")
sys.exit(1 if echecs else 0)
