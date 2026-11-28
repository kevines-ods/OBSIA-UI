"""Configuration lue depuis l'environnement — jamais depuis le dépôt (§3/§4
du contrat OBSIA). Voir .env.example pour la liste des variables et leur
rôle.
"""

from __future__ import annotations

import math
import os
import sys
from dataclasses import dataclass, field
from urllib.parse import urlsplit


#: Borne haute du silence d'une demande d'écriture : une heure. Un sous-agent
#: attend, arrêté, pendant tout ce temps — au-delà, c'est une faute de frappe.
PLAFOND_DELAI_ECRITURE = 3600.0


@dataclass(frozen=True)
class Config:
    jeton: str
    hote: str
    port: int
    chemin_coffre: str
    dossier_donnees: str
    hote_public: str
    openai_base_url: str
    openai_cle_api: str
    # La voix (phase 16) : deux adresses de services du réseau privé. Vides par
    # défaut, et **c'est l'état normal** tant que le chantier « Voix et dictée »
    # du homelab n'est pas fait — l'absence d'adresse retire les commandes de
    # l'écran, elle ne casse rien (voix.py, critère 12).
    stt_url: str = ""
    tts_url: str = ""
    stt_modele: str = "whisper-1"
    tts_modele: str = "tts-1"
    tts_voix: str = ""
    # Un service vocal local est rapide ; un service qui ne répond pas en 30 s
    # ne répondra pas, et l'écran ne doit pas rester bloqué dessus.
    voix_delai: float = 30.0
    # Les notifications du téléphone (T4-3) : le serveur ntfy du réseau privé.
    # Sans adresse — ou sans jeton — la notification est **éteinte**, et c'est
    # un état normal : rien ne lève, rien ne bloque.
    # `OBSIA_UI_NTFY_URL` porte le serveur (le sujet s'y ajoute).
    ntfy_url: str = ""
    ntfy_sujet: str = "obsia-accords"
    # M1b — tours de membres permis par boucle d'équipe (`OBSIA_UI_BOUCLE_LIMITE`,
    # 10 par défaut, décision de Kev). Une valeur illisible ou < 1 est refusée
    # au démarrage.
    boucle_limite: int = 10
    # M2-2 — seuil du compteur de blocage au-delà duquel la boucle refait faits
    # et plan (`OBSIA_UI_BOUCLE_BLOCAGE`, 3), et nombre de remises à zéro permises
    # avant l'arrêt (`OBSIA_UI_BOUCLE_REMISES`, 2). Illisible ou négatif : refus.
    boucle_blocage: int = 3
    boucle_remises: int = 2
    # Le jeton d'écriture arrive par l'environnement, injecté par
    # `sops exec-env` depuis le fichier chiffré (`secret/messagerie/ntfy/token`) :
    # c'est la **valeur**, jamais un chemin, et l'application ne lit aucun
    # fichier de secret en clair (contrat §4). `repr=False` parce que le `repr`
    # d'une configuration finit dans un journal, et qu'un secret ne s'y recopie
    # jamais.
    ntfy_jeton: str = field(default="", repr=False)
    # Un téléphone qu'on n'a pas joint en cinq secondes ne sera pas joint : la
    # notification ne doit jamais retarder la demande qu'elle annonce.
    ntfy_delai: float = 5.0
    # Le terminal (US-16) ouvre un shell sur la machine à quiconque tient le
    # jeton : il est **éteint par défaut** et ne s'allume que par
    # `OBSIA_UI_TERMINAL=1` (US-47). Éteint, ses routes répondent 404 et la
    # page ne montre pas son bouton.
    terminal_actif: bool = False
    # Le dossier des worktrees (`OBSIA_UI_WORKTREES`) : un agent y écrit dans
    # les siens, `<agent>-*`. Vide, aucun worktree n'est une zone.
    dossier_worktrees: str = ""
    # Combien de secondes on attend un morceau de réponse d'un fournisseur direct
    # avant de dire qu'il ne répond pas (phase 18). Sur une machine sans carte
    # graphique, un modèle met plusieurs dizaines de secondes à se charger à sa
    # première activation : l'ancien délai figé à 10 s faisait échouer chaque
    # premier envoi. `OBSIA_UI_DELAI_MODELE`.
    delai_modele: float = 45.0
    # Combien de secondes on attend le **premier octet** d'une réponse de
    # fournisseur direct, avant de le dire muet. Le chargement à froid d'un
    # modèle (swap llama-swap : décharger le précédent puis charger le
    # nouveau, calage MTP compris) peut dépasser `delai_modele` ; le silence
    # en **cours** de réponse, lui, garde `delai_modele`. `OBSIA_UI_DELAI_DEMARRAGE`.
    delai_demarrage: float = 180.0
    # Le silence toléré d'un harness avant de le dire injoignable, en secondes.
    # `None` = la constante du pont (`providers/acp.py`, 300 s), lue **à chaque
    # attente** ; `OBSIA_UI_DELAI_REPONSE` peut la régler sans toucher au code
    # (Kev veut pouvoir poser 900 chez lui). Une valeur illisible, nulle ou
    # infinie est refusée au démarrage, comme `OBSIA_UI_DELAI_MODELE`.
    delai_reponse: float | None = None
    # T3b — combien de temps une demande d'écriture d'un sous-agent attend une
    # personne avant d'être refusée, en secondes. 600 par défaut : de quoi lire
    # un diff et trancher entre deux tâches, assez court pour qu'une absence ne
    # gèle pas la file. `OBSIA_UI_DELAI_ECRITURE` ; une valeur illisible, nulle,
    # infinie ou au-delà d'une heure est refusée au démarrage, comme
    # `OBSIA_UI_DELAI_REPONSE`.
    delai_ecriture: float = 600.0
    # Combien de temps un tour attend la réponse de la personne à une demande
    # d'accord avant de la dire expirée, en secondes (2026-11-20, retour de
    # Kev : travaillant depuis son téléphone, il voyait ses demandes expirer
    # avant même de les apercevoir). `OBSIA_UI_DELAI_PERMISSION` ; 180 par
    # défaut, plafonné à une heure comme `OBSIA_UI_DELAI_ECRITURE`.
    delai_permission: float = 180.0
    # Le modèle d'une session ouverte sans en préciser un, avant « le premier
    # que le serveur annonce » — qui peut être le plus lourd de la machine.
    # `OBSIA_UI_MODELE_PAR_DEFAUT`, vide par défaut.
    modele_par_defaut: str = ""
    # L'adresse publique de l'interface, **origine complète** avec son schéma
    # et son port (`https://mon-nom.example.org:8443`). Elle a priorité
    # sur `hote_public` pour l'appairage : derrière un nom public en HTTPS,
    # l'adresse `http://<ip>:<port>` n'ouvre plus rien, et le QR code envoyait
    # le téléphone sur une porte fermée. `OBSIA_UI_PUBLIC_URL`, vide par défaut.
    adresse_publique: str = ""
    # T3a du courrier — l'injection des messages reçus dans un tour neuf.
    # **Éteinte par défaut**, et c'est une décision, pas un oubli : marquer
    # `lu:` sans le geste qui traite enfermerait les messages dans un état que
    # rien ne dénoue, donc l'injection n'entre en service qu'avec la tranche
    # T3b. `OBSIA_UI_COURRIER_INJECTION=1` l'allume ; toute autre valeur
    # l'éteint, y compris une faute de frappe — on n'allume pas un tour de
    # courrier par accident.
    courrier_injection: bool = False


