"""Ce qu'un fournisseur direct reçoit pour qu'un agent soit utilisable (phase 18,
tranche MÉMOIRE, US-46).

Avant cette tranche, les fournisseurs directs (Ollama, retiré en phase 27, et les API compatibles OpenAI) ne recevaient que la
fiche de l'agent et le **dernier message** : un agent qui oublie tout à chaque
tour, et qui ne sait rien d'OBSIA. Les agents ACP, eux, chargent leur cerveau
depuis la racine du coffre et gardent leur conversation : rien ici ne les
concerne.

Deux choses, donc :

- **Le message système** : les **blocs d'autorité du contrat** — écriture,
  secrets, concision — recopiés tels quels entre leurs repères HTML, les mêmes
  que `generer_prompt.py` extrait pour les `AGENTS.md` engendrés ; puis la
  fiche de l'agent ; puis la liste de ses compétences, une ligne chacune.
  Jamais le contrat ni les index entiers : ils pèsent environ 61 000
  caractères, trop pour un modèle local. Ce contexte est **relu dans le coffre
  à chaque envoi**,
  jamais figé dans l'interface : une compétence modifiée se voit au tour
  suivant (condition posée par le contrôle de cap du 2026-10-19).
- **L'historique** : les tours précédents de la session, en messages
  `user`/`assistant` alternés.
"""

from __future__ import annotations

import os
import re
import threading
from typing import Iterable

from . import vault

#: Les fournisseurs qui ne gardent pas la conversation : c'est à l'interface de
#: la leur renvoyer.
DIRECTS = ("openai_compat",)


def est_direct(fournisseur: str) -> bool:
    """Un fournisseur direct : les deux d'origine, et tout fournisseur
    enregistré (`enregistre:<id>`, phase 18, tranche D) — une API compatible
    OpenAI, qui ne garde pas la conversation."""
    return fournisseur in DIRECTS or fournisseur.startswith("enregistre:")

#: En tête du message système d'un fournisseur direct : il ne peut que parler.
#: Sans elle, un modèle à qui l'on décrit des compétences « appelle » des
#: outils qui n'existent pas (constaté sur la VM avec lfm2.5 : `write_note`).
CONSIGNE_SANS_OUTILS = (
    "Dans cette conversation, tu n'as pas d'outils : tu ne peux ni lire ni écrire de fichier, "
    "ni appeler de fonction. Décris donc la procédure à suivre, au lieu de la présenter comme "
    "faite. Réponds en texte, dans la langue de la conversation — en français "
    "par défaut —, sauf si ta fiche en demande une autre."
)

#: Le cadre, dit au modèle qui a des outils (séance du 2026-11-25) : sans lui,
#: il prenait un refus de l'interface pour un « non » de la personne et
#: rangeait ses journaux sous `~/.cache`, jetable dans le bac. Fixe — ni le
#: niveau ni la session n'y entrent, le préfixe reste partageable — et borné
#: (test_refus_office_lisible) : un modèle local a un petit contexte.
CONSIGNE_CADRE = (
    " Cadre OBSIA-UI : l'interface accorde chaque appel d'outil, le soumet à la "
    "personne ou le refuse d'office selon le niveau ; les secrets (.ssh, .git, clés…) "
    "sont refusés sauf au niveau Dangereux. Un refus dit son auteur : « par OBSIA-UI », "
    "la personne, ou personne n'a répondu. Les commandes tournent dans un bac au "
    "dossier personnel jetable ; le réseau passe par un relais à liste blanche : un "
    "403 du proxy est un refus d'OBSIA-UI, pas une panne ; s'il dit « carte posée », "
    "relance quand la personne a répondu, au besoin au message suivant. Range "
    "journaux et fichiers dans ton dossier de travail."
)

