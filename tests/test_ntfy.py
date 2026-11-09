"""T4-3 — prévenir le téléphone par ntfy.

Un `POST` JSON par `urllib` (aucune dépendance), un jeton d'écriture lu dans un
fichier **0600 hors du coffre et hors du dépôt** — jamais recopié, jamais
journalisé, jamais dans une réponse — et rien qui bloque : adresse absente,
jeton absent, droits trop larges, serveur éteint, l'interface continue.

Les témoins : un **faux serveur local** (`http.server` sur 127.0.0.1) qui
enregistre ce qu'il reçoit — aucun accès réseau réel — et un port fermé pour la
panne.
"""

import contextlib
import http.server
import io
import json
import os
import shutil
import socket
import stat
import sys
import tempfile
import threading
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from obsia_ui import config as module_config  # noqa: E402
from obsia_ui import demandes, ntfy  # noqa: E402

ECHECS = []

JETON = "jeton-d-ecriture-de-test"


def verifier(message, condition, detail=None):
    if condition:
        print(f"[OK] {message}")
    else:
        ECHECS.append(message)
        print(f"ÉCHEC {message}" + (f" — {detail}" if detail is not None else ""))


class Poignee(http.server.BaseHTTPRequestHandler):
    """Enregistre ce que le serveur reçoit, et répond le code demandé."""

    def do_POST(self):  # noqa: N802
        self._enregistrer("POST")

    def do_GET(self):  # noqa: N802 — une redirection transforme le POST en GET
        self._enregistrer("GET")

    def _enregistrer(self, methode):
        taille = int(self.headers.get("Content-Length") or 0)
        corps = self.rfile.read(taille)
        self.server.recues.append({
            "methode": methode,
            "chemin": self.path,
            "entetes": dict(self.headers),
            "corps": json.loads(corps or b"{}"),
        })
        code = self.server.code
        self.send_response(code)
        if self.server.vers:
            self.send_header("Location", self.server.vers)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(b'{"id":"test"}')

    def log_message(self, *args):
        pass


class FauxNtfy:
    """Un serveur ntfy jetable, sur 127.0.0.1 — rien ne sort de la machine."""

    def __init__(self, code=200, vers=""):
        self.recues = []
        self.serveur = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Poignee)
        self.serveur.recues = self.recues
        self.serveur.code = code
        #: Une redirection à annoncer — le témoin du point 1 de la relecture.
        self.serveur.vers = vers
        self.thread = threading.Thread(target=self.serveur.serve_forever, daemon=True)
        self.thread.start()
        self.url = f"http://127.0.0.1:{self.serveur.server_address[1]}"

    def arreter(self):
        self.serveur.shutdown()
        self.serveur.server_close()


def dossier_avec_jeton(mode=0o600, contenu=JETON):
    dossier = tempfile.mkdtemp(prefix="obsia-ntfy-")
    chemin = os.path.join(dossier, "identifiants.txt")
    with open(chemin, "w", encoding="utf-8") as f:
        f.write(contenu + "\n")
    os.chmod(chemin, mode)
    return dossier, chemin


def configuration(**remplacements):
    champs = dict(
        jeton="jeton-d-interface", hote="127.0.0.1", port=8081,
        chemin_coffre="/tmp/coffre", dossier_donnees="/tmp/donnees",
        hote_public="127.0.0.1", openai_base_url="http://127.0.0.1:1/v1",
        openai_cle_api="",
    )
    champs.update(remplacements)
    return module_config.Config(**champs)


