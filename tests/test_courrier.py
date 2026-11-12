#!/usr/bin/env python3
"""Vérification de la **tranche 2 du courrier inter-agents** : l'envoi seul.

La loi est l'annexe `contrat-courrier.md` du contrat (hors de ce dépôt) ; le
cadrage de la tranche dit les onze refus, les bornes et la carte.
Ce que ce fichier éprouve, et pourquoi chaque épreuve peut tomber :

  1. les onze refus du cadrage, un par un et paramétrés : chacun rend son code,
     sa phrase à lui, une carte refusée — et **zéro écriture** (l'arbre du
     coffre est identique avant et après) ;
  2. les deux bornes : 120 signes de sujet et 8 000 de corps passent, un signe
     de plus refuse ;
  3. le `de:` n'est jamais lu dans le bloc : un bloc qui le porte est refusé à
     la carte, et un écrivain à qui on le souffle écrit quand même l'agent de
     la conversation — c'est le même refus aux deux bouts ;
  4. un second envoi au même nom est refusé sans écraser : le premier message
     reste identique, octet pour octet ;
  5. `projet:` est normalisé (casse, accents, esperluette) et vérifié contre
     `0-PROJETS/` : le fichier porte le nom **réel** du dossier, pas celui qui
     a été tapé ;
  6. un envoi valide écrit **trois** choses, pas quatre : le message dans la
     boîte, son aperçu daté, la ligne de journal — et un journal en échec
     laisse la boîte vide (jamais de message sans trace) ;
  7. de bout en bout par le vrai serveur : le bloc quitte le fil, la carte
     porte les cinq champs et l'aperçu complet, rien n'est écrit avant la
     décision, « envoyer » écrit, rejouer est refusé sans second fichier, et un
     bloc refusé ne s'envoie pas même en forgeant la requête ;
  8. la clôture des blocs : un corps qui contient lui-même un bloc de code
     garde son corps entier quand le bloc s'ouvre de quatre accents graves, et
     le cas ambigu — ouvert de trois, du code ensuite — est **refusé** aux deux
     bouts, jamais coupé en silence.

Usage : python3 tests/test_courrier.py
"""

from __future__ import annotations

import datetime
import hashlib
import json
import os
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.dirname(__file__))

ICI = os.path.dirname(os.path.abspath(__file__))

import fake_ntfy  # noqa: E402
from obsia_ui import courrier  # noqa: E402

ECHECS = []

#: Un instant fixe : les noms de fichier du courrier portent l'heure, donc une
#: épreuve qui laisserait l'horloge décider ne dirait plus rien du nom.
QUAND = datetime.datetime(2026, 11, 11, 14, 30)
JOUR = "2026-11-11"


def verifier(nom: str, condition: bool, detail: str = "") -> None:
    marque = "OK " if condition else "ÉCHEC"
    print(f"[{marque}] {nom}" + (f" — {detail}" if detail else ""))
    if not condition:
        ECHECS.append(nom)


AGENT_MD = """---
name: {nom}
description: agent de test
read_only: false
---

Tu es l'agent de test « {nom} ».
"""


def coffre_de_test() -> str:
    """Un coffre minimal mais vrai : deux agents, deux projets, rien d'écrit."""
    racine = os.path.realpath(tempfile.mkdtemp(prefix="obsia-courrier-"))
    agents = os.path.join(racine, "OBSIA", "IA", "agents")
    os.makedirs(agents)
    for nom in ("assistant", "batisseur", "administrateur"):
        with open(os.path.join(agents, f"{nom}.md"), "w", encoding="utf-8") as f:
            f.write(AGENT_MD.format(nom=nom))
    for projet in ("obsia", "OBSIA-UI", "Mémoire & co"):
        os.makedirs(os.path.join(racine, "0-PROJETS", projet))
    return racine