#: Sa remplaçante quand l'interface envoie des outils au modèle (natifs ou MCP
#: cochés sur la version). Constat du 2026-11-17 (qwen3.8-27b sur la VM) : les
#: outils partaient, mais la consigne ci-dessus disait « pas d'outils » et le
#: modèle obéissait — il décrivait au lieu d'agir.
CONSIGNE_AVEC_OUTILS = (
    "Dans cette conversation, tu disposes des outils joints à ce message — leur liste fait "
    "foi, n'en invente aucun autre. Appelle-les quand la demande l'exige, et ne présente "
    "comme fait que ce qu'un outil a rendu. Réponds en texte, dans la langue de la "
    "conversation — en français par défaut —, sauf si ta fiche en demande une autre."
) + CONSIGNE_CADRE

#: Variante quand seuls des outils MCP partent (relecture #235) : le reste du
#: prompt renvoie à des procédures à lire ; sans cette phrase, le modèle tente
#: `lire` et s'entend répondre « outil inconnu ».
CONSIGNE_MCP_SEULS = CONSIGNE_AVEC_OUTILS + (
    " Ces outils viennent des serveurs MCP : tu n'as ni lecture ni écriture de fichier ni "
    "terminal à toi, en dehors de ce qu'ils offrent."
)

#: La consigne de tête selon ce que l'interface joint au message.
_CONSIGNES = {"": CONSIGNE_SANS_OUTILS, "natifs": CONSIGNE_AVEC_OUTILS, "mcp": CONSIGNE_MCP_SEULS}

#: Une première phrase plus longue est coupée : le contexte doit rester compact.
PHRASE_MAX = 240
#: Une description de compétence plus longue est coupée, pour la même raison.
DESCRIPTION_MAX = 200


def _couper(texte: str, borne: int) -> str:
    texte = " ".join(texte.split())
    return texte if len(texte) <= borne else texte[: borne - 1].rstrip() + "…"


def _premiere_phrase(lignes: list[str]) -> str:
    for ligne in lignes:
        propre = ligne.strip().lstrip("-*>").strip()
        if not propre or propre.startswith(("|", "```", "#")):
            continue
        fin = propre.find(". ")
        return _couper(propre if fin == -1 else propre[: fin + 1], PHRASE_MAX)
    return ""


#: Les blocs du contrat qui font autorité dans le prompt d'un fournisseur
#: direct, dans l'ordre où ils sont servis : (repère HTML, titre). Ce sont les
#: mêmes repères que ceux que `generer_prompt.py` extrait pour les `AGENTS.md`
#: engendrés — le texte n'est jamais recopié ici, il est lu dans le contrat
#: (§5 : une seule copie vivante).
BLOCS_DU_CONTRAT = (
    ("regle-ecriture", "Écriture dans le coffre"),
    ("regle-secrets", "Secrets"),
    ("charte-concision", "Concision"),
)

#: `<!-- regle-ecriture: debut -->` … `<!-- regle-ecriture: fin -->`
_REPERE = re.compile(r"^\s*<!--\s*([a-z0-9-]+)\s*:\s*(debut|fin)\s*-->\s*$")


def blocs_du_contrat(chemin_coffre: str) -> list[tuple[str, str]]:
    """Les blocs balisés du noyau — titre et texte, dans l'ordre de
    `BLOCS_DU_CONTRAT`. Rend la liste vide si le noyau manque ou si les repères
    n'y sont pas : l'appelant retombe alors sur `regles_du_contrat`.

    Le premier paragraphe de chaque bloc est servi ; les marqueurs eux-mêmes ne
    partent pas."""
    chemin = os.path.join(chemin_coffre, "OBSIA", "IA", "system", "VAULT-CONTRACT.md")
    try:
        with open(chemin, encoding="utf-8") as f:
            lignes = f.read().splitlines()
    except OSError:
        return []
    trouves: dict[str, list[str]] = {}
    courant = None
    for ligne in lignes:
        repere = _REPERE.match(ligne)
        if repere:
            nom, borne = repere.group(1), repere.group(2)
            if borne == "debut":
                courant = nom
                trouves.setdefault(nom, [])
            else:
                courant = None
            continue
        if courant:
            trouves[courant].append(ligne)
    blocs = []
    for repere, titre in BLOCS_DU_CONTRAT:
        texte = "\n".join(trouves.get(repere, [])).strip()
        if texte:
            blocs.append((titre, texte))
    return blocs


