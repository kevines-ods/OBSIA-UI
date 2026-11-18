#!/usr/bin/env python3
"""Les plis d'information du fil (2026-11-17) : ce qui informe sans être la
parole de l'agent — la commande du harnais et sa sortie, les outils appelés,
l'aperçu d'une demande, le suivi d'un sous-agent — se replie d'un clic, naît
replié quand le contenu est long et ouvert quand il est court, et l'état
explicite survit aux rendus. Le diff d'une écriture reste un pli (T3b).

Les boutons de décision d'une demande restent hors du pli : décider ne doit
pas exiger de déplier quoi que ce soit.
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

ICI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(ICI))
sys.path.insert(0, ICI)

echecs = 0


def verifier(libelle, condition, detail=""):
    global echecs
    print(f"[{'OK ' if condition else 'ÉCHEC'}] {libelle}" + (f" — {detail}" if detail and not condition else ""))
    echecs += 0 if condition else 1


coffre = tempfile.mkdtemp(prefix="obsia-plis-coffre-")
donnees = tempfile.mkdtemp(prefix="obsia-plis-donnees-")
os.makedirs(os.path.join(coffre, "OBSIA", "IA", "agents"))
with open(os.path.join(coffre, "OBSIA", "IA", "agents", "assistant.md"), "w", encoding="utf-8") as f:
    f.write("---\nname: assistant\ndescription: un agent\nread_only: true\n---\n\nBonjour.\n")

avant = dict(os.environ)
os.environ.update({"OBSIA_UI_TOKEN": "j", "OBSIA_VAULT_PATH": coffre, "OBSIA_UI_HOST": "127.0.0.1",
                   "OBSIA_UI_PORT": "0", "OBSIA_UI_DATA": donnees,
                   "OBSIA_UI_OPENAI_BASE_URL": "http://127.0.0.1:1", "OBSIA_UI_OPENAI_API_KEY": "bonne-cle"})
from obsia_ui import config, server  # noqa: E402

try:
    with contextlib.redirect_stderr(io.StringIO()):
        srv = server.construire_serveur(config.charger())
finally:
    os.environ.clear()
    os.environ.update(avant)
threading.Thread(target=srv.serve_forever, daemon=True).start()
base = f"http://127.0.0.1:{srv.server_address[1]}"


def appel(methode, chemin, corps=None):
    import urllib.request
    requete = urllib.request.Request(f"{base}{chemin}?token=j", method=methode,
                                     data=json.dumps(corps).encode() if corps is not None else None,
                                     headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(requete) as r:
        return json.load(r)


try:
    session = appel("POST", "/sessions", {"agent": "assistant", "fournisseur": "openai_compat", "modele": "m"})
    node = shutil.which("node")
    verifier("node est là (requis pour l'épreuve de page)", bool(node))
    if node:
        sortie = subprocess.run([node, os.path.join(ICI, "plis_information.mjs"), f"{base}/?token=j", session["id"]],
                                capture_output=True, text=True, timeout=240)
        m = {x["scenario"]: x for x in (json.loads(l) for l in sortie.stdout.splitlines() if l.startswith("{"))}
        verifier("le navigateur a rendu ses mesures", sortie.returncode == 0 and m, sortie.stderr.strip()[-300:])
        dispo = m.get("disposition", {})
        verifier("aucun bloc du fil n'en chevauche un autre",
                 dispo.get("chevauchements") == [], str(dispo.get("chevauchements")))
        verifier("un pli replié posé dans le fil ne garde que la hauteur de son libellé",
                 bool(dispo.get("replies")) and all(x["hauteur"] <= x["resume"] + 4 for x in dispo["replies"]),
                 str(dispo.get("replies")))
        verifier("aucun bloc du fil n'est écrasé sous la hauteur de son contenu",
                 dispo.get("ecrases") == [], str(dispo.get("ecrases")))
        verifier("le raisonnement reste visible, rien ne le recouvre",
                 dispo.get("raisonnementVisible") is True, str(dispo.get("raisonnementVisible")))
        etat = m.get("etat", {})
        # Nés repliés : la commande (12 lignes de sortie) et la liste des
        # outils (8 lignes). Né ouvert : l'aperçu court de la demande, le
        # suivi de deux événements d'un sous-agent.
        verifier("la commande du harnais devient un pli d'information, né replié (elle est longue)",
                 etat.get("commande") == {"ouvert": False}, str(etat.get("commande")))
        verifier("les outils du harnais forment un pli né replié, son libellé dit le compte",
                 etat.get("appels") and etat["appels"].get("ouvert") is False
                 and "(8)" in etat["appels"].get("resume", ""), str(etat.get("appels")))
        verifier("l'aperçu court d'une demande naît ouvert",
                 etat.get("apercuDemande") == {"ouvert": True}, str(etat.get("apercuDemande")))
        verifier("le suivi court d'un sous-agent naît ouvert, son libellé dit le compte",
                 etat.get("suivi") and etat["suivi"].get("ouvert") is True
                 and "(2)" in etat["suivi"].get("resume", ""), str(etat.get("suivi")))
        verifier("le diff d'une écriture reste un pli (T3b, sans régression)",
                 etat.get("diffEcriture") == "Voir l'aperçu", str(etat.get("diffEcriture")))
        verifier("les boutons de décision restent hors du pli de la demande",
                 set(etat.get("boutonsPermission") or []) >= {"Accepter", "Refuser"}, str(etat.get("boutonsPermission")))
        # Le clic, puis le rendu suivant : l'état explicite gagne.
        clik = m.get("apres-clic", {})
        verifier("un clic déplie la commande et replie le suivi",
                 clik.get("commande") == {"ouvert": True} and clik.get("suivi", {}).get("ouvert") is False, str(clik))
        red = m.get("redessine", {})
        verifier("après un nouveau rendu, la commande reste ouverte et le suivi fermé",
                 red.get("commande") == {"ouvert": True} and red.get("suivi", {}).get("ouvert") is False, str(red))
        ref = m.get("referme", {})
        verifier("un pli refermé après un premier dépliage ne se rouvre pas au rendu",
                 ref.get("suivi", {}).get("ouvert") is False, str(ref))
        # Passe du soir (2026-11-17) : avis et erreurs longs, aperçu d'un
        # message de courrier, et les lignes « où vit ce sous-agent » de la
        # carte proposée — tout bloc d'information verbeux se replie.
        verifier("un avis court reste la pastille d'entre les bulles",
                 etat.get("avisCourt") == "tour terminé sans erreur", str(etat.get("avisCourt")))
        avis = etat.get("avisLong") or {}
        verifier("un avis long devient un pli né replié, son début seul visible",
                 avis.get("ouvert") is False and (avis.get("libelle") or "").startswith("MCP « coffre-parent » non envoyé"),
                 str(avis))
        verifier("le libellé du pli échappe le texte : <b> n'y est jamais du gras",
                 "&lt;b&gt;" in (avis.get("corps") or "") and "<b>" not in (avis.get("corps") or ""), str(avis.get("corps")))
        verifier("une erreur longue se replie sous son libellé",
                 etat.get("erreur") == {"ouvert": False}, str(etat.get("erreur")))
        verifier("l'aperçu complet d'un message à envoyer devient un pli né replié",
                 etat.get("courrier") == {"ouvert": False}, str(etat.get("courrier")))
        vivre = etat.get("ouIlVit") or {}
        verifier("les lignes MCP/droit/bac d'un sous-agent proposé forment un pli né replié",
                 vivre.get("ouvert") is False and vivre.get("bac") is True, str(vivre))
        verifier("la carte proposée garde Valider et Refuser hors du pli",
                 (etat.get("boutonsSousAgentPropose") or []).count("Valider") == 1
                 and (etat.get("boutonsSousAgentPropose") or []).count("Refuser") == 1,
                 str(etat.get("boutonsSousAgentPropose")))
        autorisee = etat.get("autorisee") or {}
        verifier("la commande d'une autorisation automatique vit sous un pli né replié",
                 autorisee.get("ouvert") is False and autorisee.get("visibleSansDeplier") is True, str(autorisee))
        verifier("le fil compte ses plis : douze blocs d'information repliables",
                 etat.get("plisInfo") == 12, str(etat.get("plisInfo")))
        # 2026-11-18 (capture du fil) : la pastille d'une commande autorisée
        # ne recopie plus la commande quand son titre est la commande.
        pc = etat.get("pastilleCommande") or ""
        verifier("la pastille d'une commande autorisée tient en une ligne courte",
                 "une commande" in pc and "git commit" not in pc and len(pc) < 120, repr(pc))
        verifier("la longue tâche d'un sous-agent n'est visible nulle part sans déplier",
                 etat.get("tacheVisible") == 0, str(etat.get("tacheVisible")))
        er = etat.get("enteteReveil") or ""
        verifier("l'en-tête du réveil cite la tâche en une ligne courte", len(er) < 160 and "…" in er, repr(er))
finally:
    srv.shutdown()
    srv.server_close()
    shutil.rmtree(coffre, ignore_errors=True)
    shutil.rmtree(donnees, ignore_errors=True)

sys.exit(1 if echecs else 0)
