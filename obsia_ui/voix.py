"""La voix — dicter un message, écouter une réponse (phase 16, US-28 à US-30).

Deux services du réseau privé s'en chargent : la **reconnaissance vocale** (un
fichier audio entre, du texte sort) et la **synthèse vocale** (du texte entre,
un fichier audio sort). Tous deux parlent la même langue HTTP que le reste du
projet, et c'est `urllib` du socle standard qui leur parle : **aucune
dépendance n'entre dans le dépôt** (critère 12). Pas de bibliothèque audio non
plus — l'audio ne fait que traverser, l'interface l'enregistre et le relit avec
ce que le navigateur sait déjà faire.

Le point qui compte : **ces deux services n'existent pas encore** sur le
homelab (`PROJETS/Homelab/Voix et dictée/`, quatre étapes, la première à
faire). C'est une situation prévue, pas un incident : sans adresse configurée,
les deux commandes sont **indisponibles** — elles ne s'affichent pas, rien ne
lève, et le reste de l'interface ne s'en aperçoit pas. Avec une adresse mais le
service éteint, le refus **nomme le service** et le tour n'est pas perdu
(critère 12, US-30).

Les témoins de cette promesse sont dans `tests/test_voix.py` : deux
serveurs jetables y tiennent les rôles, et l'un des deux se tait exprès.
"""

from __future__ import annotations

import json
import re
import socket
import urllib.error
import urllib.parse
import urllib.request
import uuid

# Les noms sont ceux que l'interface affiche : ils disent **quel** service
# manque. « Service indisponible » ne dirait rien à qui doit aller le rallumer.
NOM_DICTEE = "reconnaissance vocale"
NOM_ECOUTE = "synthèse vocale"

# Un fichier audio plus gros que ça n'arrive pas d'un téléphone pour un message
# dicté : c'est déjà plusieurs minutes de parole.
TAILLE_MAX = 25 * 1024 * 1024

# Au-delà, on refuse d'envoyer plus : occuper un service vocal partagé avec un
# texte qui n'est pas un tour rendrait la voix lente pour tout le monde.
TEXTE_MAX = 4000

# La forme d'un type MIME, et rien d'autre : `type/sous-type`, sans espace ni
# retour à la ligne. Un type qui n'a pas cette forme ne part pas tel quel vers
# le service — il est remplacé par `application/octet-stream`.
TYPE_MIME = re.compile(r"[-\w.+]+/[-\w.+]+")


class ServiceVocalInjoignable(Exception):
    """Le service est configuré, mais on ne l'a pas joint.

    Elle porte `nom` (le service tel que l'interface le nomme) et `service`
    (hôte et port, jamais le chemin). Le message est prêt à être affiché.
    """

    def __init__(self, nom: str, service: str, raison: str):
        self.nom = nom
        self.service = service
        self.raison = raison
        super().__init__(
            f"Le service de {nom} ne répond pas"
            + (f" ({service})" if service else "")
            + f" : {raison}. Le message reste dans la zone, rien n'est perdu."
        )


class ReponseInattendue(Exception):
    """Le service a répondu, mais pas ce qu'on lui demandait."""


class DicteeVide(Exception):
    """Le service a rendu un texte vide : il n'a rien entendu.

    Ce n'est pas une panne — c'est ce qui arrive quand on parle dans le vide.
    """


def service(adresse: str) -> str:
    """« <adresse-de-la-machine>:9000 » — l'hôte et le port, jamais le chemin ni un jeton.

    Le chemin d'une adresse peut porter un identifiant, et l'écran se lit
    par-dessus une épaule : ce qui s'affiche ne doit pas être un secret.
    """
    if not adresse:
        return ""
    morceaux = urllib.parse.urlsplit(adresse)
    return morceaux.netloc or adresse


def etat(config) -> dict:
    """Ce que l'interface a le droit d'afficher comme commandes.

    `disponible` veut dire **configuré**, pas **joignable** : sonder à chaque
    chargement de page ferait attendre l'écran pour un service qui n'existe pas
    encore, et l'écran n'a pas à payer ce délai. La panne se dit au moment du
    geste, quand elle coûte quelque chose.
    """
    return {
        "dictee": {
            "nom": NOM_DICTEE,
            "disponible": bool(config.stt_url),
            "service": service(config.stt_url),
        },
        "ecoute": {
            "nom": NOM_ECOUTE,
            "disponible": bool(config.tts_url),
            "service": service(config.tts_url),
        },
        # La page borne sa propre attente un peu au-delà de celle du serveur.
        "delai": _delai(config),
    }


def _delai(config) -> float:
    return float(getattr(config, "voix_delai", 30.0))