def _refuser_adresse_publique(raison: str, valeur: str | None = None) -> None:
    """Un refus bruyant, qui nomme la variable et donne un exemple juste.

    `valeur` n'est recopiée qu'autant qu'elle ne peut rien trahir : l'appelant
    ne passe que `scheme://netloc` privé de son userinfo, jamais la valeur
    brute. L'adresse d'appairage ressemble à `https://nom:8443/?token=…` :
    recopier la valeur écrirait le jeton dans le journal du service, et un
    `user:pass@` y écrirait le mot de passe. Un refus n'a besoin que de l'hôte
    pour qu'on sache quoi corriger.
    """
    detail = f"{valeur!r} : " if valeur is not None else ""
    print(
        f"OBSIA_UI_PUBLIC_URL {detail}{raison} — il faut une origine seule, "
        "par exemple https://mon-nom.example.org:8443 — sans chemin, "
        "sans requête ni fragment (laisser vide pour composer l'adresse "
        "depuis OBSIA_UI_PUBLIC_HOST).",
        file=sys.stderr,
    )
    sys.exit(1)


def _montrable(morceaux) -> str | None:
    """Ce qu'un message de refus a le droit de recopier : `scheme://netloc`.

    Le chemin, la requête et le fragment ne passent jamais : c'est là que se
    cache le jeton. Le `identifiant:motdepasse@` non plus : c'est le mot de
    passe. On garde donc le netloc **privé de son userinfo**
    (`netloc.rpartition("@")[2]`), pour que le refus nomme quand même l'hôte —
    sans quoi il ne dit pas quoi corriger. Rien si le schéma ou l'hôte manquent.
    """
    hote = morceaux.netloc.rpartition("@")[2]
    if not morceaux.scheme or not hote:
        return None
    return f"{morceaux.scheme}://{hote}"