def regles_du_contrat(chemin_coffre: str) -> list[str]:
    """« titre : première phrase », une par section `## ` du contrat.

    Repli quand les repères manquent (coffre minimal, contrat d'un autre
    schéma). Ce sont des moignons — plusieurs s'arrêtent au milieu d'une
    phrase, et la zone d'écriture du §2 n'y est pas : le banc des 7 pièges
    donne 17/35 avec ce repli contre 35/35 avec `blocs_du_contrat`."""
    chemin = os.path.join(chemin_coffre, "OBSIA", "IA", "system", "VAULT-CONTRACT.md")
    try:
        with open(chemin, encoding="utf-8") as f:
            lignes = f.read().splitlines()
    except OSError:
        return []
    regles, titre, corps = [], None, []
    for ligne in lignes + ["## "]:
        if ligne.startswith("## "):
            if titre:
                phrase = _premiere_phrase(corps)
                regles.append(f"{titre} : {phrase}" if phrase else titre)
            titre, corps = ligne[3:].strip(), []
        elif titre is not None:
            corps.append(ligne)
    return regles


def _description_de_competence(chemin_coffre: str, nom: str) -> str:
    dossier = os.path.join(chemin_coffre, "OBSIA", "IA", "skills")
    illisible = False
    for chemin in (os.path.join(dossier, f"{nom}.md"), os.path.join(dossier, nom, f"{nom}.md")):
        try:
            with open(chemin, encoding="utf-8") as f:
                champs, _ = vault.lire_frontmatter(f.read())
        except OSError:
            continue
        except ValueError:
            illisible = True
            continue
        description = champs.get("description")
        if isinstance(description, str) and description:
            return _couper(description, DESCRIPTION_MAX)
    return "(fiche illisible dans le coffre)" if illisible else "(fiche introuvable dans le coffre)"


def _empreinte(chemin_coffre: str, agent: vault.Agent) -> tuple:
    """Ce dont le message dépend, à l'état du disque : la fiche (déjà relue par
    l'appelant), et la date de modification et la taille du contrat et de chaque fiche de
    compétence. Un `stat` par fichier, pas une lecture."""
    ia = os.path.join(chemin_coffre, "OBSIA", "IA")
    chemins = [os.path.join(ia, "system", "VAULT-CONTRACT.md")]
    for nom in agent.skills:
        chemins += [os.path.join(ia, "skills", f"{nom}.md"), os.path.join(ia, "skills", nom, f"{nom}.md")]
    dates = []
    for chemin in chemins:
        try:
            etat = os.stat(chemin)
            # La taille en plus de la date : une copie qui préserve les dates
            # (Syncthing, rsync -a) ne passe pas inaperçue pour autant.
            dates.append((etat.st_mtime_ns, etat.st_size))
        except OSError:
            dates.append(None)
    return (chemin_coffre, agent.nom, agent.corps, tuple(agent.skills), tuple(dates))


#: Le dernier message composé par agent, avec son empreinte. La jauge relit la
#: session à chaque morceau d'une réponse en direct (relecture de la PR #57,
#: constat n°1) : recomposer le message — le contrat entier et une fiche par
#: compétence — vingt fois par seconde ne changerait rien au résultat. Le cache
#: ne fige rien : la moindre modification d'une fiche change son empreinte, et le
#: message est recomposé au tour suivant, comme avant.
_CACHE: dict[tuple, tuple] = {}
_VERROU_CACHE = threading.Lock()


