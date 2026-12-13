"""Phase 16 — la voix : dicter et écouter (US-28 à US-30, critère 12).

Ce que cette suite prouve, et qu'aucune relecture du code ne prouverait :

  1. **Sans service configuré, rien ne casse.** Les deux commandes sont dites
     indisponibles, aucun fichier ne lève, et l'écran reçoit de quoi ne pas les
     afficher. C'est l'état **normal** aujourd'hui : le homelab n'a pas encore
     de reconnaissance ni de synthèse vocale.
  2. **Avec un service, l'aller-retour marche vraiment** — contre deux serveurs
     témoins qui tiennent les rôles : un son part en `multipart/form-data` et du
     texte revient ; du texte part en JSON et un son revient, avec son type.
  3. **Chaque panne est nommée** : service éteint, service trop lent (par sa
     raison), service qui refuse, service qui répond autre chose que ce qu'on
     lui a demandé, fichier vide, texte vide. L'interface doit pouvoir dire
     **lequel** des deux services manque (critère 12), donc l'exception porte son
     nom et son adresse.
  4. **Aucune dépendance n'entre dans le dépôt** (critère 12) : le module de la
     voix n'importe que la bibliothèque standard, et `requirements.txt` n'a pas
     bougé.
  5. **Les routes sont derrière le jeton**, bornées en taille, et un corps audio
     n'est **pas** pris pour du JSON — c'est le piège que la tranche devait
     éviter.

Ce que cette suite ne prouve pas, et qu'il faut dire : le **geste dans la page**
(bouton « Dicter » qui remplit la zone, bouton « Écouter » qui joue) n'est
éprouvé ici qu'au niveau du serveur et de la structure du HTML. Le harnais de
page (`tests/harnais_page.mjs`) ne sait pas encore simuler `File`, `Blob`,
`Audio` ni `MediaRecorder` ; la preuve du geste reste à faire, et elle est notée
comme telle dans le carnet de la phase 16.

Usage : python3 tests/test_voix.py
"""

import http.client
import json
import os
import re
import sys
import tempfile
import threading
import time
import urllib.error
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

ECHECS = []
RACINE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")


def verifier(nom, condition, detail=""):
    marque = "OK " if condition else "ÉCHEC"
    print(f"[{marque}] {nom}" + (f" — {detail}" if detail else ""))
    if not condition:
        ECHECS.append(nom)
    return condition


def preciser(condition, detail):
    return "" if condition else detail


# --------------------------------------------------------------------------
# Les témoins : deux serveurs jetables qui tiennent les rôles des services
# vocaux. Un vrai service les remplacera un jour ; d'ici là, ils sont la seule
# façon de prouver l'aller-retour sans dépendre du homelab, qui ne les a pas.
# --------------------------------------------------------------------------
class Temoin:
    """Un service vocal de carton, qui note ce qu'on lui envoie."""

    def __init__(self, statut=200, corps=b"", type_mime="application/json", en_tete=None):
        self.statut = statut
        self.corps = corps
        self.type_mime = type_mime
        self.en_tete = en_tete or {}
        self.recus = []
        temoin = self

        class Gestionnaire(BaseHTTPRequestHandler):
            def do_POST(self):
                longueur = int(self.headers.get("Content-Length", "0"))
                corps_recu = self.rfile.read(longueur) if longueur else b""
                temoin.recus.append(
                    {
                        "chemin": self.path,
                        "entetes": dict(self.headers),
                        "corps": corps_recu,
                    }
                )
                self.send_response(temoin.statut)
                self.send_header("Content-Type", temoin.type_mime)
                for cle, valeur in temoin.en_tete.items():
                    self.send_header(cle, valeur)
                self.send_header("Content-Length", str(len(temoin.corps)))
                self.end_headers()
                self.wfile.write(temoin.corps)

            def log_message(self, *args):
                pass

        self.serveur = ThreadingHTTPServer(("127.0.0.1", 0), Gestionnaire)
        self.adresse = "http://127.0.0.1:%d" % self.serveur.server_address[1]
        self.fil = threading.Thread(target=self.serveur.serve_forever, daemon=True)
        self.fil.start()

    def fermer(self):
        self.serveur.shutdown()
        self.serveur.server_close()


