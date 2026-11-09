"""Prévenir le téléphone par ntfy (T4-3).

Déclencheurs décidés au carnet T4 : une demande qui **attend un accord**, un
tour **venu de la personne** qui se termine (« tour terminé », ou « tour en
échec »), et la **fin d'une suite de réveils** — le dernier compte rendu d'une
conversation (« suite terminée » / « suite en échec »), jamais ceux du milieu.
Un tour délégué, lui, reste muet : la boucle d'équipe en enchaîne jusqu'à vingt
et M1b aura sa propre annonce de fin. Le transport est celui du reste du
projet — un `POST` JSON par `urllib` du socle standard, **aucune dépendance**.

Trois choses ne sortent pas d'ici :

- le **jeton d'écriture**, reçu par l'environnement dans
  `OBSIA_UI_NTFY_JETON` — la valeur, injectée par `sops exec-env` depuis le
  fichier chiffré (`secret/messagerie/ntfy/token`). Aucun fichier de secret
  n'est lu en clair, donc il n'y a plus de droits à contrôler : le contrat §4
  s'en charge. Il part dans un en-tête `Authorization`, jamais dans l'adresse,
  jamais dans une ligne de journal, jamais dans une réponse, jamais dans le
  `repr` d'une configuration. Un jeton hors ASCII imprimable est refusé avant
  de bâtir la requête : c'est ce qui empêche `http.client` de lever une
  `ValueError` qui le recopierait.
- l'**adresse du serveur** : `etat()` n'en montre que l'hôte et le port, un
  échec se consigne par sa raison (`injoignable`, `HTTP 503`), jamais par son
  adresse.
- la **consigne** hors du message : on n'écrit rien d'autre que ce qui part au
  téléphone.

Et rien ne bloque : adresse absente, jeton absent ou mal formé, serveur
éteint ou qui refuse — `notifier` rend `False`, le dit **une fois** sur stderr,
et la demande continue sa route. L'échec se consigne au journal (T4-5) quand on
lui en donne un, et une panne du journal ne fait pas lever non plus.

Les témoins sont dans `tests/test_ntfy.py` : un faux serveur sur 127.0.0.1 et un
port fermé, aucun accès réseau réel.
"""

from __future__ import annotations

import json
import re
import sys
import threading
import urllib.error
import urllib.parse
import urllib.request

#: Le sujet de la spec T4, et celui qu'on prend si la configuration est muette.
SUJET_PAR_DEFAUT = "obsia-accords"

#: Ce que le téléphone montre d'un message sans qu'on ait à le déplier. La
#: consigne entière est sur l'écran ; l'alerte n'a besoin que du début.
MESSAGE_MAX = 900

#: Le délai par défaut, en secondes, quand la configuration n'en donne pas.
DELAI_PAR_DEFAUT = 5.0

#: Une raison déjà dite ne se répète pas à chaque dictée : une interface qui
#: braille à chaque demande fait couper le service, pas régler le jeton.
_DEJA_DIT: set[str] = set()

#: Le dernier échec d'envoi déjà dit. Une panne qui dure ne se répète pas à
#: chaque dictée ; le premier échec qui suit un succès se dit de nouveau.
_DERNIER_ECHEC: dict[str, str | None] = {"detail": None}

#: L'alphabet d'un en-tête HTTP : ASCII imprimable, sans espace. Un jeton qui en
#: sort ferait lever à `http.client` un `ValueError` **qui recopie le jeton** ;
#: un jeton se refuse donc avant de bâtir la requête.
_JETON_VALIDE = re.compile(r"[!-~]+")


def _service(adresse: str) -> str:
    """« hôte:port » — jamais le chemin, jamais le userinfo.

    Une adresse peut porter `utilisateur:motdepasse@` ; `netloc` le recopie,
    et ce mot de passe finirait dans l'état montré à l'écran.
    """
    if not adresse:
        return ""
    morceaux = urllib.parse.urlsplit(adresse)
    hote = morceaux.hostname or ""
    if not hote:
        return ""
    if ":" in hote:  # IPv6 : des crochets, comme dans une URL
        hote = f"[{hote}]"
    try:
        port = morceaux.port
    except ValueError:  # port illisible : l'hôte seul vaut mieux que rien
        port = None
    return f"{hote}:{port}" if port else hote


def _motif(config) -> str:
    """Pourquoi la notification est éteinte — la chaîne vide si elle vit."""
    if not getattr(config, "ntfy_url", ""):
        return "aucune adresse de serveur (OBSIA_UI_NTFY_URL)"
    if not getattr(config, "ntfy_jeton", ""):
        return "aucun jeton (OBSIA_UI_NTFY_JETON)"
    return ""


def _dire(motif: str) -> None:
    if motif in _DEJA_DIT:
        return
    _DEJA_DIT.add(motif)
    print(f"ntfy : {motif} — le téléphone ne sera pas prévenu.", file=sys.stderr)


def _echec(journal, detail: str) -> None:
    """Consigne l'échec sans lever, sans jeton et sans adresse."""
    if _DERNIER_ECHEC["detail"] != detail:
        _DERNIER_ECHEC["detail"] = detail
        print(f"ntfy : {detail} — le téléphone n'a pas été prévenu.", file=sys.stderr)
    if journal is None:
        return
    try:
        journal.noter_alerte("ntfy", detail)
    except Exception:  # noqa: BLE001 — une trace perdue ne défait rien
        print("ntfy : le journal n'a pas pu consigner l'échec.", file=sys.stderr)