def tester_l_etat():
    dossier, chemin = dossier_avec_jeton()
    try:
        etat = ntfy.etat(configuration())
        verifier("sans adresse, la notification est indisponible",
                 etat["disponible"] is False, etat)
        verifier("sans adresse, l'état dit pourquoi",
                 "adresse" in etat["raison"], etat["raison"])

        etat = ntfy.etat(configuration(ntfy_url="http://127.0.0.1:2586/",
                                       ntfy_jeton=chemin))
        verifier("adresse et jeton : disponible", etat["disponible"] is True, etat)
        verifier("l'état ne montre que l'hôte et le port, jamais le chemin",
                 etat["service"] == "127.0.0.1:2586", etat["service"])
        verifier("l'état dit le sujet", etat["sujet"] == "obsia-accords", etat["sujet"])

        etat = ntfy.etat(configuration(ntfy_url="http://127.0.0.1:2586",
                                       ntfy_jeton=os.path.join(dossier, "absent")))
        verifier("jeton absent : indisponible", etat["disponible"] is False, etat)

        ouvert, _ = dossier_avec_jeton(mode=0o644)
        try:
            etat = ntfy.etat(configuration(
                ntfy_url="http://127.0.0.1:2586",
                ntfy_jeton=os.path.join(ouvert, "identifiants.txt")))
            verifier("jeton lisible par tous : refusé", etat["disponible"] is False, etat)
            verifier("jeton trop ouvert : l'état dit les droits",
                     "0600" in etat["raison"], etat["raison"])
            verifier("l'état ne recopie jamais le jeton",
                     JETON not in json.dumps(etat), etat)
        finally:
            shutil.rmtree(ouvert, ignore_errors=True)
    finally:
        shutil.rmtree(dossier, ignore_errors=True)


def tester_notifier():
    faux = FauxNtfy()
    dossier, chemin = dossier_avec_jeton()
    try:
        cfg = configuration(ntfy_url=faux.url, ntfy_jeton=chemin)
        lien = "http://127.0.0.1:8081/?session=abc"
        parti = ntfy.notifier(cfg, "clone le dépôt sur la VM", "administrateur",
                              "autonome", lien=lien)
        verifier("la notification part", parti is True)
        verifier("un seul envoi", len(faux.recues) == 1, faux.recues)
        if not faux.recues:
            return
        recue = faux.recues[0]
        verifier("le sujet est celui de la configuration", recue["chemin"] == "/obsia-accords",
                 recue["chemin"])
        verifier("le jeton part en en-tête, jamais dans l'adresse",
                 recue["entetes"].get("Authorization") == f"Bearer {JETON}"
                 and JETON not in recue["chemin"], recue["entetes"].get("Authorization"))
        verifier("le corps est du JSON", recue["entetes"].get("Content-Type") == "application/json",
                 recue["entetes"].get("Content-Type"))
        corps = recue["corps"]
        verifier("le message porte la consigne, le rôle et le niveau",
                 "clone le dépôt" in corps.get("message", "")
                 and "administrateur" in corps.get("message", "")
                 and "autonome" in corps.get("message", ""), corps)
        verifier("le clic ouvre la session", corps.get("click") == lien, corps.get("click"))
        verifier("le titre dit que c'est OBSIA", "OBSIA" in corps.get("title", ""), corps)
    finally:
        faux.arreter()
        shutil.rmtree(dossier, ignore_errors=True)


def tester_la_redirection_n_emporte_pas_le_jeton():
    """Un 30x ne se suit pas : le jeton reste sur l'autorité qu'on a nommée."""
    cible = FauxNtfy()
    relais = FauxNtfy(code=302, vers=f"{cible.url}/obsia-accords")
    dossier, chemin = dossier_avec_jeton()
    donnees = tempfile.mkdtemp(prefix="obsia-ntfy-redirection-")
    try:
        journal = demandes.Journal(donnees)
        trace = io.StringIO()
        with contextlib.redirect_stderr(trace):
            parti = ntfy.notifier(configuration(ntfy_url=relais.url, ntfy_jeton=chemin),
                                  "une consigne", "assistant", "prudent",
                                  journal=journal)
        verifier("une redirection ne vaut pas un envoi", parti is False)
        verifier("la requête s'arrête au serveur nommé", len(relais.recues) == 1, relais.recues)
        verifier("la redirection n'est pas suivie : le jeton ne change pas d'hôte",
                 cible.recues == [], cible.recues)
        with open(os.path.join(donnees, "demandes-journal.jsonl"), encoding="utf-8") as f:
            alertes = [json.loads(l) for l in f.read().split("\n") if l.strip()]
        verifier("la redirection est consignée avec son code",
                 len(alertes) == 1 and alertes[0].get("detail") == "HTTP 302", alertes)
        verifier("la redirection ne recopie pas le jeton",
                 JETON not in trace.getvalue() and JETON not in json.dumps(alertes),
                 trace.getvalue())
    finally:
        relais.arreter()
        cible.arreter()
        shutil.rmtree(dossier, ignore_errors=True)
        shutil.rmtree(donnees, ignore_errors=True)