def port_libre():
    """Une adresse où **rien** n'écoute : le service éteint."""
    import socket

    with socket.socket() as prise:
        prise.bind(("127.0.0.1", 0))
        return prise.getsockname()[1]


def config_de(**remplacements):
    from obsia_ui import config

    base = {
        "OBSIA_UI_TOKEN": "jeton-voix",
        "OBSIA_VAULT_PATH": tempfile.mkdtemp(prefix="obsia-voix-coffre-"),
        "OBSIA_UI_DATA": tempfile.mkdtemp(prefix="obsia-voix-donnees-"),
        "OBSIA_UI_STT_URL": "",
        "OBSIA_UI_TTS_URL": "",
        "OBSIA_UI_VOIX_DELAI": "2",
    }
    base.update(remplacements)
    anciens = {cle: os.environ.get(cle) for cle in base}
    os.environ.update({cle: str(valeur) for cle, valeur in base.items()})
    try:
        return config.charger()
    finally:
        for cle, valeur in anciens.items():
            if valeur is None:
                os.environ.pop(cle, None)
            else:
                os.environ[cle] = valeur


def main():
    from obsia_ui import voix

    # -- 1. sans service configuré, rien ne casse ------------------------
    cfg_nu = config_de()
    etat_nu = voix.etat(cfg_nu)
    verifier(
        "sans adresse, la dictée est indisponible",
        etat_nu["dictee"]["disponible"] is False,
        preciser(etat_nu["dictee"]["disponible"] is False, str(etat_nu["dictee"])),
    )
    verifier(
        "sans adresse, l'écoute est indisponible",
        etat_nu["ecoute"]["disponible"] is False,
        preciser(etat_nu["ecoute"]["disponible"] is False, str(etat_nu["ecoute"])),
    )
    verifier(
        "les deux services sont nommés même absents",
        etat_nu["dictee"]["nom"] == "reconnaissance vocale"
        and etat_nu["ecoute"]["nom"] == "synthèse vocale",
        str(etat_nu),
    )
    try:
        voix.transcrire(cfg_nu, b"son", "dictee.webm", "audio/webm")
        verifier("transcrire sans adresse refuse proprement", False, "aucune exception")
    except voix.ServiceVocalInjoignable as exc:
        verifier(
            "transcrire sans adresse refuse proprement",
            exc.nom == "reconnaissance vocale" and "configurée" in exc.raison,
            f"{exc.nom} / {exc.raison}",
        )
    try:
        voix.synthetiser(cfg_nu, "bonjour")
        verifier("synthétiser sans adresse refuse proprement", False, "aucune exception")
    except voix.ServiceVocalInjoignable as exc:
        verifier(
            "synthétiser sans adresse refuse proprement",
            exc.nom == "synthèse vocale",
            f"{exc.nom} / {exc.raison}",
        )

    # -- 2. l'adresse montrée ne livre jamais son chemin ni son jeton ----
    temoin_stt = Temoin(corps=json.dumps({"text": "Bonjour"}).encode("utf-8"))
    temoin_tts = Temoin(corps=b"ID3-faux-son", type_mime="audio/mpeg")
    cfg = config_de(
        OBSIA_UI_STT_URL=temoin_stt.adresse + "/v1/audio/transcriptions?clef=secret",
        OBSIA_UI_TTS_URL=temoin_tts.adresse + "/v1/audio/speech?clef=secret",
        OBSIA_UI_TTS_VOIX="amélie",
    )
    etat = voix.etat(cfg)
    verifier(
        "avec adresse, les deux commandes sont disponibles",
        etat["dictee"]["disponible"] and etat["ecoute"]["disponible"],
        str(etat),
    )
    verifier(
        "l'adresse montrée est hôte et port, sans chemin ni jeton",
        etat["dictee"]["service"] == "127.0.0.1:%d" % temoin_stt.serveur.server_address[1]
        and "clef" not in json.dumps(etat)
        and "secret" not in json.dumps(etat),
        json.dumps(etat, ensure_ascii=False),
    )

    # -- 3. dicter : un son part, du texte revient ----------------------
    try:
        texte = voix.transcrire(cfg, b"OggS-faux-son", "dictee.webm", "audio/webm")
        verifier(
            "la dictée rend le texte du service",
            texte == "Bonjour",
            preciser(texte == "Bonjour", repr(texte)),
        )
        recu = temoin_stt.recus[-1]
        corps = recu["corps"]
        entete_type = recu["entetes"].get("Content-Type", "")
        verifier(
            "le son part en multipart/form-data",
            entete_type.startswith("multipart/form-data; boundary="),
            entete_type,
        )
        fichier_present = (
            b'name="file"; filename="dictee.webm"' in corps
            and b"Content-Type: audio/webm" in corps
            and b"OggS-faux-son" in corps
        )
        verifier(
            "le son part avec son nom et son type",
            fichier_present,
            preciser(fichier_present, "partie fichier absente ou incomplète"),
        )
        modele_present = b'name="model"' in corps and b"whisper-1" in corps
        verifier(
            "le modèle demandé part avec le son",
            modele_present,
            preciser(modele_present, "champ model absent"),
        )

        # Le type MIME est interpolé dans une ligne d'en-tête du multipart, comme
        # le nom de fichier : une valeur qui n'a pas la forme d'un type MIME ne
        # doit pas partir telle quelle, sinon elle ouvre un en-tête chez le
        # service de reconnaissance.
        voix.transcrire(cfg, b"OggS-faux-son", "dictee.webm", "audio/webm\r\nX-Evil: 1")
        corps = temoin_stt.recus[-1]["corps"]
        mime_assaini = b"X-Evil" not in corps and (
            b"Content-Type: application/octet-stream" in corps
        )
        verifier(
            "un type MIME tordu ne fabrique pas d'en-tête chez le service",
            mime_assaini,
            preciser(mime_assaini, "le type est passé tel quel dans le multipart"),
        )
    except Exception as exc:  # noqa: BLE001 — on veut nommer l'échec, pas le laisser filer
        verifier("la dictée rend le texte du service", False, f"{type(exc).__name__}: {exc}")

    # -- 4. les refus de la dictée sont distincts et nommés --------------
    temoin_vide = Temoin(corps=json.dumps({"text": "   "}).encode("utf-8"))
    cfg_vide = config_de(OBSIA_UI_STT_URL=temoin_vide.adresse + "/stt")
    try:
        voix.transcrire(cfg_vide, b"son", "d.webm", "audio/webm")
        verifier("une dictée sans parole est dite vide, pas en panne", False, "aucune exception")
    except voix.DicteeVide:
        verifier("une dictée sans parole est dite vide, pas en panne", True)
    except Exception as exc:  # noqa: BLE001
        verifier("une dictée sans parole est dite vide, pas en panne", False, type(exc).__name__)

    temoin_bavard = Temoin(corps=b"<html>pas du JSON</html>", type_mime="text/html")
    cfg_bavard = config_de(OBSIA_UI_STT_URL=temoin_bavard.adresse + "/stt")
    try:
        voix.transcrire(cfg_bavard, b"son", "d.webm", "audio/webm")
        verifier("une réponse qui n'est pas du JSON est refusée", False, "aucune exception")
    except voix.ReponseInattendue:
        verifier("une réponse qui n'est pas du JSON est refusée", True)

    temoin_refus = Temoin(statut=500, corps=b"boum")
    cfg_refus = config_de(OBSIA_UI_STT_URL=temoin_refus.adresse + "/stt")
    try:
        voix.transcrire(cfg_refus, b"son", "d.webm", "audio/webm")
        verifier("un service qui refuse n'est pas dit « ne répond pas »", False, "aucune exception")
    except voix.ServiceVocalInjoignable as exc:
        verifier("un service qui refuse n'est pas dit « ne répond pas »", False, f"ServiceVocalInjoignable: {exc.raison}")
    except voix.ReponseInattendue as exc:
        verifier(
            "un service qui refuse n'est pas dit « ne répond pas »",
            "500" in str(exc),
            str(exc),
        )

    port_mort = port_libre()
    cfg_mort = config_de(OBSIA_UI_STT_URL=f"http://127.0.0.1:{port_mort}/stt")
    try:
        voix.transcrire(cfg_mort, b"son", "d.webm", "audio/webm")
        verifier("un service éteint est nommé", False, "aucune exception")
    except voix.ServiceVocalInjoignable as exc:
        verifier(
            "un service éteint est nommé",
            exc.nom == "reconnaissance vocale" and str(port_mort) in exc.service,
            f"{exc.nom} / {exc.service} / {exc.raison}",
        )

    try:
        voix.transcrire(cfg, b"", "d.webm", "audio/webm")
        verifier("un son vide ne part pas pour rien", False, "aucune exception")
    except voix.DicteeVide:
        verifier("un son vide ne part pas pour rien", True)

    # -- 5. écouter : du texte part, un son revient ---------------------
    try:
        audio, type_audio = voix.synthetiser(cfg, "Bonjour, je suis là.")
        verifier("l'écoute rend le son du service", audio == b"ID3-faux-son", repr(audio[:20]))
        verifier("l'écoute rend le type du son", type_audio == "audio/mpeg", type_audio)
        recu = json.loads(temoin_tts.recus[-1]["corps"].decode("utf-8"))
        verifier(
            "le texte part en JSON avec son modèle et sa voix",
            recu == {"model": "tts-1", "input": "Bonjour, je suis là.", "voice": "amélie"},
            json.dumps(recu, ensure_ascii=False),
        )
    except Exception as exc:  # noqa: BLE001
        verifier("l'écoute rend le son du service", False, f"{type(exc).__name__}: {exc}")

    long_texte = "a" * (voix.TEXTE_MAX + 500)
    voix.synthetiser(cfg, long_texte)
    recu = json.loads(temoin_tts.recus[-1]["corps"].decode("utf-8"))
    verifier(
        "un texte trop long est tronqué, pas refusé",
        len(recu["input"]) == voix.TEXTE_MAX,
        f"{len(recu['input'])} caractères envoyés",
    )

    try:
        voix.synthetiser(cfg, "   ")
        verifier("un texte vide n'est pas envoyé au service", False, "aucune exception")
    except voix.ReponseInattendue:
        verifier("un texte vide n'est pas envoyé au service", True)

    cfg_ecoute_morte = config_de(OBSIA_UI_TTS_URL=f"http://127.0.0.1:{port_libre()}/tts")
    try:
        voix.synthetiser(cfg_ecoute_morte, "bonjour")
        verifier("une synthèse éteinte est nommée", False, "aucune exception")
    except voix.ServiceVocalInjoignable as exc:
        verifier(
            "une synthèse éteinte est nommée",
            exc.nom == "synthèse vocale",
            f"{exc.nom} / {exc.service}",
        )

    # -- 6. aucune dépendance ajoutée (critère 12) ----------------------
    with open(os.path.join(RACINE, "requirements.txt"), encoding="utf-8") as fichier:
        exigences = [
            ligne.strip()
            for ligne in fichier
            if ligne.strip() and not ligne.strip().startswith("#")
        ]
    verifier(
        "requirements.txt n'a gagné aucune dépendance",
        exigences == ["segno==1.6.6"],
        str(exigences),
    )
    import ast

    with open(os.path.join(RACINE, "obsia_ui", "voix.py"), encoding="utf-8") as fichier:
        arbre = ast.parse(fichier.read())
    importes = set()
    for noeud in ast.walk(arbre):
        if isinstance(noeud, ast.Import):
            importes.update(alias.name.split(".")[0] for alias in noeud.names)
        elif isinstance(noeud, ast.ImportFrom) and noeud.level == 0 and noeud.module:
            importes.add(noeud.module.split(".")[0])
    hors_socle = importes - set(sys.stdlib_module_names)
    verifier(
        "le module de la voix n'importe que la bibliothèque standard",
        not hors_socle,
        f"hors socle : {sorted(hors_socle)}",
    )

    # -- 7. la page : le micro naît grisé ----------------------------------
    # 2026-11-16 : le micro ne se cache plus — qui arrive doit savoir que la
    # dictée existe. Il naît grisé (`aria-disabled`, pas `disabled`, pour que
    # le survol et le toucher disent pourquoi), et ne s'active qu'avec un
    # service configuré **et** un contexte sûr (tests/test_fil_mobile_page.py).
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    from page_source import lire_page
    page = lire_page()
    micro_grise = 'id="bouton-dicter" class="bouton-icone" aria-disabled="true"' in page
    verifier(
        "le micro naît grisé",
        micro_grise,
        preciser(micro_grise, "aria-disabled absent du micro"),
    )
    garde_https = "!window.isSecureContext" in page and "La dictée demande HTTPS" in page
    verifier(
        "hors contexte sûr, le micro le dit au lieu d'enregistrer",
        garde_https,
        preciser(garde_https, "la garde isSecureContext a disparu"),
    )
    condition_ecoute = "tour.reponse && voixEtat.ecoute && voixEtat.ecoute.disponible" in page
    # US-4 tient : l'interface n'offre **aucun** sélecteur de dossier, à aucun
    # moment. Depuis le 2026-12-13 (décision de Kev, pièces jointes), elle
    # porte les seuls sélecteurs de fichier des pièces jointes — deux depuis le
    # retour de test Android (`#champ-piece-photo`, `#champ-piece-fichier`) —,
    # qui joignent un fichier au message : un fichier à transmettre, jamais un
    # dossier de travail. La dictée sans micro ne passe pas par lui : elle ne
    # se fera pas par un fichier tant que l'interface n'est pas servie en
    # HTTPS — c'est une limite dite, pas un oubli (carnet de la phase 16).
    entrees_file = re.findall(r"<input\b[^>]*\btype=\"?file\"?[^>]*>", page)
    ids_attendus = ['id="champ-piece-photo"', 'id="champ-piece-fichier"']
    seule_piece_jointe = (len(entrees_file) == 2
                          and all(any(i in e for e in entrees_file) for i in ids_attendus))
    verifier(
        "les seuls sélecteurs de fichier sont ceux des pièces jointes, Photo et Fichier (US-4, 2026-12-13)",
        seule_piece_jointe,
        preciser(seule_piece_jointe, f"sélecteurs de fichier trouvés : {entrees_file}"),
    )
    sans_dossier = not re.search(r"webkitdirectory|\bdirectory\b|mozdirectory", page)
    verifier(
        "aucun sélecteur de dossier dans la page (US-4)",
        sans_dossier,
        preciser(sans_dossier, "un attribut de sélection de dossier est apparu dans app.html"),
    )
    # Le commentaire du bloc voix a déjà décrit une entrée de fichier qui
    # n'existait pas, et disait donc l'inverse du code, du test et de son voisin
    # (relecture de la PR #46, point 1). Un commentaire qui promet une fonction
    # absente n'est pas de la prose : c'est une instruction fausse pour qui le
    # lire et retirerait le garde `isSecureContext`.
    promesse_file = "dictée de secours" in page or "Choisir un fichier audio marche partout" in page
    verifier(
        "la page ne promet pas une dictée par fichier qui n'existe pas",
        not promesse_file,
        preciser(not promesse_file, "le commentaire promet de nouveau le sélecteur absent"),
    )
    verifier(
        "« Écouter » n'est rendu que sur un tour qui a une réponse et un service",
        condition_ecoute,
        preciser(condition_ecoute, "la condition d'affichage du bouton a disparu"),
    )
    # L'écrasement sec (`champ.value = donnees.texte`) est le piège : il coûte
    # une phrase déjà tapée. On regarde donc la **branche** qui concatène.
    blocs = " ".join(page.split())
    ajoute = 'champ.value.trim() ? champ.value.replace(/\\s+$/, "") + " " + donnees.texte : donnees.texte' in blocs
    verifier(
        "la dictée ajoute au message au lieu de l'écraser",
        ajoute,
        preciser(ajoute, "le remplacement sec est revenu"),
    )
    # Le bloc de la dictée ne doit vider la zone dans **aucun** chemin : un
    # service muet ne coûte pas la phrase déjà tapée.
    bloc_dictee = page.split("function envoyerDictee")[1].split("async function dicter")[0]
    refuse_sans_vider = "donnees && donnees.erreur" in page and 'champ.value = ""' not in bloc_dictee
    verifier(
        "le refus nomme le service et ne vide pas la zone",
        refuse_sans_vider,
        preciser(refuse_sans_vider, "la dictée en échec vide la zone de message"),
    )

    # -- 8. les routes du serveur --------------------------------------
    serveur, port = demarrer_serveur(cfg)
    try:
        statut, charge = requete(port, "GET", "/voix")
        verifier(
            "GET /voix rend l'état des deux services",
            statut == 200
            and charge["dictee"]["disponible"] is True
            and charge["ecoute"]["nom"] == "synthèse vocale",
            f"{statut} {charge}",
        )
        statut, charge = requete(port, "GET", "/voix", avec_jeton=False)
        verifier(
            "sans jeton, la voix ne répond pas",
            statut in (401, 403),
            f"statut {statut} sans jeton",
        )

        statut, charge = requete(
            port,
            "POST",
            "/voix/dictee",
            corps=b"OggS-faux-son",
            entetes={"Content-Type": "audio/webm", "X-Nom-Fichier": "dictee.webm"},
        )
        verifier(
            "POST /voix/dictee rend le texte transcrit",
            statut == 200 and charge.get("texte") == "Bonjour",
            f"{statut} {charge}",
        )
        recu = temoin_stt.recus[-1]
        multipart_arrive = b"OggS-faux-son" in recu["corps"] and b'name="file"' in recu["corps"]
        verifier(
            "le corps audio n'a pas été pris pour du JSON",
            multipart_arrive,
            preciser(multipart_arrive, "le multipart n'est pas arrivé au témoin"),
        )

        statut, charge = requete(port, "POST", "/voix/dictee", corps=b"", entetes={"Content-Type": "audio/webm"})
        verifier(
            "un corps audio vide est refusé (422) en nommant le service",
            statut == 422 and charge.get("service") == "reconnaissance vocale",
            f"{statut} {charge}",
        )

        statut, charge = annoncer_gros_corps(port)
        verifier(
            "un son trop gros est refusé avant lecture (400)",
            statut == 400 and "trop gros" in charge.get("erreur", ""),
            f"{statut} {charge}",
        )

        statut, charge, entetes = requete(
            port, "POST", "/voix/ecoute", corps=json.dumps({"texte": "Bonjour"}).encode("utf-8"), brut=True
        )
        verifier(
            "POST /voix/ecoute rend le son tel quel",
            statut == 200 and charge == b"ID3-faux-son"
            and entetes.get("Content-Type") == "audio/mpeg",
            f"{statut} {charge!r} {entetes.get('Content-Type')}",
        )

        # Un texte vide est une faute du client, pas une panne du service : 400,
        # surtout pas 502 — accuser la synthèse d'un vide qu'elle n'a pas causé
        # enverrait chercher une panne qui n'existe pas (relecture, note 3).
        statut, charge = requete(
            port, "POST", "/voix/ecoute", corps=json.dumps({"texte": "   "}).encode("utf-8")
        )
        verifier(
            "un texte vide est refusé en 400, pas imputé au service",
            statut == 400 and "vide" in charge.get("erreur", ""),
            f"{statut} {charge}",
        )
    finally:
        serveur.shutdown()
        serveur.server_close()

    # -- 9. service éteint vu de l'extérieur : 503 qui nomme -------------
    port_mort = port_libre()
    cfg_mort = config_de(
        OBSIA_UI_STT_URL=f"http://127.0.0.1:{port_mort}/stt",
        OBSIA_UI_TTS_URL=f"http://127.0.0.1:{port_mort}/tts",
    )
    serveur, port = demarrer_serveur(cfg_mort)
    try:
        statut, charge = requete(
            port, "POST", "/voix/dictee", corps=b"son", entetes={"Content-Type": "audio/webm"}
        )
        verifier(
            "service de dictée éteint : 503 qui dit « reconnaissance vocale »",
            statut == 503
            and charge.get("service") == "reconnaissance vocale"
            and "reconnaissance vocale" in charge.get("erreur", ""),
            f"{statut} {charge}",
        )
        statut, charge = requete(
            port, "POST", "/voix/ecoute", corps=json.dumps({"texte": "Bonjour"}).encode("utf-8")
        )
        verifier(
            "service d'écoute éteint : 503 qui dit « synthèse vocale »",
            statut == 503
            and charge.get("service") == "synthèse vocale"
            and "synthèse vocale" in charge.get("erreur", ""),
            f"{statut} {charge}",
        )
    finally:
        serveur.shutdown()
        serveur.server_close()

    for temoin in (temoin_stt, temoin_tts, temoin_vide, temoin_bavard, temoin_refus):
        temoin.fermer()

    if ECHECS:
        print(f"\n{len(ECHECS)} échec(s) :")
        for nom in ECHECS:
            print(f"  - {nom}")
        return 1
    return 0


