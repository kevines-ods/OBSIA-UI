"""La configuration d'un projet, à l'écran (O1 ; US-111, US-112).

Dans un vrai Chromium (`tests/configuration_projet_page.mjs`), au bureau puis au
téléphone, sur un vrai serveur :

  1. trois accès ouvrent la même page : « Projets en attente » (puis la ligne
     « Équipe »), le bouton de réglage sur la ligne d'un projet de « Chantiers
     en cours » — qui ne déplie pas ses carnets — et le nom du projet en haut
     de la conversation ; ce nom vient du champ `projet:` du carnet, la page
     s'ouvre pourtant sur le **dossier** du projet ;
  2. l'équipe se règle agent par agent, « Version par défaut » retire l'agent ;
     une version supprimée après réglage se dit, et se retire ;
  3. un carnet ouvert ensuite porte la version réglée ; hors équipe, il s'ouvre
     sur la version par défaut et le fil le dit ;
  4. un projet renommé, un fichier de configuration illisible : la page le dit ;
  5. au téléphone : cibles de 44 px, ‹ rend l'écran d'où l'on vient ; une
     conversation sans projet garde son titre, qui ouvre les conversations.

Usage : python3 tests/test_configuration_projet_page.py
"""

import json
import os
import shutil
import subprocess
import sys
import tempfile

ICI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(ICI, ".."))
sys.path.insert(0, ICI)

from test_projets_en_attente import carnet, client, demarrer, ecrire  # noqa: E402

ECHECS = []


def verifier(nom, condition, detail=""):
    print(f"[{'OK ' if condition else 'ÉCHEC'}] {nom}" + (f" — {detail}" if not condition else ""))
    if not condition:
        ECHECS.append(nom)
    return condition