def arbre(racine: str) -> dict:
    """L'état du coffre : chaque fichier et son empreinte — pour dire « rien »."""
    etat = {}
    for dossier, _, fichiers in os.walk(racine):
        for nom in fichiers:
            chemin = os.path.join(dossier, nom)
            with open(chemin, "rb") as f:
                etat[os.path.relpath(chemin, racine)] = hashlib.sha256(f.read()).hexdigest()
    return etat


def bloc(pour="administrateur", projet="obsia", sujet="Objet du message",
         corps="Le corps du message.", de=None, autre=None) -> dict:
    """Un bloc `message` bien formé, qu'un paramètre suffit à rendre fautif.

    Le bloc a la forme que `extraire` rend : le corps, et le drapeau
    d'ambiguïté — faux, sauf quand c'est l'ambiguïté elle-même qu'on éprouve.
    """
    tete = []
    if de is not None:
        tete.append(f"de: {de}")
    if pour is not None:
        tete.append(f"pour: {pour}")
    if projet is not None:
        tete.append(f"projet: {projet}")
    if sujet is not None:
        tete.append(f"sujet: {sujet}")
    if autre:
        tete.extend(autre)
    return {"corps": "\n".join(tete) + "\n---\n" + corps, "ambigu": False}


def texte_ecrit(racine: str, nom: str) -> str:
    with open(os.path.join(racine, "_MAINTENANCE", "courrier", nom), encoding="utf-8") as f:
        return f.read()


def _lignes_de_journal(racine: str) -> str:
    chemin = os.path.join(racine, "_MAINTENANCE", "journal.md")
    if not os.path.exists(chemin):
        return ""
    with open(chemin, encoding="utf-8") as f:
        return f.read()


def preparer_nom_pris(racine: str) -> None:
    """Un message porte déjà le nom que celui-ci demanderait."""
    dossier = os.path.join(racine, "_MAINTENANCE", "courrier")
    os.makedirs(dossier, exist_ok=True)
    with open(os.path.join(dossier, "2026-11-11-14h30-assistant-objet-du-message.md"),
              "w", encoding="utf-8") as f:
        f.write("---\nkind: message\nde: assistant\n---\n\ndéjà là.\n")


#: Les onze refus du cadrage : (code attendu, blocs du tour, préparation,
#: l'écrivain le refuse-t-il aussi ?). L'écrivain ne voit qu'**un** bloc — c'est
#: la carte qui voit le tour — donc `second_bloc` n'a pas d'épreuve d'écriture :
#: la porte du tour l'arrête avant, et c'est la seule porte ; la forge de requête
#: de bout en bout montre, elle, qu'on n'écrit pas par-dessus la carte.
CAS_DE_REFUS = [
    ("sans_bloc", [], None, False),
    ("second_bloc", [bloc(), bloc(sujet="Un autre sujet")], None, False),
    ("sans_separateur", [{"corps": "pour: administrateur\nprojet: obsia\nsujet: Objet du message",
                          "ambigu": False}], None, True),
    ("de_dans_le_bloc", [bloc(de="visionnaire")], None, False),
    ("cle_inconnue", [bloc(autre=["lu: []"])], None, True),
    ("cle_manquante", [bloc(projet=None)], None, True),
    ("adresses_vides", [bloc(pour="", projet="")], None, True),
    ("sujet_vide", [bloc(sujet="")], None, True),
    ("pour_inconnu", [bloc(pour="fantome")], None, True),
    ("projet_inconnu", [bloc(projet="projet-qui-n-existe-pas")], None, True),
    ("corps_vide", [bloc(corps="")], None, True),
    ("trop_long", [bloc(sujet="s" * (courrier.LONGUEUR_SUJET + 1))], None, True),
    ("nom_pris", [bloc()], preparer_nom_pris, True),
]