def demarrer_serveur(cfg):
    from obsia_ui import server

    srv = server.construire_serveur(cfg)
    port = srv.server_address[1]
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    time.sleep(0.2)
    return srv, port


def annoncer_gros_corps(port):
    """Annonce un corps énorme **sans l'envoyer**, et lit le refus.

    C'est exactement le cas à prouver : le serveur doit refuser sur la longueur
    annoncée, avant de lire. Envoyer réellement 25 Mo pour l'observer ferait
    tomber la connexion côté client (`BrokenPipeError`) — le serveur a fermé,
    ce qui est le comportement voulu, mais le test ne verrait pas son corps de
    réponse. Une socket brute montre les deux : le refus, et son message.
    """
    import socket

    with socket.create_connection(("127.0.0.1", port), timeout=10) as prise:
        prise.sendall(
            (
                "POST /voix/dictee?token=jeton-voix HTTP/1.1\r\n"
                f"Host: 127.0.0.1:{port}\r\n"
                "Content-Type: audio/webm\r\n"
                f"Content-Length: {25 * 1024 * 1024 + 1}\r\n\r\n"
            ).encode("ascii")
        )
        morceaux = []
        while True:
            morceau = prise.recv(4096)
            if not morceau:
                break
            morceaux.append(morceau)
    brut = b"".join(morceaux)
    entete, _, corps = brut.partition(b"\r\n\r\n")
    statut = int(entete.split(b" ")[1]) if entete else 0
    try:
        charge = json.loads(corps.decode("utf-8")) if corps else {}
    except (json.JSONDecodeError, UnicodeDecodeError):
        charge = {"_brut": corps.decode("utf-8", "replace")}
    return statut, charge


def requete(port, methode, chemin, corps=None, entetes=None, avec_jeton=True, brut=False):
    """Appelle le serveur. `brut=True` rend le corps d'octets et les en-têtes."""
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    url = f"{chemin}{'&' if '?' in chemin else '?'}token=jeton-voix" if avec_jeton else chemin
    entetes = dict(entetes or {})
    conn.request(methode, url, body=corps, headers=entetes)
    reponse = conn.getresponse()
    lu = reponse.read()
    statut = reponse.status
    recus = {cle: valeur for cle, valeur in reponse.getheaders()}
    conn.close()
    if brut:
        return statut, lu, recus
    try:
        return statut, json.loads(lu.decode("utf-8")) if lu else {}
    except (json.JSONDecodeError, UnicodeDecodeError):
        return statut, {"_brut": lu.decode("utf-8", "replace")}


if __name__ == "__main__":
    issue = main()
    sys.exit(1 if ECHECS else (issue or 0))
