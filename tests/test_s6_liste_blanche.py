#!/usr/bin/env python3
"""2026-11-22 — S6 : la liste blanche du relais, PAR PONT (bac seulement).

Le relais refusait de joindre n'importe quoi tant qu'il était vivant : le
mode journal (S1-S5) consignait, la liste blanche (S6) décide. Un sous-agent
du bac ne joint que ce que SON PONT a le droit de joindre — liste validée
par l'utilisateur le 2026-11-22 ; tout le reste est refusé, télémétrie en
premier.

Cette suite prouve :

  1. le fichier de données — un seul, lisible, modifiable : écrit avec les
     listes validées s'il manque, relu quand il bouge (sans relancer) ;
  2. la correspondance **exacte** `hôte:port` — jamais un suffixe
     (`evil-api.anthropic.com` ne passe pas pour `api.anthropic.com`),
     jamais un port voisin ;
  3. le fail-closed par pont : pont non nommé, pont inconnu de la liste,
     cible hors liste — 403 qui se nomme (2026-11-26), une ligne de journal `refus` ;
  4. le transféreur du bac porte le **pont** (pas la version) dans l'argv,
     et la preuve réelle sous bwrap : une cible listée passe, une cible
     voisine non listée reçoit 403 ;
  5. la télémétrie bloquée **par défaut** : `mcp-proxy.anthropic.com`,
     `*.sentry.io`, `http-intake.logs.*.datadoghq.com`,
     `experiments.mistral.services` ne sont nulle part dans les listes.

Usage : python3 tests/test_s6_liste_blanche.py
"""

import json
import os
import socket
import subprocess
import sys
import tempfile
import threading
import time

RACINE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, RACINE)

FAUX_XDG = tempfile.mkdtemp(prefix="obsia-xdg-s6-")
os.environ["XDG_RUNTIME_DIR_ORIGINE"] = os.environ.get("XDG_RUNTIME_DIR") or ""
os.environ["XDG_RUNTIME_DIR"] = FAUX_XDG
DONNEES = os.path.join(FAUX_XDG, "donnees")
CHANTIER = os.path.join(FAUX_XDG, "chantier")
COFFRE = os.path.join(FAUX_XDG, "coffre")
OUVERT = os.path.join(COFFRE, "0-EN-VRAC", "v1")

from obsia_ui import bac, relais  # noqa: E402

ECHECS = []
GITHUB = ["github.com:443", "api.github.com:443", "codeload.github.com:443"]
TELEMETRIE = ("mcp-proxy.anthropic.com", "sentry.io", "datadoghq.com",
              "experiments.mistral.services")


def verifier(nom, condition, detail=""):
    marque = "OK " if condition else "ÉCHEC"
    print(f"[{marque}] {nom}" + (f" — {detail}" if detail and not condition else ""))
    if not condition:
        ECHECS.append(nom)
    return condition


def journal(nombre=0, essais=40):
    for _ in range(essais):
        time.sleep(0.1)
        chemin = os.path.join(DONNEES, "relais-journal.jsonl")
        lignes = ([json.loads(l) for l in open(chemin, encoding="utf-8")
                   if l.strip()] if os.path.exists(chemin) else [])
        if len(lignes) >= nombre:
            return lignes
    return lignes


def ecrire_la_liste(liste: dict) -> None:
    with open(os.path.join(DONNEES, relais.LISTE_BLANCHE_NOM),
              "w", encoding="utf-8") as f:
        json.dump(liste, f, ensure_ascii=False, indent=2)


def ouvrir_le_relais():
    r = relais.Relais(DONNEES, ports_de_l_interface=())
    r.demarrer()
    return r