def verifier_les_refus() -> None:
    """Les onze refus : leur code, leur phrase, et aucune écriture."""
    motifs = {}
    for code, blocs, preparation, ecrivain_le_refuse in CAS_DE_REFUS:
        racine = coffre_de_test()
        if preparation is not None:
            preparation(racine)
        avant = arbre(racine)
        carte = courrier.analyser(racine, blocs, "assistant", QUAND)
        obtenu = (carte.get("refus") or {}).get("code")
        verifier(f"refus `{code}` : la carte est refusée, avec son code",
                 carte["statut"] == "refuse" and obtenu == code,
                 f"{carte['statut']} / {obtenu} / {(carte.get('refus') or {}).get('motif')}")
        verifier(f"refus `{code}` : la carte dit pourquoi, en une phrase",
                 bool((carte.get("refus") or {}).get("motif")))
        verifier(f"refus `{code}` : la carte ne propose pas d'envoyer", not carte.get("nom"))
        if blocs and ecrivain_le_refuse:
            refus, ecrit = courrier.ecrire(racine, blocs[0], "assistant", QUAND)
            verifier(f"refus `{code}` : l'écrivain refuse aussi, avec le même code",
                     ecrit is None and (refus or {}).get("code") == code,
                     f"{(refus or {}).get('code')} / {ecrit}")
        verifier(f"refus `{code}` : zéro écriture — l'arbre du coffre est identique",
                 arbre(racine) == avant,
                 sorted(set(arbre(racine)) ^ set(avant)))
        motifs[code] = (carte.get("refus") or {}).get("motif")
    verifier("les refus ne se confondent pas : un code, une phrase",
             len(set(motifs.values())) == len(CAS_DE_REFUS),
             len(set(motifs.values())))


def verifier_les_bornes() -> None:
    """120 signes de sujet, 8 000 de corps : à la borne ça passe, un de plus non."""
    racine = coffre_de_test()
    juste = courrier.analyser(racine, [bloc(sujet="s" * courrier.LONGUEUR_SUJET,
                                            corps="c" * courrier.LONGUEUR_CORPS)],
                              "assistant", QUAND)
    verifier("120 signes de sujet et 8 000 de corps : le message passe",
             juste["statut"] == "en_attente", juste.get("refus"))
    trop_sujet = courrier.analyser(racine, [bloc(sujet="s" * (courrier.LONGUEUR_SUJET + 1))],
                                   "assistant", QUAND)
    verifier("un sujet d'un signe de trop est refusé",
             (trop_sujet.get("refus") or {}).get("code") == "trop_long")
    trop_corps = courrier.analyser(racine, [bloc(corps="c" * (courrier.LONGUEUR_CORPS + 1))],
                                   "assistant", QUAND)
    verifier("un corps d'un signe de trop est refusé",
             (trop_corps.get("refus") or {}).get("code") == "trop_long")
    verifier("les bornes du cadrage sont bien 120 et 8 000",
             (courrier.LONGUEUR_SUJET, courrier.LONGUEUR_CORPS) == (120, 8000))


def verifier_le_de() -> None:
    """`de:` forcé par l'interface : ni lu dans le bloc, ni cru sur parole."""
    racine = coffre_de_test()
    carte = courrier.analyser(racine, [bloc(de="visionnaire")], "batisseur", QUAND)
    verifier("un bloc qui porte `de:` est refusé à la carte",
             (carte.get("refus") or {}).get("code") == "de_dans_le_bloc")
    verifier("la carte d'un bloc refusé ne devine pas l'expéditeur",
             not carte.get("apercu"), carte.get("apercu"))
    refus, ecrit = courrier.ecrire(racine, bloc(de="visionnaire"), "batisseur", QUAND)
    verifier("l'écrivain ne lit jamais `de:` dans le bloc : le fichier est écrit",
             refus is None and ecrit is not None, refus)
    if ecrit:
        texte = texte_ecrit(racine, ecrit["nom"])
        verifier("l'en-tête porte l'agent de la conversation, pas la valeur du bloc",
                 "\nde: batisseur\n" in texte and "visionnaire" not in texte, texte[:120])