def prompt_systeme(chemin_coffre: str, agent: vault.Agent, outils: str = "") -> str:
    """La fiche de l'agent, puis le contexte OBSIA compact — relu dès qu'un des
    fichiers dont il dépend a changé. `outils` dit ce que l'interface joint au
    message, et la consigne de tête le suit : "" aucun outil, "natifs" les
    outils du harnais (MCP compris s'il y en a), "mcp" les outils MCP seuls."""
    if outils not in _CONSIGNES:
        # Une faute de frappe retomberait sur « pas d'outils » sans un bruit.
        raise ValueError(f"outils inconnu : {outils!r} (attendu : '', 'natifs' ou 'mcp')")
    empreinte = _empreinte(chemin_coffre, agent)
    cle = (chemin_coffre, agent.nom, outils)
    with _VERROU_CACHE:
        connu = _CACHE.get(cle)
    if connu and connu[0] == empreinte:
        return connu[1]
    message = _composer(chemin_coffre, agent, outils)
    with _VERROU_CACHE:
        _CACHE[cle] = (empreinte, message)
    return message


def _composer(chemin_coffre: str, agent: vault.Agent, outils: str = "") -> str:
    # Étape 2 (plan optimisation, cache de préfixe) : ordre garanti — les deux
    # consignes d'abord (identiques pour tous les agents et toutes les sessions,
    # donc le meilleur préfixe partageable), puis contrat, fiche, contexte OBSIA,
    # compétences. Le message système ne dépend que du disque : il est déjà
    # identique d'un tour à l'autre, ce qui est ce que le cache de préfixe
    # exige ; aucun gain de cache n'est revendiqué sans capture des champs
    # `cached_tokens` (OpenAI) / `prompt_cache_hit_tokens` (DeepSeek).
    parties = [_CONSIGNES[outils], CONSIGNE_LANGUE]
    blocs = blocs_du_contrat(chemin_coffre)
    if blocs:
        parties.append(
            "Règles du contrat (OBSIA/IA/system/VAULT-CONTRACT.md), recopiées "
            "telles quelles — elles font autorité :\n\n"
            + "\n\n".join(f"### {titre}\n{texte}" for titre, texte in blocs)
        )
    else:
        regles = regles_du_contrat(chemin_coffre)
        if regles:
            parties.append("Règles du contrat (OBSIA/IA/system/VAULT-CONTRACT.md) :\n" + "\n".join(f"- {r}" for r in regles))
    parties.append(agent.corps.strip())
    parties.append("---")
    parties.append("Contexte OBSIA, relu dans le coffre pour ce message (un résumé : le texte entier fait foi).")
    if agent.skills:
        # Ligne D2 (plan d'économie de contexte) : un skill que la fiche nomme
        # déjà (`nom`) passe par son nom seul — la fiche dit quand le charger ;
        # les autres gardent leur description, pour que l'agent choisisse.
        lignes = [
            f"- {nom}" if f"`{nom}`" in agent.corps
            else f"- {nom} — {_description_de_competence(chemin_coffre, nom)}"
            for nom in agent.skills
        ]
        parties.append("Tes compétences — des procédures, pas des agents : tu ne "
                       "t'adresses à aucune, tu la suis (procédure complète dans "
                       "OBSIA/IA/skills/ ; nom seul : ta fiche dit quand la charger) :\n"
                       + "\n".join(lignes))
    return "\n\n".join(p for p in parties if p)


#: Tranche 2 (équipe par tickets) : borne du résumé d'un compte rendu d'un
#: autre membre. Le code l'applique, donc le chiffre est autorisé (condition 2
#: du Visionnaire). Le résumé garde la TÊTE **et la QUEUE** du texte (les
#: chemins produits et les mentions « non vérifié » sont souvent en fin de
#: réponse) ; la coupe se fait au dernier espace avant la borne, jamais au
#: milieu d'un mot.
RESUME_BORNE = 600
RESUME_TETE = 400


def _tronquer(texte: str, borne: int) -> str:
    """Coupe `texte` à `borne` caractères, au dernier espace avant la borne."""
    if len(texte) <= borne:
        return texte
    coupe = texte[:borne]
    espace = coupe.rfind(" ")
    if espace > borne // 2:
        coupe = coupe[:espace]
    return coupe + "\n[…]"