def CONNECT(pont: str, etiquete: str, cible: str, ref_tete: bytes = b""):
    """Une connexion directe au relais, tête de transféreur comprise.
    Rend `(reponse, lignes_recues)` : la première ligne HTTP et ce qui a
    suivi."""
    c = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    c.settimeout(6)
    try:
        # Pont authentifié (2026-11-24) : un pont se joint par SA socket ;
        # sans pont, la socket principale — qui n'en donne aucun.
        c.connect(relais.socket_du_pont(chemin_relais, pont) if pont else chemin_relais)
        tete = f"X-Obsia-Sous-Agent: {etiquete}\r\n".encode()
        if pont is not None:
            tete += f"X-Obsia-Sous-Agent-Pont: {pont}\r\n".encode()
        c.sendall(tete + f"CONNECT {cible} HTTP/1.1\r\n\r\n".encode() + ref_tete)
        bout = c.recv(200)
        # Un refus porte son explication après la ligne de statut : lire
        # jusqu'à la fermeture (bornée), sans attendre un tunnel ouvert.
        if not bout.startswith(b"HTTP/1.1 200"):
            while len(bout) < 4000:
                suite = c.recv(1000)
                if not suite:
                    break
                bout += suite
        return bout, b""
    except OSError as exc:
        return b"", str(exc).encode()
    finally:
        c.close()


chemin_relais = ""


def sans_registre(contenu: dict) -> dict:
    return {p: h for p, h in contenu.items() if not p.startswith("_")}