def tester_un_jeton_mal_forme_ne_part_jamais():
    """Un jeton porteur d'un saut de ligne, ou hors latin-1, ferait lever un
    `ValueError` dont le texte le recopie : on refuse avant l'en-tête."""
    faux = FauxNtfy()
    try:
        for nom, valeur in (("un saut de ligne", JETON + "\nX-Fuite: 1"),
                            ("un caractère hors latin-1", "jeton-\u2019-de-test")):
            dossier, chemin = dossier_avec_jeton(contenu=valeur)
            try:
                trace = io.StringIO()
                leve = ""
                try:
                    with contextlib.redirect_stderr(trace):
                        parti = ntfy.notifier(
                            configuration(ntfy_url=faux.url, ntfy_jeton=chemin),
                            "une consigne", "assistant", "prudent")
                except Exception as exc:  # noqa: BLE001 — le défaut : ça lève
                    parti = False
                    leve = exc.__class__.__name__  # jamais le texte : il porte le jeton
                verifier(f"un jeton avec {nom} est refusé sans lever", not leve, leve)
                verifier(f"un jeton avec {nom} ne part pas", parti is False, parti)
                verifier(f"un jeton avec {nom} n'est jamais recopié sur stderr",
                         valeur.strip() not in trace.getvalue()
                         and JETON not in trace.getvalue(), trace.getvalue())
            finally:
                shutil.rmtree(dossier, ignore_errors=True)
        verifier("un jeton mal formé ne bâtit aucune requête",
                 faux.recues == [], faux.recues)
    finally:
        faux.arreter()


def tester_prevenir_n_imprime_jamais_l_exception():
    """Le texte d'une exception peut porter le jeton : `prevenir` ne l'imprime pas."""
    faux = FauxNtfy()
    dossier, chemin = dossier_avec_jeton()
    vrai = ntfy.notifier

    def leve(*args, **kwargs):
        raise ValueError(f"Invalid header value: Bearer {JETON}")

    ntfy.notifier = leve
    trace = io.StringIO()
    try:
        with contextlib.redirect_stderr(trace):
            ntfy.prevenir(configuration(ntfy_url=faux.url, ntfy_jeton=chemin),
                          "une consigne", "assistant", "prudent",
                          titre="accord attendu")
            for _ in range(300):
                if trace.getvalue():
                    break
                time.sleep(0.01)
        verifier("prevenir prévient quand même", bool(trace.getvalue()), trace.getvalue())
        verifier("prevenir n'imprime jamais l'exception brute",
                 JETON not in trace.getvalue() and "Invalid header" not in trace.getvalue(),
                 trace.getvalue())
    finally:
        ntfy.notifier = vrai
        faux.arreter()
        shutil.rmtree(dossier, ignore_errors=True)


def tester_le_bruit_des_fins_de_tour():
    """Seul un tour venu de la personne prévient le téléphone ; l'échec se dit."""
    from obsia_ui import session as module_session
    from obsia_ui.gestionnaire import sessions as module_sessions

    titre = module_sessions.titre_de_fin
    personne = module_session.Tour(instruction="range mes notes")
    en_erreur = module_session.Tour(instruction="range mes notes",
                                    erreur="modèle injoignable")
    reveil = module_session.Tour(instruction="compte rendu",
                                 reveil={"carte": "c1", "statut": "termine"})
    delegue = module_session.Tour(instruction="ticket", agent="contradicteur")
    verifier("un tour de la personne s'annonce « tour terminé »",
             titre(personne, True) == "tour terminé", titre(personne, True))
    verifier("un tour en erreur s'annonce « tour en échec »",
             titre(en_erreur, True) == "tour en échec", titre(en_erreur, True))
    verifier("un réveil de sous-agent ne prévient pas le téléphone",
             titre(reveil, True) == "", titre(reveil, True))
    verifier("un tour délégué ne prévient pas le téléphone",
             titre(delegue, False) == "", titre(delegue, False))