def verifier_le_second_envoi() -> None:
    """Deux envois au même nom : le second refuse, le premier ne bouge pas."""
    racine = coffre_de_test()
    refus, premier = courrier.ecrire(racine, bloc(), "assistant", QUAND)
    verifier("le premier envoi écrit son message", refus is None and premier is not None, refus)
    if premier is None:
        return
    texte_avant = texte_ecrit(racine, premier["nom"])
    refus, second = courrier.ecrire(racine, bloc(), "assistant", QUAND)
    verifier("le second envoi au même nom est refusé",
             second is None and (refus or {}).get("code") == "nom_pris", refus)
    verifier("le second envoi n'a rien écrasé : le premier message est intact",
             texte_ecrit(racine, premier["nom"]) == texte_avant)


def verifier_le_projet() -> None:
    """`projet:` normalisé (casse, accents, esperluette), nom réel en tête."""
    racine = coffre_de_test()
    refus, ecrit = courrier.ecrire(racine, bloc(projet="MEMOIRE & CO", pour="Administrateur"),
                                   "assistant", QUAND)
    verifier("un projet tapé en capitales sans accent est reconnu",
             refus is None and ecrit is not None, refus)
    if ecrit is None:
        return
    texte = texte_ecrit(racine, ecrit["nom"])
    verifier("le fichier porte le nom réel du dossier, pas celui qui a été tapé",
             "\nprojet: Mémoire & co\n" in texte, texte[:160])
    verifier("le destinataire aussi : le nom réel de l'agent",
             "\npour: administrateur\n" in texte, texte[:160])
    refus, _ = courrier.ecrire(racine, bloc(projet="INCONNU"), "assistant", QUAND)
    verifier("un projet absent de 0-PROJETS/ est refusé",
             (refus or {}).get("code") == "projet_inconnu", refus)


def verifier_l_ecriture() -> None:
    """Un envoi valide écrit trois choses, pas quatre — et jamais sans trace."""
    racine = coffre_de_test()
    os.makedirs(os.path.join(racine, "_MAINTENANCE", "courrier"))
    avant = arbre(racine)
    refus, ecrit = courrier.ecrire(racine, bloc(), "assistant", QUAND)
    verifier("l'envoi valide est accepté", refus is None and ecrit is not None, refus)
    apres = arbre(racine)
    ajoutes = sorted(set(apres) - set(avant))
    verifier("trois choses écrites, pas quatre : message, aperçu daté, ligne de journal",
             len(ajoutes) == 3, ajoutes)
    verifier("le message est dans la boîte",
             bool(ecrit) and ecrit["chemin"].startswith(os.path.join("_MAINTENANCE", "courrier")),
             ecrit)
    verifier("l'aperçu daté est dans `_MAINTENANCE/previews/`",
             any(a.startswith(os.path.join("_MAINTENANCE", "previews")) for a in ajoutes), ajoutes)
    verifier("la ligne de journal est datée et nomme le message",
             any(a == os.path.join("_MAINTENANCE", "journal.md") for a in ajoutes)
             and _lignes_de_journal(racine).count(
                 f"- {JOUR} — envoi d'un message de `assistant`") == 1, _lignes_de_journal(racine))
    if ecrit:
        texte = texte_ecrit(racine, ecrit["nom"])
        verifier("le message est une note du courrier : `kind`, `date`, `sujet`, corps",
                 texte.startswith("---\nkind: message\ndate: 2026-11-11\n")
                 and '\nsujet: "Objet du message"\n' in texte
                 and texte.endswith("\nLe corps du message.\n"), texte[:200])
        verifier("le nom du message est daté à l'heure, et c'est celui que la carte annonce",
                 ecrit["nom"] == "2026-11-11-14h30-assistant-objet-du-message.md", ecrit["nom"])

    # Le journal en échec : rien dans la boîte, mais l'aperçu reste (rien n'a
    # été posé, donc il n'existe pas de message sans trace).
    racine = coffre_de_test()
    os.makedirs(os.path.join(racine, "_MAINTENANCE", "courrier"))
    os.makedirs(os.path.join(racine, "_MAINTENANCE", "journal.md"))
    refus, ecrit = courrier.ecrire(racine, bloc(), "assistant", QUAND)
    verifier("un journal en échec refuse l'envoi",
             ecrit is None and (refus or {}).get("code") == "journal_en_echec", refus)
    verifier("un journal en échec laisse la boîte vide : jamais de message sans trace",
             os.listdir(os.path.join(racine, "_MAINTENANCE", "courrier")) == [],
             os.listdir(os.path.join(racine, "_MAINTENANCE", "courrier")))