def historique_equipe(tours: Iterable, courant, agent: str) -> list[dict]:
    """Tranche 2 (équipe par tickets) : l'historique d'un membre d'équipe.

    - **ses propres tours, entiers, verbatim** (instruction + réponse) —
      décision du cadrage : les consignes de l'utilisateur doivent survivre ;
    - **les comptes rendus bornés des autres agents** ayant parlé avant lui :
      statut (table `sous_agents.statut_du_tour`, posée en tranche 1) +
      résumé tronqué à `RESUME_BORNE` — jamais leurs tours complets ;
    - un tour encore en vol n'est pas transmis.
    """
    from . import sous_agents  # import local : sous_agents dépend du magasin, pas de memoire

    messages = []
    for tour in tours:
        if tour is courant:
            break
        if not tour.agent or tour.agent == agent:
            if not tour.termine or tour.erreur or not tour.reponse:
                continue
            messages.append({"role": "user", "content": tour.instruction})
            messages.append({"role": "assistant", "content": tour.reponse})
        else:
            if not tour.termine:
                continue  # en vol : rien à transmettre
            statut = sous_agents.statut_du_tour(tour)
            reponse = tour.reponse or ""
            if len(reponse) > RESUME_BORNE:
                # tête + queue : la fin porte souvent chemins et non-vérifié
                resume = (_tronquer(reponse, RESUME_TETE)
                          + "\n[… …]\n"
                          + _tronquer(reponse[-(RESUME_BORNE - RESUME_TETE):], RESUME_BORNE - RESUME_TETE))
            else:
                resume = reponse
            if tour.erreur:
                resume = (resume + "\n" if resume else "") + f"[erreur : {tour.erreur}]"
            messages.append({"role": "user", "content": (
                f"[Compte rendu de « {tour.agent} » — statut : {statut}]\n"
                + (resume or "[rien rendu]")
                + "\n[/compte rendu]")})
    return messages


def historique(tours: Iterable, courant, agent: str, avec_reprise: bool = False) -> list[dict]:
    """Les tours précédents de cet agent, en messages alternés.

    Ne repartent que les tours **aboutis** — terminés, sans erreur, avec une
    réponse : un tour en échec n'a rien dit au modèle, le lui faire croire le
    tromperait. Les tours d'un autre agent (délégation, coéquipier d'une
    équipe) ne repartent pas : chaque agent direct a sa propre conversation,
    et un délégué ne sait que ce que dit l'instruction qu'on lui confie —
    décision écrite au plan (phase 18, tranche MÉMOIRE).

    Limite connue : un tour réussi dont **l'enregistrement** a échoué porte
    cette erreur et ne repart donc pas, alors que sa réponse est à l'écran.
    """
    messages = []
    for tour in tours:
        if tour is courant:
            break
        if not tour.termine or tour.erreur or not tour.reponse:
            continue
        if tour.agent and tour.agent != agent:
            continue
        # R1 : vers un modèle direct, la reprise d'un relais repart avec la
        # demande qu'elle accompagnait ; jamais dans une transcription.
        contenu = (getattr(tour, "reprise", "") + tour.instruction) if avec_reprise else tour.instruction
        messages.append({"role": "user", "content": contenu})
        messages.append({"role": "assistant", "content": tour.reponse})
    return messages


#: US-84 (phase 27) : la consigne de langue du raisonnement, ajoutée par
#: l'interface — la consigne d'OBSIA tient pour la réponse, rarement pour le
#: raisonnement. Sans garantie : certains modèles l'ignorent.
#: Diagnostic reasoning_extraction (2026-11-06) — piste la plus probable, non
#: confirmée (si le refus revient, la piste harnais reste ouverte) : l'ancienne
#: formulation nommait « ta réflexion interne », ce que le classifieur
#: d'Anthropic peut flaguer. La consigne garde l'intention — tout en français,
#: raisonnement compris — sans désigner le raisonnement interne du modèle.
CONSIGNE_LANGUE = ("Consigne de l'interface : tout en français, "
                   "ta réponse comme ton raisonnement.")