def main():
    global chemin_relais
    os.makedirs(CHANTIER)
    os.makedirs(OUVERT)

    # ---------------------------------------- 1. le fichier de données
    verifier("le nom du fichier est posé une fois au module, pas dispersé",
             relais.LISTE_BLANCHE_NOM == "relais-liste-blanche.json")
    chemin_liste = os.path.join(DONNEES, relais.LISTE_BLANCHE_NOM)
    verifier("relire un fichier absent le pose (listes validées)",
             not os.path.exists(chemin_liste)
             and relais.liste_blanche(DONNEES)
             and os.path.exists(chemin_liste))
    ecrit = json.load(open(chemin_liste, encoding="utf-8"))
    verifier("un fichier neuf note toutes les migrations comme faites",
             ecrit.pop(relais.CLE_MIGRATIONS, None)
             == [nom for nom, _, _ in relais.MIGRATIONS], str(ecrit))
    verifier("les listes validées y sont, mot pour mot",
             ecrit == relais.LISTE_BLANCHE_DEFAUT
             and ecrit["acp:claude"] == ["api.anthropic.com:443",
                                         "platform.claude.com:443",
                                         "registry.npmjs.org:443"] + GITHUB
             and ecrit["acp:vibe"] == ["api.mistral.ai:443", "chat.mistral.ai:443",
                                       "console.mistral.ai:443"] + GITHUB
             and ecrit["acp:opencode"] == ["opencode.ai:443",
                                           "models.opencode.ai:443"] + GITHUB
             and ecrit["local"] == ["100.64.0.6:8090"],
             str(ecrit))
    verifier("GitHub ouvert aux trois ponts ACP, fermé au local (PR n°1)",
             all(relais.autorise_pont(relais.LISTE_BLANCHE_DEFAUT, pont, "github.com", 443)
                 for pont in ("acp:claude", "acp:vibe", "acp:opencode"))
             and not relais.autorise_pont(relais.LISTE_BLANCHE_DEFAUT, "local",
                                          "github.com", 443))
    verifier("la télémétrie bloquée par défaut : absente des listes",
             all(h == "" or not any(t in h for t in TELEMETRIE)
                 for h in [h for v in ecrit.values() for h in v]))
    # Un fichier cassé ne ferme pas tout en silence : il vaut les listes
    # validées, récrit lisible.
    with open(chemin_liste, "w", encoding="utf-8") as f:
        f.write("{pas du tout du json")
    verifier("un fichier illisible vaut les listes validées, récrit lisible",
             relais.liste_blanche(DONNEES) == relais.LISTE_BLANCHE_DEFAUT
             and sans_registre(json.load(open(chemin_liste, encoding="utf-8")))
             == relais.LISTE_BLANCHE_DEFAUT)

    # Un fichier d'avant #275 (ère S6) : le relais le relit tel quel, donc
    # sans migration GitHub n'atteindrait jamais une machine déployée.
    ere_s6 = {"acp:claude": ["api.anthropic.com:443", "mon-ajout.fr:443"],
              "acp:vibe": ["api.mistral.ai:443"],
              "local": ["100.64.0.6:8090"]}
    with open(chemin_liste, "w", encoding="utf-8") as f:
        json.dump(ere_s6, f)
    migree = relais.liste_blanche(DONNEES)
    verifier("migration : un fichier d'ère S6 reçoit GitHub sur ses ponts ACP",
             migree["acp:claude"] == ["api.anthropic.com:443",
                                      "mon-ajout.fr:443"] + GITHUB
             and migree["acp:vibe"] == ["api.mistral.ai:443"] + GITHUB,
             str(migree))
    verifier("migration : un pont absent n'est pas recréé, local inchangé",
             "acp:opencode" not in migree
             and migree["local"] == ["100.64.0.6:8090"], str(migree))
    verifier("migration : le registre n'est pas lu comme un pont",
             relais.CLE_MIGRATIONS not in migree
             and not relais.autorise_pont(migree, relais.CLE_MIGRATIONS,
                                          "2026-11-24-github-acp", 0))
    # Un hôte retiré à la main après la migration n'est pas remis.
    retire = json.load(open(chemin_liste, encoding="utf-8"))
    retire["acp:vibe"].remove("github.com:443")
    with open(chemin_liste, "w", encoding="utf-8") as f:
        json.dump(retire, f)
    verifier("migration : appliquée une fois, un retrait à la main tient",
             "github.com:443" not in relais.liste_blanche(DONNEES)["acp:vibe"])

    # ----------------------------------- 2. la correspondance exacte
    la_liste = relais.LISTE_BLANCHE_DEFAUT
    verifier("exacte : api.anthropic.com:443 passe pour claude",
             relais.autorise_pont(la_liste, "acp:claude",
                                  "api.anthropic.com", 443))
    verifier("exacte : evil-api.anthropic.com ne passe pas (pas de suffixe)",
             not relais.autorise_pont(la_liste, "acp:claude",
                                      "evil-api.anthropic.com", 443))
    verifier("exacte : api.anthropic.com.evil.fr ne passe pas non plus",
             not relais.autorise_pont(la_liste, "acp:claude",
                                      "api.anthropic.com.evil.fr", 443))
    verifier("exacte : le port exact compte, pas l'hôte seul",
             not relais.autorise_pont(la_liste, "acp:claude",
                                     "api.anthropic.com", 444))
    verifier("exacte : un hôte d'un autre pont ne traverse pas les listes",
             not relais.autorise_pont(la_liste, "acp:opencode",
                                      "api.anthropic.com", 443))
    verifier("fail-closed : un pont inconnu de la liste ne joint rien",
             not relais.autorise_pont(la_liste, "acp:inconnu",
                                      "api.mistral.ai", 443))
    verifier("fail-closed : un pont non nommé ne joint rien",
             not relais.autorise_pont(la_liste, "", "opencode.ai", 443))
    verifier("fail-closed : la télémétrie de claude est refusée",
             not relais.autorise_pont(la_liste, "acp:claude",
                                      "mcp-proxy.anthropic.com", 443)
             and not relais.autorise_pont(la_liste, "acp:claude",
                                           "o1.ingest.sentry.io", 443))
    verifier("fail-closed : la télémétrie de mistral est refusée",
             not relais.autorise_pont(la_liste, "acp:vibe",
                                       "experiments.mistral.services", 443)
             and not relais.autorise_pont(la_liste, "acp:vibe",
                                           "http-intake.logs.datadoghq.com", 443))

    # ------------------------------- 3. le relais réel : refus et journal
    # Mesuré 2026-11-22 (épreuve réelle) : un relais neuf sur un dossier de
    # données VIERGE — aucune liste déjà posée — refusait tout en
    # `pont_inconnu` : la sentinelle de mtime du fichier absent (-1.0)
    # valait celle du départ, et `_la_liste` croyait « rien n'a bougé ».
    donnees_neuve = os.path.join(FAUX_XDG, "donnees-neuves")
    r_neuf = relais.Relais(donnees_neuve, ports_de_l_interface=())
    r_neuf.demarrer()
    verifier("un relais neuf sans liste déjà posée la charge (pas vide)",
             r_neuf._la_liste().get("acp:claude")
             == relais.LISTE_BLANCHE_DEFAUT["acp:claude"]
             and os.path.exists(os.path.join(
                 donnees_neuve, relais.LISTE_BLANCHE_NOM)))
    r_neuf.arreter()
    r = ouvrir_le_relais()
    chemin_relais = r.chemin
    cible = socket.socket()
    cible.bind(("127.0.0.1", 0))
    cible.listen(2)
    port_autorise = cible.getsockname()[1]
    ecrire_la_liste({"acp:claude": [f"127.0.0.1:{port_autorise}"]})

    reponse, _ = CONNECT("acp:claude", "V1", f"127.0.0.1:{port_autorise}")
    verifier("le pont listé joint sa cible (tunnel 200)",
             reponse.startswith(b"HTTP/1.1 200"), str(reponse[:40]))
    verifier("et la ligne de journal ne dit aucun refus",
             journal(1)[-1].get("refus", "") == "", str(journal(1)[-1]))
    verifier("la ligne porte le pont? non : l'étiquette de la VERSION (journal)",
             journal(1)[-1].get("sous_agent") == "V1")

    voisine = socket.socket()
    voisine.bind(("127.0.0.1", 0))
    voisine.listen(2)
    port_voisine = voisine.getsockname()[1]
    reponse, _ = CONNECT("acp:claude", "V2", f"127.0.0.1:{port_voisine}")
    # 2026-11-26 : un refus de liste blanche est un 403 qui se nomme — un 503
    # muet faisait conclure l'agent à une panne réseau.
    verifier("la cible voisine (port non listé) reçoit 403, pas 503",
             reponse.startswith(b"HTTP/1.1 403"), str(reponse[:40]))
    texte = reponse.decode("utf-8", "replace")
    verifier("… avec l'en-tête X-Obsia-Refus: hors_liste",
             "X-Obsia-Refus: hors_liste" in texte, texte[:300])
    verifier("… et une explication : OBSIA-UI, liste blanche, pas une panne, le pont",
             all(m in texte for m in ("OBSIA-UI", "liste blanche", "pas une panne", "acp:claude")),
             texte[:400])
    lignes = journal(2)
    refus = [l for l in lignes if l.get("refus") == "hors_liste"]
    verifier("le refus est consigné au journal du relais, `refus` en évidence",
             len(refus) == 1 and refus[0].get("hote") == "127.0.0.1"
             and refus[0].get("port") == port_voisine, str(lignes[-2:]))

    reponse, _ = CONNECT(None, "V3", f"127.0.0.1:{port_autorise}")
    verifier("un transféreur sans pont (cas hérité) reçoit 403, sans « pont « ? » »",
             reponse.startswith(b"HTTP/1.1 403") and b"X-Obsia-Refus: sans_pont" in reponse
             and "« ? »" not in reponse.decode("utf-8", "replace")
             and "sans pont" in reponse.decode("utf-8", "replace"), str(reponse[:300]))
    # Une cible invalide se nomme et se consigne aussi (relecture de #290).
    reponse, _ = CONNECT("acp:claude", "V5", "example.com.:443")
    verifier("une cible invalide reçoit 400 qui se nomme",
             reponse.startswith(b"HTTP/1.1 400") and b"X-Obsia-Refus: cible_invalide" in reponse
             and "pas une panne" in reponse.decode("utf-8", "replace"), str(reponse[:200]))
    verifier("… et se consigne au journal",
             any(l.get("refus") == "cible_invalide" for l in journal(5)), str(journal(5)[-1:]))
    reponse, _ = CONNECT("acp:vibe", "V4", f"127.0.0.1:{port_autorise}")
    verifier("un pont absent de la liste reçoit 403, X-Obsia-Refus: pont_inconnu",
             reponse.startswith(b"HTTP/1.1 403") and b"X-Obsia-Refus: pont_inconnu" in reponse,
             str(reponse[:120]))
    lignes = journal(4)
    inconnus = [l for l in lignes if l.get("refus") == "pont_inconnu"]
    sans = [l for l in lignes if l.get("refus") == "sans_pont"]
    verifier("refus consignés : « sans_pont » (socket principale), « pont_inconnu » (pont absent)",
             len(inconnus) == 1 and len(sans) == 1, str(lignes[-2:]))

    # Pont authentifié (2026-11-24) : le constat du 2026-11-22 (« le pont
    # est auto-déclaré, l'usurpation reste bornée à l'union des listes ») est
    # corrigé. L'en-tête posé dans le bac ne compte plus : sur la socket de
    # claude, se dire « acp:vibe » ne donne pas la liste vibe ; sur la socket
    # principale, aucun en-tête ne donne une liste.
    ecrire_la_liste({"acp:claude": [f"127.0.0.1:{port_autorise}"],
                     "acp:vibe": [f"127.0.0.1:{port_voisine}"]})

    def usurper(socket_chemin, cible):
        c = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        c.settimeout(6)
        try:
            c.connect(socket_chemin)
            c.sendall(("X-Obsia-Sous-Agent: usurpateur\r\nX-Obsia-Sous-Agent-Pont: acp:vibe\r\n"
                       f"CONNECT {cible} HTTP/1.1\r\n\r\n").encode())
            return c.recv(200)
        except OSError as exc:
            return str(exc).encode()
        finally:
            c.close()

    socket_claude = relais.socket_du_pont(chemin_relais, "acp:claude")
    verifier("pont authentifié : chaque pont a sa propre socket",
             socket_claude and socket_claude != chemin_relais
             and socket_claude != relais.socket_du_pont(chemin_relais, "acp:vibe"))
    reponse = usurper(socket_claude, f"127.0.0.1:{port_voisine}")
    verifier("pont authentifié : sur la socket de claude, se dire « acp:vibe » "
             "ne donne pas la liste vibe", reponse.startswith(b"HTTP/1.1 403"), str(reponse[:40]))
    reponse = usurper(socket_claude, f"127.0.0.1:{port_autorise}")
    verifier("… la socket de claude garde la liste claude, quoi que dise la tête",
             reponse.startswith(b"HTTP/1.1 200"), str(reponse[:40]))
    reponse = usurper(chemin_relais, f"127.0.0.1:{port_voisine}")
    verifier("pont authentifié : sur la socket principale, l'en-tête ne donne rien",
             reponse.startswith(b"HTTP/1.1 403"), str(reponse[:40]))
    # Relecture de #279 : le nombre de ponts est borné.
    r_plafond = relais.Relais(os.path.join(FAUX_XDG, "donnees-plafond"), ports_de_l_interface=())
    r_plafond.demarrer()
    ouverts = [relais.socket_du_pont(r_plafond.chemin, f"essai-{n}")
               for n in range(relais.PLAFOND_PONTS + 5)]
    r_plafond.arreter()
    verifier("le nombre de ponts est plafonné (au-delà : aucune socket)",
             ouverts[-1] == "" and sum(1 for o in ouverts if o) <= relais.PLAFOND_PONTS,
             f"{sum(1 for o in ouverts if o)} ouverts")
    verifier("un nom de pont hors forme est refusé (pas de socket)",
             relais.socket_du_pont(chemin_relais, "../../etc") == ""
             and relais.socket_du_pont(chemin_relais, "acp claude") == "")

    # Le fichier se modifie à chaud : pas de relance, la prochaine connexion
    # obéit. Les deux cibles vivent : seule la liste décide.
    ecrire_la_liste({"acp:claude": [f"127.0.0.1:{port_voisine}"]})
    reponse, _ = CONNECT("acp:claude", "V5", f"127.0.0.1:{port_autorise}")
    verifier("à chaud : l'ancienne cible devient refusée",
             reponse.startswith(b"HTTP/1.1 403"), str(reponse[:40]))
    reponse, _ = CONNECT("acp:claude", "V6", f"127.0.0.1:{port_voisine}")
    verifier("à chaud : la nouvelle cible passe sans relance",
             reponse.startswith(b"HTTP/1.1 200"), str(reponse[:40]))

    # --------------------------- 4. le transféreur porte le pont (bac)
    os.makedirs(CHANTIER, exist_ok=True)
    argv = bac.commande([sys.executable, "-c", "pass"], racine=COFFRE,
                        ouvert=OUVERT, dossier_travail=CHANTIER,
                        etiquete="V1 Journal", outil="acp:vibe",
                        socket_rela=r.chemin)
    texte = " ".join(argv)
    verifier("l'argv du transféreur porte le pont transmis au lancement",
             "acp:vibe" in texte and "relais-transfereur.py" in texte,
             str([a for a in argv if "acp:" in str(a)]))

    if bac.disponible():
        # La preuve réelle : sous bwrap, une sonde joint le transféreur du
        # bac comme le pont le fait (proxy). Cible listée : elle passe.
        # Cible non listée : 403 qui se nomme (2026-11-26), la sonde le lit.
        servie = socket.socket()
        servie.bind(("127.0.0.1", 0))
        servie.listen(2)
        port_sonde = servie.getsockname()[1]

        def servir():
            try:
                cnx, _ = servie.accept()
                cnx.recv(4096)
                cnx.sendall(b"HTTP/1.1 200 OK\r\nContent-Length: 2\r\n\r\nok")
                cnx.close()
            except OSError:
                pass

        threading.Thread(target=servir, daemon=True).start()
        ecrire_la_liste({"acp:opencode": [f"127.0.0.1:{port_sonde}"]})
        sonde = os.path.join(CHANTIER, "sonde-s6.py")
        source = """import http.client, json
r = {}
for nom, port in [("listee", PORT_LISTEE), ("hors_liste", PORT_HORS)]:
    try:
        c = http.client.HTTPConnection("127.0.0.1", 3128, timeout=15)
        c.set_tunnel("127.0.0.1", int(port))
        c.request("GET", "/x", headers={"Authorization": "Bearer sonde"})
        r[nom] = str(c.getresponse().status)
    except Exception as e:
        r[nom] = "echec:" + type(e).__name__ + ":" + str(e)[:80]
print(json.dumps(r))
"""
        with open(sonde, "w", encoding="utf-8") as f:
            f.write(f"PORT_LISTEE = {str(port_sonde)!r}\n"
                    f"PORT_HORS = {str(port_sonde + 1)!r}\n" + source)
        sortie = subprocess.run(
            bac.commande(["/usr/bin/python3", sonde], racine=COFFRE,
                         ouvert=OUVERT, dossier_travail=CHANTIER,
                         etiquete="Sonde S6", outil="acp:opencode",
                         socket_rela=r.chemin),
            capture_output=True, text=True,
            env=bac.epurer({"PATH": "/usr/bin:/bin", "HOME": FAUX_XDG,
                            "OBSIA_SOUS_AGENT": "Sonde S6"}),
            timeout=120)
        mesures = {}
        try:
            mesures = json.loads(sortie.stdout.strip().splitlines()[-1])
        except (ValueError, IndexError):
            pass
        verifier("sous bwrap, le pont listé voit sa cible (200)",
                 mesures.get("listee") == "200", str(mesures))
        verifier("sous bwrap, la cible hors liste reçoit le 403 du relais",
                 "403" in str(mesures.get("hors_liste", "")),
                 f"{mesures} {sortie.stderr[-150:]!r}")
        servie.close()
    else:
        verifier("bwrap absent ici : la preuve réelle est sautée", True)

    # --------------------------------------------------- rangement
    cible.close()
    voisine.close()
    r.arreter()
    os.environ["XDG_RUNTIME_DIR"] = os.environ.get("XDG_RUNTIME_DIR_ORIGINE") or ""

    print()
    if not ECHECS:
        print("la liste blanche du relais (S6) : tout passe")
    return 1 if ECHECS else 0


if __name__ == "__main__":
    main()
    sys.exit(1 if ECHECS else 0)