def juger(vu, ids):
    def equipe(cle):
        return {m["agent"]: m for m in ((vu.get(cle) or {}).get("page") or {}).get("equipe", [])}

    def page(cle):
        return (vu.get(cle) or {}).get("page") or {}

    # -- 1. les accès ------------------------------------------------------------
    m = vu.get("bureau-menu", {})
    verifier("1. bureau : chaque projet en cours a son bouton de réglage, nommé",
             m.get("reglages") == ["Régler le projet « alpha »"], m.get("reglages"))
    d = vu.get("bureau-ligne", {})
    verifier("1. bureau : ce bouton ouvre l'équipe du projet, par son dossier",
             d.get("trouve") and page("bureau-ligne").get("nom") == "alpha"
             and list(equipe("bureau-ligne")) == ["batisseur", "veilleur", "visionnaire"], d)
    verifier("1. bureau : … sans déplier ses carnets ni ouvrir de conversation",
             d.get("deplie") == "false" and d.get("sessions") == 0, d)
    a = vu.get("bureau-attente", {})
    verifier("1. bureau : un projet en attente propose toujours l'agent d'abord, puis « Équipe »",
             page("bureau-attente").get("agents") and page("bureau-attente").get("ligneEquipe")
             and not page("bureau-attente").get("equipe"), a)
    verifier("1. bureau : … et « Équipe » règle ce projet sans carnet",
             page("bureau-attente-equipe").get("nom") == "Idées"
             and equipe("bureau-attente-equipe").get("visionnaire", {}).get("texte", "").find("vision-essai") >= 0,
             vu.get("bureau-attente-equipe"))
    verifier("1. bureau : « Retour au projet » rend le choix de l'agent",
             page("bureau-retour-projet").get("agents"), vu.get("bureau-retour-projet"))

    # -- 2. régler ---------------------------------------------------------------
    e = equipe("bureau-ligne")
    verifier("2. sans réglage, chaque agent dit la version par défaut",
             "par défaut" in e.get("batisseur", {}).get("texte", "") and "bati-un" in e["batisseur"]["texte"], e)
    verifier("2. un agent sans version se dit, sans bouton",
             "aucune version" in e.get("veilleur", {}).get("texte", "") and not e.get("veilleur", {}).get("bouton"), e)
    c = page("choix")
    verifier("2. un agent ouvre ses versions, « Version par défaut » en tête et cochée",
             [x["nom"] for x in c.get("choix", [])] == ["Version par défaut", "bati-un", "bati-deux"]
             and [x["choisi"] for x in c["choix"]] == ["true", "false", "false"], c)
    r = equipe("reglee")
    verifier("2. la version touchée est réglée et la page le dit",
             "bati-deux" in r.get("batisseur", {}).get("texte", "") and "réglée" in r["batisseur"]["texte"], r)
    verifier("2. le serveur l'a gardée, pour ce projet seul",
             vu.get("reglee", {}).get("serveur") == {"alpha": ids["bati-deux"], "Idées": ""}, vu.get("reglee", {}).get("serveur"))
    verifier("2. le focus reste sur l'agent réglé", page("reglee").get("focus") == "batisseur", page("reglee").get("focus"))
    verifier("2. « Version par défaut » retire l'agent de l'équipe",
             "par défaut" in equipe("retiree").get("batisseur", {}).get("texte", ""), equipe("retiree"))
    s = equipe("supprimee")
    verifier("2. une version supprimée après réglage : « indisponible », et la version sur laquelle on retombe",
             "indisponible" in s.get("visionnaire", {}).get("texte", "") and s["visionnaire"]["bouton"], s)
    verifier("2. … la raison se lit au choix de l'agent",
             "supprimée" in page("supprimee-choix").get("texte", ""), vu.get("supprimee-choix"))
    verifier("2. … et le réglage mort se retire",
             "indisponible" not in equipe("supprimee-retiree").get("visionnaire", {}).get("texte", "x indisponible"),
             equipe("supprimee-retiree"))

    # -- 3. le carnet ouvert -------------------------------------------------------
    o = vu.get("carnet-equipe", {})
    verifier("3. un carnet ouvert ensuite porte la version de l'équipe, sans rien annoncer",
             o.get("session", {}).get("version_id") == ids["bati-deux"] and not o.get("origine"), o)
    h = vu.get("carnet-hors-equipe", {})
    verifier("3. un agent hors équipe : version par défaut, et le fil le dit avec son nom",
             h.get("session", {}).get("version_id") == ids["bati-un"] and "n'est pas dans l'équipe" in (h.get("origine") or "")
             and "bati-un" in h["origine"], h)
    verifier("3. … la mention tient quand le fil se redessine, et ne suit pas une autre conversation",
             h.get("apresRendu") == h.get("origine") and h.get("autre") == "", h)
    n = vu.get("bureau-nom", {})
    verifier("1. bureau : le nom du projet en haut est un bouton, nommé par le champ `projet:`",
             n.get("role") == "button" and n.get("tabindex") == "0" and "Projet Alpha" in n.get("etiquette", ""), n)
    verifier("1. bureau : le toucher, ou Entrée, ouvre l'équipe du dossier « alpha »",
             page("bureau-nom").get("nom") == "alpha" and page("bureau-nom").get("equipe")
             and page("bureau-nom-clavier").get("nom") == "alpha", n)
    v = vu.get("bureau-sans-projet", {})
    verifier("1. bureau : une conversation sans projet n'a pas de bouton en haut",
             v.get("role") is None and v.get("page") is None, v)

    # -- O3 : les sous-menus -----------------------------------------------------------
    def sections(cle):
        return [(x["nom"], x["ouverte"]) for x in page(cle).get("sections", [])]

    def sous(cle):
        return {x["agent"]: x for x in page(cle).get("sousAgents", [])}

    verifier("6. la page range ses réglages en sous-menus, l'équipe ouverte, les autres repliés",
             sections("sections") == [("equipe", True), ("sous-agents", False), ("contexte", False), ("orchestrateur", False)] and equipe("sections") and not sous("sections"),
             page("sections").get("sections"))
    verifier("6. déplié au toucher : une ligne par agent, sa version par défaut ; sans version, sans bouton",
             sections("sous-agents") == [("equipe", True), ("sous-agents", True), ("contexte", False), ("orchestrateur", False)]
             and "sous-un" in sous("sous-agents").get("visionnaire", {}).get("texte", "")
             and "par défaut" in sous("sous-agents")["visionnaire"]["texte"]
             and sous("sous-agents").get("veilleur", {}).get("bouton") is False, sous("sous-agents"))
    verifier("6. un agent n'y ouvre que ses versions de sous-agent",
             [x["nom"] for x in page("sous-agents-choix").get("choix", [])] == ["Version par défaut", "sous-un", "sous-deux"], page("sous-agents-choix"))
    verifier("6. la version touchée est réglée, le sous-menu reste ouvert, l'équipe ne bouge pas",
             "sous-deux" in sous("sous-agents-reglee").get("visionnaire", {}).get("texte", "") and "réglée" in sous("sous-agents-reglee")["visionnaire"]["texte"]
             and equipe("sous-agents-reglee") == equipe("sections") and page("sous-agents-reglee").get("focusSous") == "visionnaire", page("sous-agents-reglee"))
    verifier("6. Entrée replie le sous-menu", sections("sous-agents-clavier") == [("equipe", True), ("sous-agents", False), ("contexte", False), ("orchestrateur", False)], page("sous-agents-clavier").get("sections"))
    verifier("6. téléphone : les titres des sous-menus se touchent sur 44 px, les sous-agents se voient",
             all(x["haut"] >= 44 for x in page("tel-ligne").get("sections", [{"haut": 0}])) and sous("tel-ligne"), page("tel-ligne").get("sections"))

    q = (vu.get("seuils") or {}).get("seuils") or {}
    verifier("7. le seuil : vide au départ, réglé, puis retiré, le sous-menu restant ouvert",
             [(q.get(k) or {}).get("valeur") for k in ("avant", "haut", "bas", "vide")] == ["", "70", "5", ""]
             and all(q[k]["ouvert"] for k in q), q)
    verifier("7. un seuil bas prévient, un seuil haut non",
             "Seuil bas" in (q.get("bas") or {}).get("texte", "") and "Seuil bas" not in (q.get("haut") or {}).get("texte", "Seuil bas"), q)
    al = (vu.get("seuils") or {}).get("alertes") or {}
    verifier("7. au-delà du seuil du projet, le fil alerte ; en dessous ou sans seuil, non",
             "50 %" in al.get("dessus", "") and al.get("dessous") == "" and al.get("sans") == "" and "50 %" in al.get("plein", ""), al)
    verifier("7. la ligne de coupure se lit, sans HTML venu d'ailleurs",
             (vu.get("seuils") or {}).get("coupure") == {"texte": "Contexte <img src=x> réinitialisé", "images": 0, "vide": ""}, vu.get("seuils"))

    # -- O4a : l'orchestrateur et son interrupteur --------------------------------------
    o = vu.get("orchestrateur") or {}
    r = o.get("releves") or {}
    verifier("8. l'orchestrateur : non suivi, priorité 0, sans limite ; seuls les niveaux livrés se choisissent",
             (r.get("avant") or {}).get("valeurs") == ["non_suivi", "0", ""] and r["avant"].get("niveaux") == ["non_suivi", "observateur", "prudent"], r.get("avant"))
    verifier("8. … réglé en un envoi, le sous-menu restant ouvert, et gardé par le serveur",
             (r.get("regle") or {}).get("valeurs") == ["observateur", "4", "2"] and r["regle"].get("ouvert")
             and o.get("serveur") == ["observateur", 4, 2], o)
    verifier("8. … seuls les champs changés partent : le réglage d'un autre appareil n'est pas écrasé",
             o.get("envoi") == ["priorite", "projet"] and o.get("apresAutre") == ["non_suivi", 5, 2], o)
    verifier("8. … la page dit qu'il n'envoie rien et où choisir son modèle",
             all(x in (r.get("avant") or {}).get("texte", "") for x in ("sans rien envoyer", "Il lui faut un modèle")), r.get("avant"))
    b = o.get("bouton") or {}
    verifier("9. l'interrupteur : une entrée du menu Configuration, un vrai interrupteur, allumé",
             b.get("avant") == {"role": "switch", "coche": "true", "presse": None, "texte": "Orchestration : activée", "groupe": "groupe-reglages", "menu": True}, b)
    verifier("9. … un toucher l'éteint, le menu reste ouvert et le dit",
             (b.get("eteint") or {}).get("coche") == "false" and b["eteint"].get("texte") == "Orchestration : éteinte" and b["eteint"].get("menu"), b)
    verifier("9. … éteint par un autre appareil, il se relit à l'ouverture du menu",
             (b.get("relu") or {}).get("coche") == "true", b)
    verifier("9. éteint : la page du projet le dit au contexte et à l'orchestrateur, allumé non",
             o.get("mentions") == {"eteint": ["contexte", "orchestrateur"], "allume": []}, o.get("mentions"))
    p, l = o.get("panne") or {}, o.get("lent") or {}
    verifier("9. lecture en échec : l'état est dit inconnu, jamais « éteint », et un toucher ne change rien",
             "inconnu" in p.get("texte", "") and p.get("inerte") == "true" and p.get("serveur") is True, p)
    verifier("9. touché pendant une relecture : le geste n'est pas perdu, et agit sur l'état montré",
             l.get("inconnu") is True and l.get("serveur") is False and l.get("coche") == "false" and l.get("inerte") is None, l)
    verifier("9. … son nom ne change pas avec l'état, que `aria-checked` porte", l.get("nom") == "Orchestration", l)
    verifier("9. téléphone : l'interrupteur et les champs se touchent sur 44 px",
             o.get("telephone") and all(x >= 44 for x in o["telephone"]), o.get("telephone"))

    # -- O4b : le module « Orchestrateur » ------------------------------------------------
    m = vu.get("module-orchestrateur") or {}
    a = m.get("avant") or {}
    verifier("10. le module s'ouvre du menu : aucun modèle, dit ; les fournisseurs proposés, local ou en ligne",
             a.get("outil") == "" and "Aucun modèle choisi" in a.get("etat", "") and [x[1] for x in a.get("outils", [])][1:] == ["API compatible OpenAI (local)", "Lointain (en ligne)"], a)
    verifier("10. un fournisseur choisi annonce ses modèles, aucun n'est choisi d'avance",
             (m.get("choisi") or {}).get("modeles") == ["", "test-model"] and m["choisi"].get("modele") == "" and not m["choisi"].get("enLigne"), m.get("choisi"))
    verifier("10. enregistrer sans modèle : refusé, rien ne change", m.get("sansModele") == {"outil": "", "modele": "", "raison": ""}, m.get("sansModele"))
    verifier("10. enregistré, il est gardé et l'état le dit", m.get("serveur") == {"outil": "openai_compat", "modele": "test-model", "raison": ""}
             and "test-model" in (m.get("regle") or {}).get("etat", ""), m)
    verifier("10. rouvert, le choix est repris", (m.get("rouvert") or {}).get("outil") == "openai_compat" and m["rouvert"].get("modele") == "test-model", m.get("rouvert"))
    verifier("10. un fournisseur en ligne : la page dit ce qui part ; muet, le nom s'écrit à la main",
             (m.get("lointain") or {}).get("enLigne") and m["lointain"].get("libre"), m.get("lointain"))
    verifier("10. les propositions se lisent, la plus récente d'abord, sans HTML venu d'ailleurs",
             len(m.get("journal") or []) == 3 and "Cycle en échec" in m["journal"][0] and "Rien à envoyer" in m["journal"][1] and "<img src=x>" in m["journal"][2] and "Le titre" in m["journal"][2] and m.get("images") == 0, m.get("journal"))
    verifier("10. téléphone : chaque commande se touche sur 44 px", m.get("telephone") and all(x >= 44 for x in m["telephone"]), m.get("telephone"))

    # -- O4c : les projets suivis et la file d'attente -------------------------------------
    v, l, rendu = m.get("listesVides") or {}, m.get("listes") or {}, m.get("rendu") or []
    verifier("11. aucun projet suivi : la page le dit, et où le régler",
             len(v.get("projets") or []) == 1 and "Aucun projet suivi" in v["projets"][0]["texte"] and not v["projets"][0]["bouton"] and len(v.get("file") or []) == 1, v)
    verifier("11. un projet suivi, son niveau, sa priorité et sa limite",
             len(l.get("projets") or []) == 1 and all(x in l["projets"][0]["texte"] for x in ("alpha", "Observateur", "priorité 4", "1 carnet actif au plus")), l)
    verifier("11. la file : ses carnets, et celui que la limite du projet retient",
             len(l.get("file") or []) == 2 and ["en retrait" not in x["texte"] for x in l["file"]] == m.get("actifs") == [True, False]
             and {n for n in ("Le premier", "Le second") for x in l["file"] if n in x["texte"]} == {"Le premier", "Le second"}, l)
    verifier("11. chaque état se lit en clair ; un réglage illisible et une file coupée se disent, sans HTML venu d'ailleurs",
             all(any(x in y for y in rendu) for x in ("Fichier illisible", "attend votre décision", "l'agent travaille", "en erreur", "réponse non lue", "<img src=x>", "4 premiers"))
             and not any("Aucun projet suivi" in y for y in rendu) and m.get("imagesListes") == 0, rendu)
    verifier("11. toucher un carnet de la file ouvre sa conversation", m.get("attendue") and m.get("ouverte") == m["attendue"], f"{m.get('attendue')} {m.get('ouverte')}")
    verifier("11. … et, au téléphone, le module lui laisse la place",
             m.get("ouverteAuTelephone") == {"session": m.get("attendue"), "module": False}, m.get("ouverteAuTelephone"))
    vides = m.get("filesVides") or ["", "", ""]
    verifier("11. une file vide faute de lecture ne dit pas « aucun carnet »",
             "Aucun carnet en cours" in vides[0] and "Aucun carnet" not in vides[1] and "File en panne" in vides[2], vides)
    verifier("11. toucher un projet ouvre ses réglages d'orchestrateur",
             m.get("pageDuProjet") == {"nom": "alpha", "ouvert": True, "niveau": "observateur"}, m.get("pageDuProjet"))
    verifier("11. l'annonce d'un modèle en ligne nomme aussi la priorité, l'état actif et le nombre de carnets",
             all(x in (m.get("annonce") or "") for x in ("priorité", "actif", "40 carnets", "dernière réponse", "accords")), m.get("annonce"))
    verifier("12. les accords permanents de départ se montrent, un par ligne",
             (m.get("accordsDepart") or "").split("\n") == ["Lancer la relecture d'une PR par le contradicteur.", "Corriger les constats vérifiés de cette relecture."], m.get("accordsDepart"))
    verifier("12. … s'enregistrent, nettoyés, et l'actualisation n'efface pas une saisie en cours",
             m.get("accordsServeur") == ["Lancer les tests.", "<b>Autre</b>"] and m.get("accordsRendus") == "Lancer les tests.\n<b>Autre</b>"
             and m.get("accordsSaisie") == "saisie en cours" and m.get("accordsRelu") is True,
             str([m.get(k) for k in ("accordsServeur", "accordsRendus", "accordsSaisie", "accordsRelu")]))
    # -- O6 (US-118, US-119) : les messages à valider ----------------------------------------
    e = m.get("messages") or {}
    lignes = e.get("lignes") or [{}] * 4
    verifier("13. aucun message : la page le dit, sans bouton",
             "Aucun message à valider" in str(m.get("messagesVides")) and not (m.get("messagesVides") or {}).get("gestes", True), m.get("messagesVides"))
    verifier("13. chaque message : son carnet, sa cause, son texte modifiable ; rien n'est coché d'avance, sans HTML venu d'ailleurs",
             len(lignes) == 4 and "<img src=x>" in lignes[0].get("texte", "") and lignes[0].get("champ") == "Texte un" and "Cause <b>un</b>" in lignes[0]["texte"]
             and [x.get("coche") for x in lignes] == [False, False, False, None] and e.get("images") == 0 and e.get("gestes") and e.get("tous"), e)
    verifier("13. … un message revenu dit pourquoi ; un message validé attend, sans case",
             "Vous avez arrêté" in lignes[1].get("texte", "") and "Validé" in lignes[3].get("texte", "") and lignes[3].get("champ") is None, e)
    verifier("13. rien de coché : rien ne part, et la page dit quoi faire",
             "Cochez" in (m.get("messagesSansChoix") or {}).get("etat", "") and len(m["messagesSansChoix"]["lignes"]) == 4, m.get("messagesSansChoix"))
    verifier("13. actualiser garde la case et le texte en cours",
             [(x["coche"], x["champ"]) for x in (m.get("messagesRelus") or {}).get("lignes", [])][1:3] == [(True, "Texte deux"), (False, "Réécrit")], m.get("messagesRelus"))
    verifier("13. refuser la sélection ne retire qu'elle", (m.get("messagesRefuse") or {}).get("etat") == "1 refusé"
             and [x["champ"] for x in m["messagesRefuse"]["lignes"]] == ["Texte un", "Réécrit", None], m.get("messagesRefuse"))
    v = m.get("messageVide") or {}
    verifier("13. un message coché vidé : rien ne part, et la page mène à lui", "vide" in v.get("etat", "") and v.get("focus") is True and len(v.get("lignes") or []) == 3, v)
    verifier("13. tout sélectionner puis envoyer : un lot, le texte réécrit et lui seul joint",
             m.get("lotEnvoye") == {"decisions": [{"id": "un", "decision": "envoyer"}, {"id": "trois", "decision": "envoyer", "texte": "Réécrit"}]}, m.get("lotEnvoye"))
    verifier("13. … le résultat se dit, avec sa raison", "2 non remis" in (m.get("messagesFinis") or {}).get("etat", "") and "conversation" in m["messagesFinis"]["etat"], m.get("messagesFinis"))
    verifier("13. … et le journal garde refus, raison et texte d'origine",
             len(m.get("journalTranche") or []) == 3 and "Non remis" in m["journalTranche"][0] and "Proposé : Texte trois" in m["journalTranche"][0] and "Refusé" in m["journalTranche"][2], m.get("journalTranche"))
    p = {k: m.get("pastille" + k) or {} for k in ("Zero", "Trois", "Eteinte", "Refus", "Finie", "Telephone")}
    nombres = {k: [(v.get(x) or {}).get("nombre") for x in ("engrenage", "onglet", "entree")] for k, v in p.items()}
    verifier("14. pastille : rien à valider, aucune", nombres["Zero"] == ["none"] * 3 and p["Zero"]["engrenage"]["nomme"] == "Configuration", p["Zero"])
    verifier("14. … trois à valider, un validé : « 3 » sur l'engrenage et sur « Orchestrateur », dit au lecteur d'écran",
             nombres["Trois"] == ["3"] * 3 and all(p["Trois"][x]["visible"] and p["Trois"][x]["taille"] >= 14 for x in ("engrenage", "entree"))
             and p["Trois"]["engrenage"]["nomme"] == "Configuration, 3 messages à valider" and p["Trois"]["entree"]["nomme"] == "Orchestrateur, 3 messages à valider", p["Trois"])
    verifier("14. … orchestration éteinte : aucune", nombres["Eteinte"] == ["none"] * 3, p["Eteinte"])
    verifier("14. … un refus la baisse aussitôt, une relecture partie avant lui ne la remonte pas", nombres["Refus"] == ["2"] * 3, p["Refus"])
    verifier("14. … le dernier tranché, elle disparaît", nombres["Finie"] == ["none"] * 3 and p["Finie"]["entree"].get("nomme") is None, p["Finie"])
    verifier("14. … téléphone : sur l'onglet Réglages", nombres["Telephone"] == ["2"] * 3 and p["Telephone"]["onglet"]["visible"]
             and p["Telephone"]["onglet"]["taille"] >= 14 and p["Telephone"]["onglet"]["nomme"] == "Réglages, 2 messages à valider", p["Telephone"])
    b = m.get("bulle") or {}
    verifier("13. au fil, la relance est signée « Orchestrateur », avec sa cause",
             b.get("nom") == "message de l'orchestrateur" and all(x in b.get("texte", "") for x in ("Orchestrateur", "<img src=x>", "Étape faite", "étape commitée", "prudent")) and b.get("images") == 0, b)
    verifier("13. téléphone : cases et boutons se touchent sur 44 px", m.get("telephoneMessages") and all(x >= 44 for x in m["telephoneMessages"]), m.get("telephoneMessages"))
    verifier("11. téléphone : le module tient dans la largeur", m.get("deborde") is False, m.get("deborde"))

    # -- 4. ce qui casse -------------------------------------------------------------
    verifier("4. un projet renommé depuis l'affichage : la page le dit",
             "Projet inconnu" in page("renomme").get("erreur", ""), vu.get("renomme"))
    i = page("illisible")
    verifier("4. un fichier de configuration illisible : dit dans la page, aucune ligne à régler",
             "illisible" in i.get("erreur", "") and not i.get("equipe"), i)

    # -- 5. le téléphone ---------------------------------------------------------------
    tm = vu.get("tel-menu", {})
    verifier("5. téléphone : le bouton de réglage fait 44 × 44 px, le nom du projet garde sa place",
             tm.get("boutons") and all(b["haut"] >= 44 and b["large"] >= 44 for b in tm["boutons"]) and tm.get("largeNom", 0) >= 150, tm)
    cibles = [x for k in ("tel-ligne", "tel-choix") for x in page(k).get("cibles", [])]
    verifier("5. téléphone : chaque ligne de l'équipe et des versions fait 44 px",
             len(cibles) >= 5 and all(x >= 44 for x in cibles), cibles)
    verifier("5. téléphone : ‹ rend la liste quand on en vient", vu.get("tel-ligne-retour", {}).get("tiroir")
             and vu["tel-ligne-retour"].get("page") is None, vu.get("tel-ligne-retour"))
    verifier("5. téléphone : le nom du projet ouvre sa page, ‹ rend le fil",
             page("tel-nom").get("nom") == "alpha" and vu.get("tel-nom-retour", {}).get("tiroir") is False
             and vu["tel-nom-retour"].get("page") is None, f"{vu.get('tel-nom')} {vu.get('tel-nom-retour')}")
    verifier("5. téléphone : le nom du projet se touche sur 44 px de haut", vu.get("tel-nom", {}).get("portee") == [],
             vu.get("tel-nom", {}).get("portee"))
    verifier("5. téléphone : sans projet, le titre ouvre toujours les conversations",
             vu.get("tel-sans-projet", {}).get("tiroir") and vu["tel-sans-projet"].get("page") is None, vu.get("tel-sans-projet"))