def _valider_adresse_publique(brut: str) -> str:
    """Une origine seule, ou rien : `https://nom:8443`, jamais un chemin.

    Un chemin ou une requête collés dans la variable produiraient une adresse
    d'appairage fausse — `https://nom:8443/ui/?token=…` — que personne ne
    remarque avant le premier scan. Refusée au démarrage plutôt qu'à l'usage.
    Trois valeurs passaient encore et produisaient un QR faux sans le dire :
    un port hors bornes (la faute de frappe `84443`), une valeur non vide qui
    ne contient qu'une barre oblique, et un `user:pass@` — ces deux derniers
    finissaient dans le QR code, donc dans l'historique du téléphone.
    """
    if not brut.strip():
        return ""
    adresse = brut.strip().rstrip("/")
    if not adresse:
        _refuser_adresse_publique("ne contient aucune adresse")
    morceaux = urlsplit(adresse)
    if morceaux.username is not None or morceaux.password is not None:
        # `_montrable` a déjà retiré le userinfo : l'hôte reste nommé.
        _refuser_adresse_publique(
            "porte un identifiant ou un mot de passe, qui finirait recopié "
            "dans le QR code — la page d'appairage n'en a pas besoin",
            _montrable(morceaux),
        )
    if (
        morceaux.scheme not in ("http", "https")
        or not morceaux.netloc
        or morceaux.path
        or morceaux.query
        or morceaux.fragment
    ):
        _refuser_adresse_publique(
            "n'est pas une origine seule (schéma http ou https, un hôte, et rien d'autre)",
            _montrable(morceaux),
        )
    try:
        port = morceaux.port
    except ValueError:
        # Python lève aussi pour un port hors 0-65535 : c'est un nombre, mais
        # pas un port. Le dire ainsi évite d'envoyer Kev chercher un caractère
        # bizarre dans « 84443 ». Les chiffres viennent du netloc, rien d'autre.
        chiffres = morceaux.netloc.rpartition(":")[2]
        if chiffres.isdigit():
            _refuser_adresse_publique(
                f"porte le port {chiffres}, hors de 1-65535", _montrable(morceaux)
            )
        _refuser_adresse_publique(
            "porte un port qui n'est pas un nombre entre 1 et 65535", _montrable(morceaux)
        )
    if port is not None and not 1 <= port <= 65535:
        _refuser_adresse_publique(
            f"porte le port {port}, hors de 1-65535", _montrable(morceaux)
        )
    return adresse