def _envoyer(requete, nom: str, adresse: str, delai: float) -> tuple[bytes, str]:
    """Exécute la requête et traduit chaque échec en refus nommé.

    Trois échecs, trois raisons distinctes, parce qu'ils n'appellent pas le
    même geste : le service est éteint (l'allumer), il est trop lent
    (l'attendre ou le régler), ou il répond un refus (regarder ce qui tourne
    vraiment à cette adresse). Le type du corps est rendu avec lui : un service
    qui parle rend de l'audio, pas du JSON, et l'interface a besoin des deux.
    """
    try:
        with urllib.request.urlopen(requete, timeout=delai) as reponse:
            return reponse.read(), reponse.headers.get_content_type() or ""
    except urllib.error.HTTPError as exc:
        # Il a répondu : il est joignable, il refuse. Dire « ne répond pas »
        # enverrait chercher une panne réseau qui n'existe pas.
        raise ReponseInattendue(
            f"Le service de {nom} ({service(adresse)}) a refusé la demande "
            f"({exc.code})."
        ) from exc
    except urllib.error.URLError as exc:
        if isinstance(exc.reason, socket.timeout):
            raise ServiceVocalInjoignable(
                nom, service(adresse), f"pas de réponse en {delai:g} s"
            ) from exc
        raise ServiceVocalInjoignable(
            nom, service(adresse), str(exc.reason) or "injoignable"
        ) from exc
    except (socket.timeout, TimeoutError) as exc:
        raise ServiceVocalInjoignable(
            nom, service(adresse), f"pas de réponse en {delai:g} s"
        ) from exc
    except OSError as exc:
        # Connexion refusée, adresse injoignable, nom qui ne résout pas : le
        # cas le plus courant — le conteneur est arrêté.
        raise ServiceVocalInjoignable(
            nom, service(adresse), str(exc) or "injoignable"
        ) from exc


def transcrire(config, contenu: bytes, nom_fichier: str, type_mime: str) -> str:
    """Envoie l'audio au service de reconnaissance vocale, rend le texte.

    Le corps est écrit à la main (`multipart/form-data`) : c'est la seule forme
    que les serveurs de reconnaissance vocale comprennent, et `requests` la
    donnerait pour une dépendance qu'on refuse. Une quinzaine de lignes valent
    mieux qu'une bibliothèque, ici.

    Le champ `model` suit la convention du fournisseur OpenAI déjà branché
    (`/v1/audio/transcriptions`) : un service local l'ignore volontiers, un
    service distant l'exige — on l'envoie donc toujours.
    """
    if not config.stt_url:
        raise ServiceVocalInjoignable(NOM_DICTEE, "", "aucune adresse configurée")
    if not contenu:
        raise DicteeVide("aucun son à transcrire")

    frontiere = "----obsia-ui-" + uuid.uuid4().hex
    # Le nom **et** le type atterrissent tous deux dans une ligne d'en-tête du
    # multipart : un guillemet ou un retour à la ligne y ouvrirait une autre
    # partie ou un autre en-tête. Le nom est nettoyé, le type est vérifié — et
    # la différence est voulue : `audio/webm\r\nX-Evil: 1` nettoyé donnerait un
    # type absurde mais accepté, alors qu'un type qui n'a pas la forme d'un type
    # MIME n'en est pas un, et on ne devine pas à sa place.
    nom_fichier = (
        (nom_fichier or "dictee.webm").replace('"', "").replace("\r", "").replace("\n", "")
    )
    if not TYPE_MIME.fullmatch(type_mime or ""):
        type_mime = "application/octet-stream"
    corps = b"".join(
        [
            (
                f'--{frontiere}\r\nContent-Disposition: form-data; name="model"'
                f"\r\n\r\n{getattr(config, 'stt_modele', 'whisper-1')}\r\n"
            ).encode("utf-8"),
            (
                f"--{frontiere}\r\n"
                f'Content-Disposition: form-data; name="file"; filename="{nom_fichier}"'
                f"\r\nContent-Type: {type_mime}\r\n\r\n"
            ).encode("utf-8"),
            contenu,
            f"\r\n--{frontiere}--\r\n".encode("utf-8"),
        ]
    )
    requete = urllib.request.Request(
        config.stt_url,
        data=corps,
        method="POST",
        headers={
            "Content-Type": f"multipart/form-data; boundary={frontiere}",
            "Content-Length": str(len(corps)),
        },
    )
    brut, _ = _envoyer(requete, NOM_DICTEE, config.stt_url, _delai(config))
    try:
        donnees = json.loads(brut)
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        raise ReponseInattendue(
            f"Le service de {NOM_DICTEE} ({service(config.stt_url)}) n'a pas rendu "
            "du JSON : ce n'est probablement pas un service de reconnaissance "
            "vocale."
        ) from exc
    texte = donnees.get("text") if isinstance(donnees, dict) else None
    if not isinstance(texte, str) or not texte.strip():
        raise DicteeVide("le service n'a rien entendu")
    return texte.strip()


def synthetiser(config, texte: str) -> tuple[bytes, str]:
    """Envoie le texte au service de synthèse vocale, rend l'audio et son type."""
    if not config.tts_url:
        raise ServiceVocalInjoignable(NOM_ECOUTE, "", "aucune adresse configurée")
    texte = (texte or "").strip()
    if not texte:
        raise ReponseInattendue("rien à lire : le texte est vide")
    # On tronque plutôt que de refuser : la fin d'un tour peut être longue, et
    # « on ne lit que le début » vaut mieux que « on ne lit rien ».
    texte = texte[:TEXTE_MAX]

    demande: dict = {"model": getattr(config, "tts_modele", "tts-1"), "input": texte}
    if getattr(config, "tts_voix", ""):
        demande["voice"] = config.tts_voix
    corps = json.dumps(demande, ensure_ascii=False).encode("utf-8")
    requete = urllib.request.Request(
        config.tts_url,
        data=corps,
        method="POST",
        headers={"Content-Type": "application/json", "Content-Length": str(len(corps))},
    )
    audio, type_audio = _envoyer(requete, NOM_ECOUTE, config.tts_url, _delai(config))
    if not audio:
        raise ReponseInattendue(
            f"Le service de {NOM_ECOUTE} ({service(config.tts_url)}) n'a rendu aucun son."
        )
    return audio, type_audio or "audio/mpeg"