def main():
    import fake_openai

    racine = tempfile.mkdtemp(prefix="obsia-config-page-")
    coffre, donnees = os.path.join(racine, "coffre"), os.path.join(racine, "donnees")
    os.makedirs(donnees)
    for a in ("batisseur", "veilleur", "visionnaire"):
        ecrire(os.path.join(coffre, "OBSIA", "IA", "agents", f"{a}.md"),
               f"---\nname: {a}\ndescription: l'agent {a}\nread_only: true\n---\n\nBonjour.\n")
    un = carnet(coffre, "alpha", "2026-12-24-alpha-un.md", "batisseur", titre="Le premier")
    deux = carnet(coffre, "alpha", "2026-12-24-alpha-deux.md", "batisseur", titre="Le second")
    # Le champ `projet:` n'est pas le nom du dossier : la page doit suivre le dossier.
    for relatif in (un, deux):
        chemin = os.path.join(coffre, relatif)
        with open(chemin, encoding="utf-8") as f:
            texte = f.read()
        ecrire(chemin, texte.replace("projet: alpha", "projet: Projet Alpha"))
    os.makedirs(os.path.join(coffre, "PROJETS", "Idées"))

    modeles, port = fake_openai.demarrer()
    avant = dict(os.environ)
    os.environ.update({
        "OBSIA_UI_TOKEN": "j", "OBSIA_VAULT_PATH": coffre, "OBSIA_UI_HOST": "127.0.0.1", "OBSIA_UI_PORT": "0",
        "OBSIA_UI_DATA": donnees, "HOME": racine,
        "OBSIA_UI_OPENAI_BASE_URL": f"http://127.0.0.1:{port}", "OBSIA_UI_OPENAI_API_KEY": "bonne-cle",
    })
    from obsia_ui import config, server
    srv = demarrer(config, server)
    try:
        appel = client(srv)
        ids = {}
        for nom, agent in (("bati-un", "batisseur"), ("bati-deux", "batisseur"), ("vision-essai", "visionnaire"), ("vision-morte", "visionnaire")):
            st, r = appel("POST", "/versions", {"nom": nom, "agent": agent, "outil": "openai_compat", "modele": "test-model"})
            verifier(f"préparation : version {nom}", st == 201, f"HTTP {st} {r}")
            ids[nom] = r.get("id", "")
        for nom in ("sous-un", "sous-deux"):
            st, r = appel("POST", "/versions", {"nom": nom, "agent": "visionnaire", "outil": "openai_compat", "modele": "test-model",
                                                "niveau": "confiance", "catalogue": "sous-agent"})
            verifier(f"préparation : version {nom}", st == 201, f"HTTP {st} {r}")
            ids[nom] = r.get("id", "")
        # Un fournisseur en ligne qui ne répond pas, écrit tel que le panneau le range.
        ecrire(os.path.join(donnees, "fournisseurs.json"), json.dumps(
            {"fournisseurs": [{"id": "lointain", "nom": "Lointain", "adresse": "https://modeles.invalid/v1"}]}))
        node = shutil.which("node", path="/usr/bin:/usr/local/bin:" + os.environ.get("PATH", ""))
        if not verifier("node est disponible", bool(node)):
            return
        reglages = {"url": f"http://127.0.0.1:{srv.server_address[1]}/?token=j", "ids": ids, "un": un, "deux": deux,
                    "fichier": os.path.join(donnees, "configuration-projets.json"),
                    "journal": os.path.join(donnees, "orchestrateur-journal.jsonl")}
        sortie = subprocess.run([node, os.path.join(ICI, "configuration_projet_page.mjs"), json.dumps(reglages)],
                                capture_output=True, text=True, timeout=240)
        vu = {}
        for ligne in sortie.stdout.splitlines():
            if ligne.startswith("{"):
                o = json.loads(ligne)
                vu[o["scenario"]] = o
        verifier("la page s'est déroulée jusqu'au bout", sortie.returncode == 0 and "tel-sans-projet" in vu,
                 f"{list(vu)[-1:]} {sortie.stderr[-500:]}")
        juger(vu, ids)
    finally:
        srv.shutdown()
        modeles.shutdown()
        os.environ.clear()
        os.environ.update(avant)
        shutil.rmtree(racine, ignore_errors=True)


if __name__ == "__main__":
    main()
    print(f"\n{len(ECHECS)} échec(s) : {ECHECS}" if ECHECS else "\nToutes les vérifications passent.")
    sys.exit(1 if ECHECS else 0)