def verifier_la_boite_creee() -> None:
    """La boîte est une zone du coffre : elle se crée si elle manque."""
    racine = coffre_de_test()
    refus, ecrit = courrier.ecrire(racine, bloc(), "assistant", QUAND)
    verifier("un envoi dans un coffre sans boîte la crée, et écrit dedans",
             refus is None and ecrit is not None
             and os.path.exists(os.path.join(racine, ecrit["chemin"])), refus)


#: Un message dont le corps contient lui-même un bloc de code : le bloc s'ouvre
#: de quatre accents graves, comme la règle des blocs de code de CommonMark le
#: demande, et la clôture de quatre ne peut pas être confondue avec celles de
#: trois qui sont dans le corps.
TEXTE_QUATRE_ACCENTS = """J'ai préparé ce message.

````message
pour: administrateur
projet: obsia
sujet: Un corps avec du code
---

Le correctif tient en trois lignes :

```python
print("bonjour")
```

Voilà.
````
"""

#: Le même message, ouvert de trois accents graves : la première clôture
#: intérieure referme le bloc avant la fin. C'est le défaut à corriger — la
#: coupe ne doit pas passer inaperçue.
TEXTE_TROIS_ACCENTS = """J'ai préparé ce message.

```message
pour: administrateur
projet: obsia
sujet: Un corps avec du code
---

Le correctif tient en trois lignes :

```python
print("bonjour")
```

Voilà.
```
"""

#: Un bloc de trois accents graves, bien formé, suivi d'un exemple de code dans
#: la suite de la réponse : indistinguable, pour un lecteur, du message tronqué
#: ci-dessus. Le refus est assumé, et la sortie est la même : ouvrir de quatre.
TEXTE_CLOTURE_PUIS_CODE = """```message
pour: administrateur
projet: obsia
sujet: Objet du message
---

Le corps du message.
```

Et un exemple de code ensuite :

```python
print("bonjour")
```
"""

#: Le même, ouvert de quatre : plus d'ambiguïté, le message passe.
TEXTE_QUATRE_PUIS_CODE = """````message
pour: administrateur
projet: obsia
sujet: Objet du message
---

Le corps du message.
````

Et un exemple de code ensuite :

```python
print("bonjour")
```
"""


def verifier_la_cloture() -> None:
    """Un corps qui contient un bloc de code : jamais de coupe muette."""
    racine = coffre_de_test()
    propre, blocs = courrier.extraire(TEXTE_QUATRE_ACCENTS)
    verifier("un bloc ouvert de quatre accents graves est lu", len(blocs) == 1, len(blocs))
    corps = blocs[0]["corps"] if blocs else ""
    verifier("le corps garde son bloc de code entier, clôture comprise",
             "```python" in corps and 'print("bonjour")' in corps and "Voilà." in corps,
             corps)
    verifier("le bloc ne reste pas en clair dans le fil", 'print("bonjour")' not in propre,
             propre)
    carte = courrier.analyser(racine, blocs, "assistant", QUAND)
    verifier("la carte du bloc long s'ouvre, corps entier",
             carte["statut"] == "en_attente" and "```python" in carte["corps"],
             carte.get("refus"))
    _, blocs = courrier.extraire(TEXTE_TROIS_ACCENTS)
    carte = courrier.analyser(racine, blocs, "assistant", QUAND)
    verifier("un bloc de trois accents graves qui contient du code est refusé, pas tronqué",
             (carte.get("refus") or {}).get("code") == "cloture_ambigue",
             (carte.get("refus") or {}).get("code"))
    verifier("le refus dit la sortie : quatre accents graves",
             "quatre" in ((carte.get("refus") or {}).get("motif") or ""),
             (carte.get("refus") or {}).get("motif"))
    avant = arbre(racine)
    refus, ecrit = courrier.ecrire(racine, blocs[0], "assistant", QUAND)
    verifier("l'écrivain refuse le même bloc, avec le même code",
             ecrit is None and (refus or {}).get("code") == "cloture_ambigue", refus)
    verifier("le bloc ambigu n'écrit rien du tout", arbre(racine) == avant)
    _, blocs = courrier.extraire(TEXTE_CLOTURE_PUIS_CODE)
    carte = courrier.analyser(racine, blocs, "assistant", QUAND)
    verifier("un bloc de trois accents graves suivi d'un bloc de code est refusé aussi",
             (carte.get("refus") or {}).get("code") == "cloture_ambigue",
             (carte.get("refus") or {}).get("code"))
    _, blocs = courrier.extraire(TEXTE_QUATRE_PUIS_CODE)
    carte = courrier.analyser(racine, blocs, "assistant", QUAND)
    verifier("ouvert de quatre accents graves, il passe sans être refusé",
             carte["statut"] == "en_attente", carte.get("refus"))