#: T5 (2026-11-05) : la seule voie de délégation de l'interface.
#:
#: Un harnais porte souvent son propre outil de sous-agent (opencode a
#: `subagent`) ; l'agent le préfère au MCP de l'interface, et la délégation
#: sort alors de la voie conduite : aucune carte, aucune validation par la
#: personne, rien à constater. La règle part donc avec le premier message de
#: la session, comme la consigne de langue — **jamais** dans une fiche du
#: coffre : une fiche se lit aussi hors de l'interface, et un agent du coffre
#: n'a pas à y apprendre OBSIA-UI.
#:
#: Formulée pour être vraie dans les deux cas : une version où la personne a
#: décoché l'outil ne reçoit pas l'ordre d'utiliser un outil absent, mais
#: garde l'interdiction — qui, elle, ne dépend de rien.
CONSIGNE_DELEGATION = (
    "Consigne de l'interface : si l'outil MCP `proposer_sous_agent` est présent dans cette "
    "session, délègue uniquement par lui — c'est la seule voie où la personne voit la "
    "proposition et la valide. Dans tous les cas, n'utilise jamais l'outil de sous-agent "
    "propre au harnais (par exemple `subagent`) : ce qui est délégué hors de "
    "`proposer_sous_agent` n'est ni montré, ni validé, ni conduit par l'interface."
)


#: La taille au-delà de laquelle la transcription d'une reprise (US-83) laisse
#: tomber ses échanges les plus anciens.
BUDGET_REPRISE = 12000


def transcription(tours: Iterable, courant, agent: str, budget: int = BUDGET_REPRISE,
                  motif: str = "") -> tuple[str, int, int]:
    """La transcription du fil remise à une nouvelle version qui reprend la
    conversation (US-83, phase 27) : les derniers échanges aboutis, questions
    et réponses telles quelles, **sans le raisonnement**, en remontant tant
    que `budget` le permet. Rend `(texte, échanges transmis, échanges du fil)` ;
    texte vide s'il n'y a rien à transmettre."""
    messages = historique(tours, courant, agent)
    echanges = [(messages[i]["content"], messages[i + 1]["content"]) for i in range(0, len(messages), 2)]
    retenus, taille, tronque = [], 0, False
    for question, reponse in reversed(echanges):
        bloc = f"Utilisateur : {question}\n\nAgent : {reponse}"
        if retenus and taille + len(bloc) > budget:
            break
        if len(bloc) > budget:
            # Un seul échange plus grand que le budget : la question entière, le
            # début de la réponse, et la coupe dite (relecture PR #101, FAIBLE 4).
            moitie = budget // 2
            if len(question) > moitie:
                question = question[:moitie] + "\n[… question tronquée …]"
            tete = f"Utilisateur : {question}\n\nAgent : "
            bloc = tete + reponse[:max(0, budget - len(tete))] + "\n[… réponse tronquée …]"
            tronque = True
        retenus.insert(0, bloc)
        taille += len(bloc)
    if not retenus:
        return "", 0, len(echanges)
    coupe = len(retenus) < len(echanges) or tronque
    # Phase 30 (US-87) : la même transcription sert une session neuve subie ;
    # seul le motif change (sinon : une autre version, US-83).
    entete = ("[Reprise de conversation] Tu reprends une conversation "
              + (motif or "commencée avec une autre version") + ". "
              f"Voici la transcription {('partielle de son dernier échange sur ' + str(len(echanges)) if len(retenus) == 1 else 'partielle de ses ' + str(len(retenus)) + ' derniers échanges sur ' + str(len(echanges))) if coupe else 'de ses échanges'}"
              ", sans le raisonnement. Poursuis à partir de là.")
    return entete + "\n\n" + "\n\n---\n\n".join(retenus) + "\n\n[Fin de la transcription — nouveau message ci-dessous]\n\n", len(retenus), len(echanges)


#: Le motif d'une reprise de relais (R1) : ce que la nouvelle session apprend
#: de ce qui l'amène.
MOTIF_RELAIS = "interrompue par une erreur de tour, et relayée par la personne"
FIN_TRANSCRIPTION = "[Fin de la transcription — nouveau message ci-dessous]\n\n"