def etat(config) -> dict:
    """Ce que l'interface peut dire du téléphone : disponible, sujet, hôte.

    Aucun jeton, aucun chemin d'adresse : un état se lit à l'écran.
    """
    motif = _motif(config)
    return {
        "disponible": not motif,
        "raison": motif or "prêt",
        "sujet": getattr(config, "ntfy_sujet", "") or SUJET_PAR_DEFAUT,
        "service": _service(getattr(config, "ntfy_url", "")),
    }


def _message(consigne: str, agent: str, niveau: str) -> str:
    """La consigne, son rôle et son niveau — la même phrase que l'écran."""
    texte = " ".join((consigne or "").split())
    if len(texte) > MESSAGE_MAX:
        texte = texte[:MESSAGE_MAX].rstrip() + "…"
    return f"{texte}\n— {agent or 'agent inconnu'} · {niveau or 'niveau inconnu'}"


def lien(config) -> str:
    """L'adresse de l'écran, **sans** le jeton d'appairage.

    Une notification est enregistrée sur un serveur : le jeton qui ouvre
    l'interface n'a rien à y faire. Le téléphone le garde de son côté, comme le
    navigateur.
    """
    base = getattr(config, "adresse_publique", "") or (
        f"http://{getattr(config, 'hote_public', '') or '127.0.0.1'}"
        f":{getattr(config, 'port', 8081)}")
    return base.rstrip("/") + "/"


def prevenir(config, consigne: str, agent: str, niveau: str, *, titre: str,
             journal=None) -> None:
    """Prévient le téléphone **hors du chemin du tour** : un fil à part, que
    rien n'attend, qui ne lève pas et dont l'échec ne remonte pas."""
    def envoyer():
        try:
            notifier(config, consigne, agent, niveau, titre=titre,
                     lien=lien(config), journal=journal)
        except Exception:  # noqa: BLE001 — un fil ne doit pas mourir en silence
            # Jamais l'exception : son texte peut recopier l'en-tête, donc le
            # jeton. On dit ce qui compte, et rien qu'on puisse relire.
            print("ntfy : notification abandonnée — le téléphone n'a pas été "
                  "prévenu.", file=sys.stderr)

    try:
        threading.Thread(target=envoyer, name="ntfy", daemon=True).start()
    except Exception:  # noqa: BLE001 — pas de fil : pas de notification, pas d'échec
        print("ntfy : aucun fil pour prévenir le téléphone.", file=sys.stderr)


class _SansRedirection(urllib.request.HTTPRedirectHandler):
    """Refuse toute redirection : `redirect_request` rend None, et l'ouvreur
    ne fabrique pas la requête suivante."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _ouvreur():
    """Un ouvreur qui **ne suit pas** les redirections.

    `urllib` recopie les en-têtes sur la requête redirigée, `Authorization`
    compris : un 30x suffirait à envoyer le jeton à un hôte qu'on n'a pas
    nommé. Refuser la redirection fait lever l'`HTTPError` du code reçu.
    """
    return urllib.request.build_opener(_SansRedirection)


def notifier(config, consigne: str, agent: str, niveau: str, *,
             titre: str = "demande", lien: str = "", journal=None) -> bool:
    """Prévient le téléphone. Rend True si le serveur a pris le message.

    Ne lève jamais : une notification n'est pas un travail, et un téléphone
    muet ne défait pas une demande déjà déposée. `titre` dit le moment (« accord
    attendu », « tour terminé ») ; le message porte la consigne, le rôle et le
    niveau. `lien` est le clic qui rouvre la session sur l'écran — jamais un
    jeton dedans. `journal` reçoit l'alerte d'un échec (T4-5).
    """
    motif = _motif(config)
    if motif:
        _dire(motif)
        return False
    # Le jeton vient de l'environnement, injecté par `sops exec-env` : on ne
    # lit aucun fichier, donc il n'y a plus de droits à contrôler ni de lecture
    # à rater. Il ne quitte pas cette fonction.
    jeton = config.ntfy_jeton
    if not _JETON_VALIDE.fullmatch(jeton):
        _echec(journal, "jeton mal formé")
        return False

    sujet = getattr(config, "ntfy_sujet", "") or SUJET_PAR_DEFAUT
    try:
        corps = {
            # Un accord qui attend est plus pressant qu'une fin de tour : le
            # téléphone n'a pas de machine à états, il a une priorité.
            "priority": 4 if "accord" in titre else 3,
            "title": f"OBSIA · {titre}",
            "message": _message(consigne, agent, niveau),
            "tags": ["bell"],
        }
        if lien:
            corps["click"] = lien
        requete = urllib.request.Request(
            config.ntfy_url.rstrip("/") + "/" + urllib.parse.quote(sujet, safe=""),
            data=json.dumps(corps, ensure_ascii=False).encode("utf-8"),
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {jeton}",
            },
            method="POST",
        )
        with _ouvreur().open(
                requete, timeout=float(getattr(config, "ntfy_delai", DELAI_PAR_DEFAUT))) as reponse:
            reponse.read()
    # `http.client` refuse un en-tête en levant un `ValueError` qui recopie sa
    # valeur : le message d'erreur ne sort jamais d'ici, on garde le genre.
    except (ValueError, UnicodeError):
        _echec(journal, "requête refusée")
        return False
    except urllib.error.HTTPError as exc:
        _echec(journal, f"HTTP {exc.code}")
        return False
    except urllib.error.URLError as exc:
        if isinstance(exc.reason, TimeoutError):
            _echec(journal, "délai dépassé")
        else:
            _echec(journal, "injoignable")
        return False
    except (TimeoutError, OSError) as exc:
        _echec(journal, "délai dépassé" if isinstance(exc, TimeoutError) else "injoignable")
        return False
    # Un envoi qui passe referme la panne : l'échec suivant se dira.
    _DERNIER_ECHEC["detail"] = None
    return True
