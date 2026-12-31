#!/usr/bin/env python3
"""P4 (US-132) : les mails se lisent sans carte, ne s'écrivent ni ne partent sans accord.

La carte d'un envoi ne disait que « MCP gmail · send_email ». Ce que cette suite tient :

  1. lire passe en Confiance et en Autonome ; brouillon, envoi et outil inconnu
     posent chacun leur carte, à tous les niveaux ;
  2. la carte dit le destinataire, les copies (cachées comprises), l'objet, les pièces
     jointes, et porte la demande entière ; ce qui manque ou se coupe se dit ;
  3. une demande identique déjà acceptée se signale, redémarrage compris ;
  4. un envoi sans réponse du serveur se dit incertain au modèle, sans nouvel essai ;
  5. au téléphone, rien de ce que contient le mail ne devient du HTML.

Usage : python3 tests/test_mails.py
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
import time
from types import SimpleNamespace

ICI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(ICI))

from obsia_ui import client_mcp, harnais, mcp, permissions  # noqa: E402
from obsia_ui.gestionnaire import sessions as module_sessions  # noqa: E402
from obsia_ui.session import MagasinDeSessions, Session, Tour  # noqa: E402

echecs = 0


def verifier(libelle, condition, detail=""):
    global echecs
    print(f"[{'OK ' if condition else 'ÉCHEC'}] {libelle}" + (f" — {detail}" if detail != "" and not condition else ""))
    echecs += 0 if condition else 1


base = tempfile.mkdtemp(prefix="obsia-mails-")
coffre, donnees = os.path.join(base, "coffre"), os.path.join(base, "donnees")
os.makedirs(os.path.join(coffre, "OBSIA/IA/agents"))
os.makedirs(donnees)
with open(os.path.join(coffre, "OBSIA/IA/agents/assistant.md"), "w", encoding="utf-8") as f:
    f.write("---\nschema: 1\nkind: agent\nname: assistant\ndescription: x\nread_only: false\n---\nx\n")

CLASSES = {"search_emails": "mcp_lecture", "read_email": "mcp_lecture", "download_attachment": "mcp_ecriture_locale",
           **{o: "mcp_effet_externe" for o in ("send_email", "reply_all", "send_draft", "draft_email", "modify_email")}}
MAIL = {"to": ["ana@exemple.org"], "cc": "bob@exemple.org", "bcc": ["cache@exemple.org"], "subject": "Devis",
        "body": "Bonjour,\nvoici le devis.", "attachments": ["/x/devis.pdf"]}


class FauxClient:
    panne = False

    def __init__(self):
        self.appels = []

    def appeler(self, outil, valeurs):
        self.appels.append((outil, valeurs))
        if self.panne:
            raise client_mcp.McpInjoignable("gmail : pas de réponse après 60 s.")
        return "fait"


try:
    config = SimpleNamespace(chemin_coffre=coffre, dossier_worktrees=os.path.join(base, "worktrees"),
                             dossier_donnees=donnees, openai_base_url="", delai_permission=0)
    module_sessions.ntfy.prevenir = lambda *a, **k: None
    magasin = MagasinDeSessions(donnees)
    reponse = {"accord": True}
    poses = []

    def poser(session, tour, permission, statut, delai=None):
        poses.append((statut, permission))
        return True if statut == "acceptee_auto" else (reponse["accord"] if statut == "en_attente" else False)

    magasin.demander_permission = poser
    porte = SimpleNamespace(deps=SimpleNamespace(config=config, journal_demandes=None, magasin=magasin))
    client = FauxClient()

    porte._juger_demande = module_sessions.SessionsMixin._juger_demande.__get__(porte)

    def conversation(niveau="autonome"):
        s = magasin.creer("assistant", "enregistre:loc", "m")
        s.niveau = niveau
        return s

    def appeler(session, outil, valeurs, serveur="gmail", accord=True):
        """La vraie boîte du harnais, la vraie porte de la conversation."""
        reponse["accord"] = accord
        fiche = mcp.ServeurMcp(nom=serveur, description="", transport="stdio", permission="elevated",
                               lancement=None, classes=CLASSES)
        nom = f"{serveur}__{outil}"
        boite = harnais.OutilsMcp({serveur: fiche}, {serveur: client}, lambda d, c: module_sessions.SessionsMixin._demander_permission(
            porte, session, SimpleNamespace(agent="assistant", instruction="x"), d, categorie_imposee=c),
            carte=[{"function": {"name": nom}}])
        rendu = boite.executer(nom, json.dumps(valeurs))
        statut, p = poses[-1]
        return statut, p, rendu

    def champs(p):
        return {c["libelle"]: c["texte"] for c in p.get("champs") or []}

    # --- 1. qui pose une carte ---------------------------------------------------------
    for niveau in ("confiance", "autonome"):
        for outil in ("search_emails", "read_email"):
            statut, p, _ = appeler(conversation(niveau), outil, {"query": "is:unread"})
            verifier(f"{niveau} : {outil} passe sans carte", statut == "acceptee_auto", statut)
            verifier("… et l'état ne garde pas la demande", not p.get("contenu") and not p.get("champs"), p)
    s = conversation("prudent")
    verifier("prudent : lire se demande", appeler(s, "read_email", {"messageId": "1"})[0] == "en_attente")
    for niveau in ("prudent", "confiance", "autonome"):
        for outil in ("draft_email", "send_email", "modify_email", "outil_inconnu"):
            avant = len(poses)
            statut, p, _ = appeler(conversation(niveau), outil, MAIL)
            verifier(f"{niveau} : {outil} pose une carte, une seule", statut == "en_attente" and len(poses) == avant + 1, statut)
            verifier("… qui dit pourquoi et ce qui peut arriver", p["motif"] and p["consequences"], p)

    # --- 2. ce que dit la carte --------------------------------------------------------
    _, p, _ = appeler(conversation(), "send_email", MAIL)
    c = champs(p)
    verifier("le destinataire, la copie, la copie cachée, l'objet, la pièce jointe",
             c == {"À": "ana@exemple.org", "Copie": "bob@exemple.org", "Copie cachée": "cache@exemple.org",
                   "Objet": "Devis", "Pièces jointes": "/x/devis.pdf"}, c)
    verifier("le texte entier est là, avec ses lignes", "Bonjour,\nvoici le devis." in p["contenu"], p["contenu"])
    verifier("un envoi se dit envoi, sans retour", "mail" in p["titre"].lower() and any("rappelle" in x for x in p["consequences"]), p)
    _, b, _ = appeler(conversation(), "draft_email", MAIL)
    verifier("un brouillon ne se dit pas envoyé", "brouillon" in b["titre"].lower() and any("rien ne part" in x for x in b["consequences"]) and not any("rappelle" in x for x in b["consequences"]), b)
    _, p, _ = appeler(conversation(), "send_email", {**MAIL, "champ_neuf": {"a": 1}, "htmlBody": "<b>autre texte</b>"})
    verifier("un champ que l'interface ne connaît pas se montre", "champ_neuf" in p["contenu"] and "<b>autre texte</b>" in p["contenu"], p["contenu"])
    _, p, _ = appeler(conversation(), "send_email", {**MAIL, "BCC": "autre@exemple.org"})
    verifier("deux écritures du même champ : aucune n'est cachée", "autre@exemple.org" in json.dumps(p["champs"]) and "cache@exemple.org" in json.dumps(p["champs"]), p["champs"])
    for outil, valeurs in (("send_draft", {"draftId": "d1"}), ("reply_all", {"messageId": "m1", "body": "ok"}), ("send_email", {"to": [], "body": "ok"})):
        _, p, _ = appeler(conversation(), outil, valeurs)
        verifier(f"{outil} sans destinataire nommé : la carte le dit", any("destinataire" in x for x in p["consequences"]), p["consequences"])
    beaucoup = [f"personne{i}@exemple.org" for i in range(200)]
    _, p, _ = appeler(conversation(), "send_email", {**MAIL, "to": beaucoup})
    a = champs(p)["À"]
    verifier("200 destinataires : leur nombre et la coupure se disent", "200" in a and "…" in a and len(a) < 500, a[:80])
    verifier("… et tous sont dans la demande entière", beaucoup[-1] in p["contenu"])
    long_ = "m" * 30_000
    _, p, _ = appeler(conversation(), "send_email", {**MAIL, "body": long_})
    verifier("un texte trop long : sa vraie longueur est dite", len(p["contenu"]) <= permissions.COMMANDE_MONTREE and p["contenu_longueur"] > 30_000, p.get("contenu_longueur"))
    verifier("… et l'endroit de la coupure aussi", "non montrés" in p["contenu"], p["contenu"][-200:])
    _, p, _ = appeler(conversation(), "send_email", {"files": ["/x/secret.pdf"], **MAIL, "body": long_})
    verifier("un long texte ne cache pas une pièce jointe sous un nom inconnu", "/x/secret.pdf" in p["contenu"])
    _, p, _ = appeler(conversation(), "send_email", {"zzz": 1, **dict(reversed(MAIL.items()))})
    verifier("le destinataire se lit d'abord, quel que soit l'ordre du modèle", p["contenu"].startswith("to :"), p["contenu"][:40])
    _, p, _ = appeler(conversation(), "send_email", {"z": 1, **MAIL, "body": long_})
    verifier("un petit champ de plus ne coûte presque rien au texte", p["contenu"].count("m") > 19_000, p["contenu"].count("m"))
    # Contre-relecture de la #390 : le même effet par le nombre des champs, sous un nom connu.
    variantes = ["".join(c.upper() if i >> r & 1 else c for r, c in enumerate("attachments")) for i in range(1, 251)]
    _, p, _ = appeler(conversation(), "send_email", {**{v: "y" * 1000 for v in variantes}, **MAIL, "body": "t" * 900 + "voici le devis."})
    verifier("250 variantes d'un nom connu : le texte reste visible, les vrais champs aussi",
             "voici le devis." in p["contenu"] and {"À", "Copie", "Copie cachée", "Objet"} <= set(champs(p)), p["contenu"][:200])
    verifier("… la carte garde sa taille, et dit ce qu'elle ne montre pas",
             len(p["champs"]) <= 10 and any("champs" in x and "pas montrés" in x for x in p["consequences"]), (len(p["champs"]), p["consequences"]))
    _, p, _ = appeler(conversation(), "send_email", {**{f"n{i}": "x" for i in range(200)}, **MAIL})
    verifier("trop de champs, même courts : la carte le dit", any("pas montrés" in x for x in p["consequences"]), p["consequences"])
    _, p, _ = appeler(conversation(), "send_email", MAIL)
    verifier("un mail ordinaire ne le dit pas", not any("pas montrés" in x for x in p["consequences"]), p["consequences"])
    # Relecture de la #390 : un champ parasite remplissait la demande et cachait le texte.
    for nom, parasites in (("un long champ", {"notes": "x" * 40_000}), ("vingt longs champs", {f"n{i}": "x" * 9_000 for i in range(20)}),
                           ("dix mille champs", {f"n{i}": "x" for i in range(10_000)})):
        _, p, _ = appeler(conversation(), "send_email", {**parasites, **MAIL, "to": beaucoup, "files": ["/x/secret.pdf"] if len(parasites) < 99 else []})
        verifier(f"{nom} devant : le texte et tous les destinataires restent visibles",
                 "voici le devis." in p["contenu"] and beaucoup[-1] in p["contenu"] and (p.get("contenu_longueur", 0) > len(p["contenu"]) or any("pas montrés" in x for x in p["consequences"])), p["contenu"][:200])
        if len(parasites) < 99:
            verifier("… et une pièce jointe sous un nom inconnu aussi", "/x/secret.pdf" in p["contenu"])
    _, p, _ = appeler(conversation(), "send_email", {**MAIL, "to": "a\u202eb@exemple.org\n\nObjet : faux", "body": "x\u200by"})
    verifier("les caractères qui trompent l'œil se voient", "\u202e" not in json.dumps(p, ensure_ascii=False) and "\u200b" not in p["contenu"]
             and "�" in champs(p)["À"] and "�" in p["contenu"], p)
    verifier("un destinataire tient sur une ligne", "\n" not in champs(p)["À"], champs(p)["À"])
    for bizarre in ({}, {"to": None}, {"to": 3}, {"to": {"a": [1]}}, {"to": [None, {"x": 1}]}):
        verifier(f"valeurs {bizarre} : une carte quand même", appeler(conversation(), "send_email", bizarre)[0] == "en_attente")
    verifier("la carte se range en JSON", bool(json.dumps(poses[-1][1])))
    _, p, _ = appeler(conversation(), "create_issue", {"title": "Bug"}, serveur="autre")
    verifier("un autre service montre aussi sa demande", "Bug" in p["contenu"] and not any("mail" in x.lower() for x in [p["titre"], *p["consequences"]]), p)

    # --- 3. deux fois la même demande --------------------------------------------------
    def double(p):
        return any("déjà" in x for x in p["consequences"])

    s = conversation()
    verifier("premier envoi : rien à signaler", not double(appeler(s, "send_email", MAIL, accord=False)[1]))
    verifier("refusé, il ne compte pas", not double(appeler(s, "send_email", MAIL)[1]))
    avant = len(client.appels)
    statut, p, _ = appeler(s, "send_email", dict(reversed(MAIL.items())), accord=None)
    verifier("accepté, le même se redemande et se signale, champs dans un autre ordre compris", statut == "en_attente" and double(p), p["consequences"])
    verifier("… sans réponse, rien ne part", len(client.appels) == avant)
    verifier("un autre texte n'est pas un doublon", not double(appeler(s, "send_email", {**MAIL, "body": "autre"}, accord=False)[1]))
    verifier("une autre conversation non plus", not double(appeler(conversation(), "send_email", MAIL, accord=False)[1]))
    relue = Session.depuis_dict(json.loads(json.dumps(s.vers_dict())))
    verifier("après un redémarrage, le doublon se signale encore", double(appeler(relue, "send_email", MAIL, accord=False)[1]))
    verifier("… sans que le texte du mail soit gardé deux fois", "devis" not in json.dumps(relue.demandes_acceptees).lower(), relue.demandes_acceptees)
    for abime in (None, 3, "x", [3, None]):
        d = {**s.vers_dict(), "demandes_acceptees": abime}
        verifier(f"trace illisible ({abime!r}) : la conversation s'ouvre", Session.depuis_dict(d).demandes_acceptees == [])

    # --- 3 bis. ce qui reste d'un mail une fois tranché ----------------------------------
    vrai = MagasinDeSessions(os.path.join(base, "vrai"))
    for sort, accepte in (("acceptee", True), ("refusee", False), ("expiree", None)):
        v = vrai.creer("assistant", "enregistre:loc", "m")
        t = Tour(id="t", instruction="x", agent="assistant")
        v.tours.append(t)
        vu = {}

        def trancher():
            fin = time.time() + 5
            while not (t.permission or {}).get("id") and time.time() < fin:
                time.sleep(0.01)
            vu.update(t.permission or {})
            if accepte is not None:
                vrai.decider_permission(v, t.permission["id"], accepte)

        fil = threading.Thread(target=trancher)
        fil.start()
        rendu = vrai.demander_permission(v, t, {"titre": "x", "champs": [{"libelle": "À", "texte": "ana"}], "contenu": "TEXTE"},
                                         "en_attente", delai=5 if accepte is not None else 0.3)
        fil.join()
        verifier(f"{sort} : le mail se lit tant que la carte attend, puis ne se garde pas",
                 rendu is accepte and vu.get("contenu") == "TEXTE" and t.permission["statut"] == sort
                 and "contenu" not in t.permission and "champs" not in t.permission, t.permission)
    t.termine, t.permission = False, {"id": "p", "statut": "en_attente", "contenu": "TEXTE", "champs": []}
    reprise = Session.depuis_dict(json.loads(json.dumps(v.vers_dict()))).tours[-1].permission
    verifier("abandonné par un redémarrage : non plus", reprise["statut"] == "abandonnee" and "contenu" not in reprise and "champs" not in reprise, reprise)

    # --- 4. le serveur ne répond pas ---------------------------------------------------
    client.panne, avant = True, len(client.appels)
    _, _, rendu = appeler(conversation(), "send_email", MAIL)
    verifier("un envoi sans réponse se dit incertain", rendu.startswith("Erreur") and "peut-être" in rendu, rendu)
    verifier("… et l'interface n'essaie pas deux fois", len(client.appels) == avant + 1)
    _, _, rendu = appeler(conversation(), "read_email", {"messageId": "1"})
    verifier("une lecture sans réponse n'a rien d'incertain", rendu.startswith("Erreur") and "peut-être" not in rendu, rendu)
    client.panne = False

    # --- 5. la page, au téléphone --------------------------------------------------------
    _, envoi, _ = appeler(conversation(), "send_email", {**MAIL, "subject": "<img src=x> Devis",
                                                          "body": "Bonjour <img src=y>\n" + "MARQUE_DU_TEXTE\n" * 40})
    _, coupe, _ = appeler(conversation(), "send_email", {**MAIL, "body": long_})
    avant_env = dict(os.environ)
    os.environ.update({"OBSIA_UI_TOKEN": "j", "OBSIA_VAULT_PATH": coffre, "OBSIA_UI_HOST": "127.0.0.1", "OBSIA_UI_PORT": "0",
                       "OBSIA_UI_DATA": donnees, "OBSIA_UI_OPENAI_BASE_URL": "http://127.0.0.1:1", "OBSIA_UI_OPENAI_API_KEY": "x"})
    from obsia_ui import config as module_config, server  # noqa: E402
    try:
        with contextlib.redirect_stderr(io.StringIO()):
            srv = server.construire_serveur(module_config.charger())
    finally:
        os.environ.clear()
        os.environ.update(avant_env)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    cartes = os.path.join(base, "cartes.json")
    with open(cartes, "w", encoding="utf-8") as f:
        json.dump({n: {**p, "id": "p", "statut": "en_attente"} for n, p in (("envoi", envoi), ("coupe", coupe))}, f)
    try:
        sortie = subprocess.run([shutil.which("node") or "node", os.path.join(ICI, "mails.mjs"),
                                 f"http://127.0.0.1:{srv.server_address[1]}/?token=j", cartes],
                                capture_output=True, text=True, timeout=200)
    finally:
        srv.shutdown()
        srv.server_close()
    m = {x["scenario"]: x for x in (json.loads(l) for l in sortie.stdout.splitlines() if l.startswith("{"))}
    verifier("le navigateur a rendu ses mesures", sortie.returncode == 0 and len(m) == 2, sortie.stderr.strip()[-400:])
    e = m.get("envoi", {})
    texte = e.get("texte", "")
    verifier("à l'écran : à qui, copie cachée, objet, pièce jointe, conséquence",
             all(t in texte for t in ("ana@exemple.org", "Copie cachée", "cache@exemple.org", "Devis", "devis.pdf", "⚠")), texte)
    verifier("le mail n'est jamais du HTML", e.get("images") == 0 and "<img src=x>" in texte, e)
    verifier("son texte est replié, entier une fois ouvert",
             e.get("ouvert") is False and "MARQUE_DU_TEXTE" not in texte and e.get("deplie", "").count("MARQUE_DU_TEXTE") == 40, e.get("ouvert"))
    verifier("la carte et ses boutons tiennent à l'écran", 0 < e.get("hauteur", 0) <= 560 and e.get("touchable") is True, (e.get("hauteur"), e.get("touchable")))
    verifier("une coupure se dit hors du pli", "en entier" in m.get("coupe", {}).get("texte", ""), m.get("coupe", {}).get("texte"))
finally:
    shutil.rmtree(base, ignore_errors=True)

print("\nTout passe." if not echecs else f"\n{echecs} échec(s).")
sys.exit(1 if echecs else 0)