def tester_une_panne_qui_dure_ne_se_repete_pas():
    """Une panne qui dure se dit une fois ; un succès la fait dire de nouveau."""
    faux = FauxNtfy()
    place = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    place.bind(("127.0.0.1", 0))
    port = place.getsockname()[1]
    place.close()
    dossier, chemin = dossier_avec_jeton()
    panne = configuration(ntfy_url=f"http://127.0.0.1:{port}", ntfy_jeton=chemin)
    sain = configuration(ntfy_url=faux.url, ntfy_jeton=chemin)
    ntfy._DERNIER_ECHEC["detail"] = None
    try:
        trace = io.StringIO()
        with contextlib.redirect_stderr(trace):
            partis = [ntfy.notifier(panne, "une consigne", "assistant", "prudent")
                      for _ in range(3)]
        verifier("une panne qui dure ne se dit qu'une fois",
                 bool(partis) and not any(partis)
                 and trace.getvalue().count("\n") == 1, trace.getvalue())
        trace = io.StringIO()
        with contextlib.redirect_stderr(trace):
            reussi = ntfy.notifier(sain, "une consigne", "assistant", "prudent")
            encore = ntfy.notifier(panne, "une consigne", "assistant", "prudent")
        verifier("un échec après un succès se dit de nouveau",
                 reussi and encore is False and bool(trace.getvalue()), trace.getvalue())
    finally:
        ntfy._DERNIER_ECHEC["detail"] = None
        faux.arreter()
        shutil.rmtree(dossier, ignore_errors=True)


def tester_le_service_ne_garde_pas_le_userinfo():
    """Une adresse peut porter un utilisateur et un mot de passe : l'état les tait."""
    dossier, chemin = dossier_avec_jeton()
    try:
        etat = ntfy.etat(configuration(
            ntfy_url="http://utilisateur:motdepasse@127.0.0.1:2586", ntfy_jeton=chemin))
        verifier("l'état ne montre que l'hôte et le port",
                 etat["service"] == "127.0.0.1:2586", etat["service"])
        verifier("le userinfo ne s'affiche nulle part",
                 "utilisateur" not in json.dumps(etat)
                 and "motdepasse" not in json.dumps(etat), etat)
    finally:
        shutil.rmtree(dossier, ignore_errors=True)


def tester_desactive_ne_casse_rien():
    ntfy._DEJA_DIT.clear()
    dossier, chemin = dossier_avec_jeton()
    try:
        trace = io.StringIO()
        with contextlib.redirect_stderr(trace):
            parti = ntfy.notifier(configuration(), "une consigne", "assistant", "prudent")
        verifier("sans adresse, la notification ne part pas et ne lève pas", parti is False)
        verifier("sans adresse, c'est dit", "adresse" in trace.getvalue(), trace.getvalue())

        trace2 = io.StringIO()
        with contextlib.redirect_stderr(trace2):
            ntfy.notifier(configuration(), "une autre consigne", "assistant", "prudent")
        verifier("la même raison ne se répète pas à chaque demande",
                 trace2.getvalue() == "", trace2.getvalue())

        trace3 = io.StringIO()
        with contextlib.redirect_stderr(trace3):
            parti = ntfy.notifier(configuration(ntfy_url="http://127.0.0.1:2586",
                                                ntfy_jeton=os.path.join(dossier, "absent")),
                                  "une consigne", "assistant", "prudent")
        verifier("jeton absent : la notification ne part pas, sans lever", parti is False)
        verifier("jeton absent : c'est dit, sans le recopier",
                 "jeton" in trace3.getvalue() and JETON not in trace3.getvalue(),
                 trace3.getvalue())
    finally:
        shutil.rmtree(dossier, ignore_errors=True)