def charger() -> Config:
    jeton = os.environ.get("OBSIA_UI_TOKEN", "")
    if not jeton:
        print(
            "OBSIA_UI_TOKEN n'est pas défini — exporter les variables "
            "d'environnement avant de démarrer (export OBSIA_UI_TOKEN=…, ou "
            "set -a puis . ./.env). Le serveur ne lit pas .env lui-même : "
            "seul le shell le source.",
            file=sys.stderr,
        )
        sys.exit(1)

    chemin_coffre = os.environ.get("OBSIA_VAULT_PATH", "")
    if not chemin_coffre:
        print(
            "OBSIA_VAULT_PATH n'est pas défini — pointer vers la racine du "
            "coffre parent (le dossier qui contient OBSIA/).",
            file=sys.stderr,
        )
        sys.exit(1)

    brut = os.environ.get("OBSIA_UI_DELAI_MODELE", "").strip()
    try:
        delai_modele = float(brut) if brut else 45.0
    except ValueError:
        delai_modele = -1.0
    # `nan` et `inf` se lisent comme des nombres, mais aucun socket ne les
    # accepte : refusés ici plutôt qu'au premier envoi (relecture de la PR #59).
    if not math.isfinite(delai_modele) or delai_modele <= 0:
        print(
            f"OBSIA_UI_DELAI_MODELE vaut {brut!r} : il faut un nombre de secondes "
            "plus grand que zéro (45 par défaut si la variable est vide).",
            file=sys.stderr,
        )
        sys.exit(1)

    # Le premier octet attend un chargement à froid : plus long que le silence
    # toléré ensuite, il ne doit jamais être plus court que `delai_modele`.
    brut = os.environ.get("OBSIA_UI_DELAI_DEMARRAGE", "").strip()
    try:
        delai_demarrage = float(brut) if brut else 180.0
    except ValueError:
        delai_demarrage = -1.0
    if not math.isfinite(delai_demarrage) or delai_demarrage <= 0:
        print(
            f"OBSIA_UI_DELAI_DEMARRAGE vaut {brut!r} : il faut un nombre de secondes "
            "plus grand que zéro (180 par défaut si la variable est vide).",
            file=sys.stderr,
        )
        sys.exit(1)
    # Un premier octet attendu moins longtemps que le silence toléré ensuite
    # n'a pas de sens : le chargement à froid est précisément ce qui dépasse le
    # silence. Refusé plutôt que de laisser un réglage contradictoire.
    if delai_demarrage < delai_modele:
        print(
            f"OBSIA_UI_DELAI_DEMARRAGE vaut {delai_demarrage:g} s : il doit être "
            f"au moins égal à OBSIA_UI_DELAI_MODELE ({delai_modele:g} s).",
            file=sys.stderr,
        )
        sys.exit(1)

    # Le silence toléré d'un harness : vide = la constante du pont (300 s),
    # donc `None` ici, et non 300 en dur — c'est le pont qui la porte.
    brut = os.environ.get("OBSIA_UI_DELAI_REPONSE", "").strip()
    try:
        delai_reponse = float(brut) if brut else None
    except ValueError:
        delai_reponse = -1.0
    if delai_reponse is not None and (not math.isfinite(delai_reponse) or delai_reponse <= 0):
        print(
            f"OBSIA_UI_DELAI_REPONSE vaut {brut!r} : il faut un nombre de secondes "
            "plus grand que zéro (300 par défaut si la variable est vide).",
            file=sys.stderr,
        )
        sys.exit(1)

    brut = os.environ.get("OBSIA_UI_BOUCLE_LIMITE", "").strip()
    try:
        boucle_limite = int(brut) if brut else 10
    except ValueError:
        boucle_limite = 0
    if boucle_limite < 1:
        print(
            f"OBSIA_UI_BOUCLE_LIMITE vaut {brut!r} : il faut un nombre entier de tours "
            "au moins égal à 1 (10 par défaut si la variable est vide).",
            file=sys.stderr,
        )
        sys.exit(1)

    valeurs_boucle = {}
    for nom, defaut, minimum in (("OBSIA_UI_BOUCLE_BLOCAGE", 3, 1), ("OBSIA_UI_BOUCLE_REMISES", 2, 0)):
        brut = os.environ.get(nom, "").strip()
        try:
            valeur = int(brut) if brut else defaut
        except ValueError:
            valeur = minimum - 1
        if valeur < minimum:
            print(f"{nom} vaut {brut!r} : il faut un nombre entier au moins égal à {minimum} "
                  f"({defaut} par défaut si la variable est vide).", file=sys.stderr)
            sys.exit(1)
        valeurs_boucle[nom] = valeur

    # T3b — combien de temps une demande d'écriture attend la personne.
    brut = os.environ.get("OBSIA_UI_DELAI_ECRITURE", "").strip()
    try:
        delai_ecriture = float(brut) if brut else 600.0
    except ValueError:
        delai_ecriture = -1.0
    if not math.isfinite(delai_ecriture) or delai_ecriture <= 0:
        print(
            f"OBSIA_UI_DELAI_ECRITURE vaut {brut!r} : il faut un nombre de secondes "
            "plus grand que zéro (600 par défaut si la variable est vide).",
            file=sys.stderr,
        )
        sys.exit(1)
    brut_permission = os.environ.get("OBSIA_UI_DELAI_PERMISSION", "").strip()
    try:
        delai_permission = float(brut_permission) if brut_permission else 180.0
    except ValueError:
        delai_permission = -1.0
    if not math.isfinite(delai_permission) or delai_permission <= 0 \
            or delai_permission > PLAFOND_DELAI_ECRITURE:
        print(
            f"OBSIA_UI_DELAI_PERMISSION vaut {brut_permission!r} : il faut un nombre de "
            f"secondes entre 1 et {PLAFOND_DELAI_ECRITURE:.0f} (une heure ; 180 par défaut).",
            file=sys.stderr,
        )
        sys.exit(1)
    if delai_ecriture > PLAFOND_DELAI_ECRITURE:
        # Un sous-agent est arrêté pendant toute l'attente : au-delà d'une
        # heure, une valeur tapée trop large (6000 au lieu de 600) tiendrait
        # une place sans que personne ne s'en aperçoive.
        print(
            f"OBSIA_UI_DELAI_ECRITURE vaut {brut!r} : le silence d'une demande "
            f"d'écriture ne peut pas dépasser {PLAFOND_DELAI_ECRITURE:.0f} s "
            "(une heure ; 600 s par défaut).",
            file=sys.stderr,
        )
        sys.exit(1)

    return Config(
        jeton=jeton,
        hote=os.environ.get("OBSIA_UI_HOST", "127.0.0.1"),
        port=int(os.environ.get("OBSIA_UI_PORT", "8080")),
        chemin_coffre=chemin_coffre,
        dossier_donnees=os.environ.get("OBSIA_UI_DATA", "data"),
        # l'adresse à laquelle le TÉLÉPHONE peut joindre ce service — pas
        # forcément la même que OBSIA_UI_HOST (0.0.0.0 n'est pas une
        # adresse qu'un autre appareil peut composer). À défaut, on
        # retombe sur OBSIA_UI_HOST : correct en local, à corriger dans
        # l'environnement pour un vrai appairage depuis le téléphone
        # (README).
        hote_public=os.environ.get(
            "OBSIA_UI_PUBLIC_HOST", os.environ.get("OBSIA_UI_HOST", "127.0.0.1")
        ),
        # second fournisseur (Phase 2) — optionnels au démarrage : l'absence
        # de clé ne bloque que la CRÉATION d'une session sur ce fournisseur,
        # jamais le démarrage du service (FournisseurMalConfigure, levée à
        # ce moment-là seulement, providers/openai_compat.py).
        openai_base_url=os.environ.get("OBSIA_UI_OPENAI_BASE_URL", "https://api.openai.com/v1"),
        openai_cle_api=os.environ.get("OBSIA_UI_OPENAI_API_KEY", ""),
        terminal_actif=os.environ.get("OBSIA_UI_TERMINAL", "") == "1",
        dossier_worktrees=os.path.expanduser(os.environ.get("OBSIA_UI_WORKTREES", "").strip()),
        # T3a du courrier : éteint sauf allumage explicite (voir le champ).
        courrier_injection=os.environ.get("OBSIA_UI_COURRIER_INJECTION", "") == "1",
        delai_modele=delai_modele,
        delai_demarrage=delai_demarrage,
        delai_reponse=delai_reponse,
        delai_ecriture=delai_ecriture,
        delai_permission=delai_permission,
        modele_par_defaut=os.environ.get("OBSIA_UI_MODELE_PAR_DEFAUT", "").strip(),
        stt_url=os.environ.get("OBSIA_UI_STT_URL", ""),
        tts_url=os.environ.get("OBSIA_UI_TTS_URL", ""),
        stt_modele=os.environ.get("OBSIA_UI_STT_MODELE", "whisper-1"),
        tts_modele=os.environ.get("OBSIA_UI_TTS_MODELE", "tts-1"),
        tts_voix=os.environ.get("OBSIA_UI_TTS_VOIX", ""),
        voix_delai=float(os.environ.get("OBSIA_UI_VOIX_DELAI", "30")),
        ntfy_url=os.environ.get("OBSIA_UI_NTFY_URL", "").strip().rstrip("/"),
        ntfy_sujet=os.environ.get("OBSIA_UI_NTFY_SUJET", "").strip() or "obsia-accords",
        boucle_limite=boucle_limite,
        boucle_blocage=valeurs_boucle["OBSIA_UI_BOUCLE_BLOCAGE"],
        boucle_remises=valeurs_boucle["OBSIA_UI_BOUCLE_REMISES"],
        ntfy_jeton=os.environ.get("OBSIA_UI_NTFY_JETON", "").strip(),
        ntfy_delai=float(os.environ.get("OBSIA_UI_NTFY_DELAI", "5")),
        adresse_publique=_valider_adresse_publique(
            os.environ.get("OBSIA_UI_PUBLIC_URL", "")
        ),
    )


def adresse_d_appairage(config: Config) -> str:
    """L'adresse que le téléphone doit ouvrir, jeton compris.

    Derrière un nom public, c'est elle et rien d'autre : le schéma et le port
    y sont, alors que `hote_public` ne les porte pas.
    """
    if config.adresse_publique:
        return f"{config.adresse_publique}/?token={config.jeton}"
    return f"http://{config.hote_public}:{config.port}/?token={config.jeton}"