# --------------------------------------------------------------------------
# De bout en bout : le vrai serveur, un faux agent qui propose un message
# --------------------------------------------------------------------------

def requete(methode: str, url: str, jeton: str, corps: dict | None = None) -> tuple[int, dict]:
    data = json.dumps(corps).encode("utf-8") if corps is not None else None
    req = urllib.request.Request(
        url,
        data=data,
        method=methode,
        headers={"Authorization": f"Bearer {jeton}", "Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=5) as rep:
            return rep.status, json.loads(rep.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        return exc.code, json.loads(exc.read().decode("utf-8"))


def attendre(predicat, description: str, delai: float = 10.0):
    """Attend qu'un état arrive — ou rend None. Un test qui attend pour
    toujours est un test qui ne dit plus rien."""
    fin = time.time() + delai
    while time.time() < fin:
        try:
            valeur = predicat()
        except (KeyError, IndexError, urllib.error.URLError):
            valeur = None
        if valeur:
            return valeur
        time.sleep(0.1)
    print(f"      (jamais arrivé : {description})")
    return None


def fabriquer_agent(reponse: str) -> str:
    """Un dossier dont l'`opencode` répond `reponse` — un tour, puis il se tait."""
    dossier = tempfile.mkdtemp(prefix="bin-courrier-")
    chemin = os.path.join(dossier, "opencode")
    with open(chemin, "w", encoding="utf-8") as f:
        f.write(
            f"#!{sys.executable}\n"
            "import os, sys\n"
            f"os.environ['FAKE_ACP_REPONSE'] = {reponse!r}\n"
            f"sys.path.insert(0, {ICI!r})\n"
            "import fake_agent_acp\n"
            "fake_agent_acp.main()\n"
        )
    os.chmod(chemin, 0o755)
    return dossier


PROPOSITION = """J'ai préparé un message pour l'administrateur, à vous de décider.

```message
pour: administrateur
projet: obsia
sujet: Le découpage est livré
---
Bonjour, le découpage de app.js est livré en treize fichiers ; il ne reste
qu'à relire la tranche 2 du courrier.
```
"""

PROPOSITION_REFUSEE = """J'ai préparé un message, mais je l'ai signé moi-même.

```message
de: visionnaire
pour: administrateur
projet: obsia
sujet: Un message mal signé
---
Ce message ne doit pas partir.
```
"""


def verifier_de_bout_en_bout(racine: str, base: str, jeton: str) -> None:
    """La carte, la décision, l'écriture — et les refus tenus jusqu'au bout."""
    id_session = requete("POST", f"{base}/sessions", jeton,
                         {"agent": "assistant", "fournisseur": "acp", "modele": "opencode"})[1]["id"]
    requete("POST", f"{base}/sessions/{id_session}/tours", jeton,
            {"instruction": "prépare un message pour l'administrateur"})
    tour = attendre(
        lambda: (lambda etat: etat["tours"][-1] if etat["tours"] and
                 etat["tours"][-1].get("courrier") else None)(
                     requete("GET", f"{base}/sessions/{id_session}", jeton)[1]),
        "la carte du message apparaît sur le tour",
    )
    carte = (tour or {}).get("courrier") or {}
    verifier("le bloc `message` quitte le fil : il ne reste plus dans la réponse",
             bool(tour) and "```message" not in tour["reponse"], (tour or {}).get("reponse"))
    verifier("la carte est en attente de décision, et ne propose pas d'elle-même",
             carte.get("statut") == "en_attente", carte)
    verifier("la carte porte les cinq champs lisibles",
             (carte.get("de"), carte.get("pour"), carte.get("projet"), carte.get("sujet"),
              carte.get("date")) == ("assistant", "administrateur", "obsia",
                                     "Le découpage est livré", datetime.date.today().isoformat()),
             {cle: carte.get(cle) for cle in ("de", "pour", "projet", "sujet", "date")})
    verifier("la carte montre l'aperçu complet du fichier avant l'écriture",
             "kind: message" in (carte.get("apercu") or "")
             and "le découpage de app.js est livré en treize fichiers" in (carte.get("apercu") or ""),
             (carte.get("apercu") or "")[:200])
    verifier("la carte annonce le nom du fichier",
             (carte.get("nom") or "").startswith(datetime.date.today().isoformat())
             and carte.get("nom", "").endswith(".md"), carte.get("nom"))
    boite = os.path.join(racine, "_MAINTENANCE", "courrier")
    verifier("RIEN n'est écrit dans la boîte tant que la personne n'a pas décidé",
             not os.path.isdir(boite) or os.listdir(boite) == [],
             os.listdir(boite) if os.path.isdir(boite) else "pas de boîte")

    code, corps = requete("POST", f"{base}/sessions/{id_session}/courrier", jeton,
                          {"tour": tour["id"], "decision": "envoyer"})
    verifier("la décision « envoyer » est acceptée (200)", code == 200, f"reçu {code} — {corps}")
    envoye = corps.get("courrier") or {}
    verifier("la carte dit l'envoi fait, et où", envoye.get("statut") == "envoye"
             and os.path.exists(os.path.join(racine, envoye.get("chemin", ""))), envoye.get("chemin"))
    fichier = os.path.join(racine, envoye.get("chemin", ""))
    texte = ""
    if os.path.exists(fichier):
        with open(fichier, encoding="utf-8") as f:
            texte = f.read()
    verifier("le fichier écrit porte l'agent de la conversation en en-tête",
             "\nde: assistant\n" in texte, texte[:160])
    verifier("le fichier écrit porte le destinataire, le projet et le sujet",
             "\npour: administrateur\n" in texte and "\nprojet: obsia\n" in texte
             and 'sujet: "Le découpage est livré"' in texte, texte[:200])
    verifier("aucun fichier de plus : un message, un aperçu, une ligne de journal",
             sorted(os.listdir(boite)) == [os.path.basename(fichier)], os.listdir(boite))

    code, corps = requete("POST", f"{base}/sessions/{id_session}/courrier", jeton,
                          {"tour": tour["id"], "decision": "envoyer"})
    verifier("rejouer la décision est refusé (409) et n'écrit pas un second message",
             code == 409 and (corps.get("code") == "deja_tranche"
                              or corps.get("code") == "nom_pris")
             and sorted(os.listdir(boite)) == [os.path.basename(fichier)],
             f"{code} — {corps}")

    # Un second tour, dans une autre session : le bloc est mal signé.
    os.environ["PATH"] = fabriquer_agent(PROPOSITION_REFUSEE)
    id_session = requete("POST", f"{base}/sessions", jeton,
                         {"agent": "assistant", "fournisseur": "acp", "modele": "opencode"})[1]["id"]
    requete("POST", f"{base}/sessions/{id_session}/tours", jeton, {"instruction": "prépare un message"})
    tour = attendre(
        lambda: (lambda etat: etat["tours"][-1] if etat["tours"] and
                 etat["tours"][-1].get("courrier") else None)(
                     requete("GET", f"{base}/sessions/{id_session}", jeton)[1]),
        "la carte du message refusé apparaît sur le tour",
    )
    carte = (tour or {}).get("courrier") or {}
    verifier("un bloc qui porte `de:` est refusé à la carte, avec sa phrase",
             carte.get("statut") == "refuse"
             and (carte.get("refus") or {}).get("code") == "de_dans_le_bloc"
             and "de:" in (carte.get("refus") or {}).get("motif", ""), carte.get("refus"))
    avant = sorted(os.listdir(boite))
    code, corps = requete("POST", f"{base}/sessions/{id_session}/courrier", jeton,
                          {"tour": tour["id"], "decision": "envoyer"})
    verifier("une carte refusée ne s'envoie pas, même en forgeant la requête",
             code == 409 and corps.get("code") == "de_dans_le_bloc"
             and sorted(os.listdir(boite)) == avant, f"{code} — {corps}")

    code, corps = requete("POST", f"{base}/sessions/{id_session}/courrier", jeton,
                          {"tour": tour["id"], "decision": "peut-être"})
    verifier("une décision qui n'en est pas une est refusée (400)",
             code == 400 and corps.get("code") == "decision_inconnue", f"{code} — {corps}")
    code, corps = requete("POST", f"{base}/sessions/{id_session}/courrier", jeton,
                          {"tour": "tour-qui-n-existe-pas", "decision": "envoyer"})
    verifier("un tour sans message est refusé (409)",
             code == 409 and corps.get("code") == "sans_courrier", f"{code} — {corps}")


def main() -> int:
    verifier_les_refus()
    verifier_les_bornes()
    verifier_le_de()
    verifier_le_second_envoi()
    verifier_le_projet()
    verifier_l_ecriture()
    verifier_la_boite_creee()
    verifier_la_cloture()

    racine = os.path.realpath(tempfile.mkdtemp(prefix="obsia-ui-courrier-"))
    dossier_agents = os.path.join(racine, "OBSIA", "IA", "agents")
    os.makedirs(dossier_agents)
    for nom in ("assistant", "administrateur"):
        with open(os.path.join(dossier_agents, f"{nom}.md"), "w", encoding="utf-8") as f:
            f.write(AGENT_MD.format(nom=nom))
    os.makedirs(os.path.join(racine, "0-PROJETS", "obsia"))

    os.environ["OBSIA_UI_TOKEN"] = "jeton-de-test"
    os.environ["OBSIA_VAULT_PATH"] = racine
    os.environ["OBSIA_UI_HOST"] = "127.0.0.1"
    os.environ["OBSIA_UI_PORT"] = "0"
    os.environ["OBSIA_UI_DATA"] = os.path.join(racine, "data")
    os.environ["PATH"] = fabriquer_agent(PROPOSITION)

    ntfy_faux = fake_ntfy.demarrer()
    from obsia_ui import config, server

    jeton = "jeton-de-test"
    srv = server.construire_serveur(config.charger())
    base = f"http://127.0.0.1:{srv.server_address[1]}"
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    time.sleep(0.2)
    print(f"serveur de test à l'écoute sur {base}\n")
    try:
        verifier_de_bout_en_bout(racine, base, jeton)
    finally:
        srv.shutdown()
        ntfy_faux.arreter()

    print()
    if ECHECS:
        print(f"{len(ECHECS)} épreuve(s) en échec :")
        for nom in ECHECS:
            print(f"  - {nom}")
        return 1
    print("Toutes les épreuves du courrier (tranche 2) passent.")
    return 0


if __name__ == "__main__":
    main()
    sys.exit(1 if ECHECS else 0)