def tester_la_panne_ne_bloque_pas():
    dossier, chemin = dossier_avec_jeton()
    donnees = tempfile.mkdtemp(prefix="obsia-ntfy-panne-")
    try:
        journal = demandes.Journal(donnees)
        debut = time.time()
        parti = ntfy.notifier(configuration(ntfy_url="http://127.0.0.1:1",
                                            ntfy_jeton=chemin),
                              "une consigne", "assistant", "prudent", journal=journal)
        duree = time.time() - debut
        verifier("serveur éteint : la notification ne part pas et ne lève pas", parti is False)
        verifier("serveur éteint : on ne bloque pas la demande", duree < 2.0, f"{duree:.2f} s")
        with open(os.path.join(donnees, "demandes-journal.jsonl"), encoding="utf-8") as f:
            alertes = [json.loads(l) for l in f.read().split("\n") if l.strip()]
        verifier("l'échec est consigné au journal",
                 len(alertes) == 1 and alertes[0].get("alerte") == "ntfy", alertes)
        verifier("le journal ne recopie ni le jeton ni l'adresse",
                 JETON not in json.dumps(alertes) and "127.0.0.1" not in json.dumps(alertes),
                 alertes)

        faux = FauxNtfy(code=503)
        try:
            parti = ntfy.notifier(configuration(ntfy_url=faux.url, ntfy_jeton=chemin),
                                  "une consigne", "assistant", "prudent", journal=journal)
            verifier("le serveur refuse : la notification ne part pas", parti is False)
            with open(os.path.join(donnees, "demandes-journal.jsonl"), encoding="utf-8") as f:
                alertes = [json.loads(l) for l in f.read().split("\n") if l.strip()]
            verifier("le refus du serveur est consigné avec son code",
                     alertes[-1].get("detail", "").find("503") >= 0, alertes[-1])
        finally:
            faux.arreter()

        # Un journal qui tombe ne doit pas non plus faire lever la notification.
        class JournalCasse:
            def noter_alerte(self, genre, detail):
                raise OSError("disque plein")

        parti = ntfy.notifier(configuration(ntfy_url="http://127.0.0.1:1",
                                            ntfy_jeton=chemin),
                              "une consigne", "assistant", "prudent",
                              journal=JournalCasse())
        verifier("un journal en panne ne fait pas lever la notification", parti is False)
    finally:
        shutil.rmtree(dossier, ignore_errors=True)
        shutil.rmtree(donnees, ignore_errors=True)


def tester_le_journal_note_une_alerte():
    dossier = tempfile.mkdtemp(prefix="obsia-ntfy-journal-")
    try:
        demandes.Journal(dossier).noter_alerte("ntfy", "HTTP 503")
        with open(os.path.join(dossier, "demandes-journal.jsonl"), encoding="utf-8") as f:
            lignes = [json.loads(l) for l in f.read().split("\n") if l.strip()]
        verifier("une alerte est une ligne du journal",
                 len(lignes) == 1 and lignes[0]["alerte"] == "ntfy"
                 and lignes[0]["detail"] == "HTTP 503", lignes)
        verifier("une alerte est horodatée",
                 isinstance(lignes[0].get("instant"), (int, float)), lignes[0])
        mode = stat.S_IMODE(os.stat(os.path.join(dossier, "demandes-journal.jsonl")).st_mode)
        verifier("une alerte n'ouvre pas les droits du journal", mode == 0o600, oct(mode))
    finally:
        shutil.rmtree(dossier, ignore_errors=True)


def main():
    ntfy._DEJA_DIT.clear()
    tester_l_etat()
    tester_notifier()
    tester_la_redirection_n_emporte_pas_le_jeton()
    tester_un_jeton_mal_forme_ne_part_jamais()
    tester_prevenir_n_imprime_jamais_l_exception()
    tester_le_bruit_des_fins_de_tour()
    tester_une_panne_qui_dure_ne_se_repete_pas()
    tester_le_service_ne_garde_pas_le_userinfo()
    tester_desactive_ne_casse_rien()
    tester_la_panne_ne_bloque_pas()
    tester_le_journal_note_une_alerte()


if __name__ == "__main__":
    main()
    if ECHECS:
        print(f"\n{len(ECHECS)} échec(s) :")
        for echec in ECHECS:
            print(f"  - {echec}")
        sys.exit(1)
    print("\nTout est vert.")