def reprise_de_relais(tours: Iterable, agent: str, carnet: str) -> tuple[str, int, int]:
    """La reprise d'un relais (R1, US-96) : la transcription d'US-83, même
    budget, puis le bloc `carnet` (`chantiers.carnet_de_relais`) avant la fin
    — l'état durable est au carnet, le fil récent dans la transcription.
    Écrite au clic ; rend `(texte, échanges transmis, échanges du fil)`."""
    texte, transmis, total = transcription(tours, None, agent, motif=MOTIF_RELAIS)
    if texte:
        corps = texte[:-len(FIN_TRANSCRIPTION)] if texte.endswith(FIN_TRANSCRIPTION) else texte
    else:
        corps = (f"[Reprise de conversation] Tu reprends une conversation {MOTIF_RELAIS}. "
                 "Aucun échange abouti n'est à transmettre.\n\n")
    return corps + carnet + "\n\n" + FIN_TRANSCRIPTION, transmis, total


#: Les appels d'outils qu'un modèle écrit dans sa réponse : marqueurs LFM
#: (`<|tool_call_start|>…<|tool_call_end|>`) et balises `<tool_call>…</tool_call>`
#: (Qwen, Hermes…). Un marqueur ouvert jamais refermé court jusqu'à la fin.
_APPELS = re.compile(
    r"<\|tool_call_start\|>(.*?)(?:<\|tool_call_end\|>|$)|<tool_call>(.*?)(?:</tool_call>|$)",
    re.DOTALL,
)
_NOM_OUTIL = re.compile(r'"name"\s*:\s*"([\w.-]+)"|([A-Za-z_][\w.-]*)\s*\(')


def neutraliser_appels_outils(texte: str) -> str:
    """Remplace chaque appel d'outil écrit par le modèle par une phrase lisible
    qui nomme l'outil ; le reste du texte est rendu tel quel. Un fournisseur
    direct n'a pas d'outils : l'appel n'a rien fait, l'écran le dit.

    Limite connue : une réponse qui **cite** ces marqueurs, pour les expliquer,
    est neutralisée de la même façon — distinguer citer d'appeler n'est pas à
    la portée d'un motif. Le nom d'outil est le premier `"name"` du corps, sinon
    le premier `identifiant(` : il peut se tromper, sans conséquence."""
    def phrase(trouve: re.Match) -> str:
        corps = trouve.group(1) if trouve.group(1) is not None else (trouve.group(2) or "")
        nom = _NOM_OUTIL.search(corps)
        outil = (nom.group(1) or nom.group(2)) if nom else "inconnu"
        return f" [Le modèle a voulu utiliser l'outil « {outil} », qui n'existe pas ici : rien n'a été fait.] "
    return _APPELS.sub(phrase, texte).strip() if _APPELS.search(texte) else texte


#: Au plus trois raisons, chacune bornée : la note part dans un message, et un
#: tour qui accumulerait les refus ne doit pas gonfler le suivant.
_REFUS_MAX, _REFUS_BORNE = 3, 240


def note_refus_office(raisons: list[str]) -> str:
    """La note qui précède le message suivant d'un agent ACP après un refus
    d'office : le protocole ne porte pas de motif, l'agent croirait que la
    personne a refusé (séance du 2026-11-25)."""
    # Une raison cite le chemin que l'agent a demandé : aplatie sur une ligne,
    # elle ne peut pas ajouter de puce à une note signée de l'interface
    # (relecture adverse de la PR #283).
    lignes = [f"- {_tronquer(' '.join(str(r).split()), _REFUS_BORNE)}" for r in raisons[-_REFUS_MAX:]]
    if len(raisons) > _REFUS_MAX:
        lignes.insert(0, f"- (et {len(raisons) - _REFUS_MAX} autre(s) plus tôt)")
    from .permissions import APRES_UN_REFUS_OFFICE
    return ("Note de l'interface : au tour précédent, ces demandes ont été refusées d'office "
            f"par OBSIA-UI, pas par la personne. Pour chacune : {APRES_UN_REFUS_OFFICE}\n"
            + "\n".join(lignes))
