"""Le fichier de secrets du service (sops+age) — contrat §4, solution §5.

Ce que ces tests prouvent, et rien de plus : le clair ne touche jamais le disque,
le chiffrement passe par `sops --encrypt --age` avec la clé publique des règles,
le fichier est réécrit entier (témoin + valeurs reçues + saisie) par temporaire
puis renommage, et une saisie est refusée — dite, sans valeur — quand le témoin
manque ou quand sops est absent. Le vrai chiffrement est celui de sops ; ici il
est simulé par `tests/fake_sops.py`, avec une clé factice dans un dossier
temporaire : jamais la vraie clé, jamais `~/.config`.
"""

import contextlib
import io
import json
import os
import shutil
import stat
import sys
import tempfile

ICI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, ICI)
sys.path.insert(0, os.path.dirname(ICI))

import fake_sops  # noqa: E402

from obsia_ui import fournisseurs as module_fournisseurs  # noqa: E402
from obsia_ui import secrets as module_secrets  # noqa: E402

ECHECS = []


def verifier(nom, condition, detail=""):
    if condition:
        print(f"[OK] {nom}")
    else:
        print(f"ÉCHEC {nom} — {detail}")
        ECHECS.append(nom)


def contenu(chemin):
    with open(chemin, encoding="utf-8") as f:
        return f.read()


def tester_le_fichier_de_service():
    installe = fake_sops.installer()
    donnees = tempfile.mkdtemp(prefix="obsia-secrets-donnees-")
    try:
        fake_sops.poser(installe)
        module_secrets.oublier()
        # Une valeur reçue au démarrage, comme `sops exec-env` la donnerait.
        os.environ["OBSIA_UI_CLE_aaaa1111bbbb"] = "cle-recue-au-demarrage-0001"

        module_secrets.enregistrer({"aaaa1111bbbb": "cle-recue-au-demarrage-0001",
                                    "cccc2222dddd": "cle-saisie-a-l-ecran-0002"})

        texte = contenu(installe.fichier)
        verifier("le fichier de service est créé", os.path.exists(installe.fichier))
        verifier("il est en 600", stat.S_IMODE(os.stat(installe.fichier).st_mode) == 0o600,
                 oct(stat.S_IMODE(os.stat(installe.fichier).st_mode)))
        verifier("il porte le témoin", "OBSIA_FICHIER_DE_SERVICE:" in texte, texte[:80])
        verifier("il porte les deux noms", "OBSIA_UI_CLE_aaaa1111bbbb:" in texte
                 and "OBSIA_UI_CLE_cccc2222dddd:" in texte, texte[:200])
        verifier("aucune valeur en clair dans le fichier",
                 "cle-recue-au-demarrage-0001" not in texte
                 and "cle-saisie-a-l-ecran-0002" not in texte)
        verifier("le dossier ne garde aucun temporaire",
                 sorted(os.listdir(installe.config)) == [".sops.yaml",
                                                         "obsia-ui.secrets.enc.yaml"],
                 os.listdir(installe.config))

        appels = fake_sops.appels(installe)
        verifier("sops a été appelé pour chiffrer", len(appels) == 1 and appels[0]["appel"] == "encrypt",
                 appels)
        verifier("sops a reçu la clé publique des règles",
                 any(a.startswith("age1test") for a in appels[0]["arguments"]),
                 appels[0]["arguments"])
        verifier("aucune valeur ne part en argument",
                 not any("cle-" in a for a in appels[0]["arguments"]),
                 appels[0]["arguments"])

        verifier("le service relit ce qu'il vient d'écrire",
                 module_secrets.cles().get("cccc2222dddd") == "cle-saisie-a-l-ecran-0002",
                 module_secrets.cles())
        verifier("l'empreinte fait huit hexadécimaux",
                 len(module_secrets.empreinte("cle-saisie-a-l-ecran-0002")) == 8
                 and all(c in "0123456789abcdef"
                         for c in module_secrets.empreinte("cle-saisie-a-l-ecran-0002")))
        verifier("l'empreinte d'une clé absente est vide", module_secrets.empreinte("") == "")
    finally:
        os.environ.pop("OBSIA_UI_CLE_aaaa1111bbbb", None)
        fake_sops.retirer()
        shutil.rmtree(installe.dossier, ignore_errors=True)
        shutil.rmtree(donnees, ignore_errors=True)


def tester_les_noms_que_le_panneau_ne_gere_pas():
    """2026-12-29 : réécrit entier, le fichier perdait les connexions des agents isolés."""
    installe = fake_sops.installer()
    nom = "OBSIA_UI_JETON_CLAUDE_OBSIA_LECTURE"
    try:
        fake_sops.poser(installe)
        module_secrets.oublier()
        fake_sops.ecrire_fichier(installe.fichier, {
            module_secrets.TEMOIN: "obsia-ui", nom: "jeton-du-fichier-0001", "MAL-FORME": "jeton-0005", "OBSIA_UI_CLE_retiree": "cle-retiree-0002"})
        # Le service a reçu l'ancien au démarrage ; le fichier fait foi.
        os.environ[nom] = "jeton-perime-0003"
        module_secrets.enregistrer({"neuve": "cle-neuve-0004"})
        verifier("une clé saisie garde la connexion d'un agent isolé, telle que le fichier la porte",
                 {n.strip(chr(34)): v for n, v in fake_sops.lire(installe.fichier).items()} == {
                     module_secrets.TEMOIN: "obsia-ui", nom: "jeton-du-fichier-0001", "MAL-FORME": "jeton-0005",
                     "OBSIA_UI_CLE_neuve": "cle-neuve-0004"},
                 sorted(fake_sops.lire(installe.fichier)))
        verifier("aucune valeur ne part en argument",
                 not any("jeton-" in a or "cle-" in a for appel in fake_sops.appels(installe) for a in appel["arguments"]))

        # Illisible : mieux vaut refuser la clé que perdre la connexion.
        abime = f"{module_secrets.TEMOIN}: ENC[x]\n{nom}: ENC[x]\n"
        with open(installe.fichier, "w", encoding="utf-8") as f:
            f.write(abime)
        try:
            module_secrets.enregistrer({"neuve": "cle-neuve-0004"})
            refus = ""
        except module_secrets.SecretsIndisponibles as exc:
            refus = str(exc)
        verifier("ce qui ne se relit pas refuse l'écriture, en nommant ce qui serait perdu",
                 nom in refus and "cle-neuve" not in refus, refus)
        verifier("… et le fichier n'a pas bougé", contenu(installe.fichier) == abime)
    finally:
        os.environ.pop(nom, None)
        fake_sops.retirer()
        shutil.rmtree(installe.dossier, ignore_errors=True)


def tester_les_refus():
    installe = fake_sops.installer()
    try:
        fake_sops.poser(installe)
        module_secrets.oublier()

        os.environ.pop("OBSIA_FICHIER_DE_SERVICE")
        try:
            module_secrets.enregistrer({"aaaa": "une-cle-quelconque-0003"})
            refuse = ""
        except module_secrets.SecretsIndisponibles as exc:
            refuse = str(exc)
        verifier("sans témoin, l'écriture est refusée", bool(refuse), refuse)
        verifier("le refus nomme le témoin", "OBSIA_FICHIER_DE_SERVICE" in refuse, refuse)
        verifier("le refus ne recopie pas la valeur",
                 "une-cle-quelconque-0003" not in refuse, refuse)
        verifier("rien n'a été écrit", not os.path.exists(installe.fichier))

        fake_sops.poser(installe)
        ancien = os.environ.get("PATH", "")
        os.environ["PATH"] = "/nonexistent"
        try:
            module_secrets.enregistrer({"aaaa": "une-cle-quelconque-0003"})
            refuse = ""
        except module_secrets.SecretsIndisponibles as exc:
            refuse = str(exc)
        finally:
            os.environ["PATH"] = ancien
        verifier("sans sops, l'écriture est refusée", "sops" in refuse, refuse)
        verifier("sans sops, rien n'a été écrit", not os.path.exists(installe.fichier))

        os.remove(installe.regles)
        try:
            module_secrets.enregistrer({"aaaa": "une-cle-quelconque-0003"})
            refuse = ""
        except module_secrets.SecretsIndisponibles as exc:
            refuse = str(exc)
        verifier("sans règles sops, l'écriture est refusée", "règles sops" in refuse, refuse)
    finally:
        fake_sops.retirer()
        shutil.rmtree(installe.dossier, ignore_errors=True)


def tester_le_sops_de_l_unite():
    """`OBSIA_UI_SOPS` : le service suit le chemin que l'unité a noté.

    Sous systemd, le PATH est minimal : `~/.local/bin` n'y est pas, et un
    `shutil.which("sops")` échouerait alors que sops est installé — la saisie
    d'une clé au panneau répondait « sops introuvable ». L'unité note le chemin
    absolu, et le service doit s'en servir. Le chemin se lit À L'APPEL : figé à
    l'import, il ignorerait l'environnement que les tests posent.
    """
    installe = fake_sops.installer()
    ancien_path = os.environ.get("PATH", "")
    os.environ.pop("OBSIA_UI_SOPS", None)
    try:
        fake_sops.poser(installe)
        module_secrets.oublier()

        # Le faux sops, nommé par son chemin, et un PATH qui ne le voit pas.
        os.environ["OBSIA_UI_SOPS"] = os.path.join(installe.bacs, "sops")
        os.environ["PATH"] = "/nonexistent"
        verifier("le service voit sops par OBSIA_UI_SOPS",
                 module_secrets.sops_present(), module_secrets.sops())
        try:
            module_secrets.enregistrer({"aaaa": "cle-sous-systemd-0013"})
            refuse = ""
        except module_secrets.SecretsIndisponibles as exc:
            refuse = str(exc)
        verifier("la saisie aboutit sous un PATH minimal", not refuse, refuse)
        verifier("la clé est chiffrée dans le fichier",
                 module_secrets.cles().get("aaaa") == "cle-sous-systemd-0013",
                 refuse)
        verifier("le journal ne porte pas la valeur",
                 "cle-sous-systemd-0013" not in contenu(installe.journal),
                 contenu(installe.journal))

        # Un chemin noté qui ne répond plus ne vaut pas mieux que rien : refus dit.
        os.environ["OBSIA_UI_SOPS"] = os.path.join(installe.dossier, "parti", "sops")
        verifier("un OBSIA_UI_SOPS périmé n'est pas tenu pour présent",
                 not module_secrets.sops_present(), module_secrets.sops())
        try:
            module_secrets.enregistrer({"aaaa": "cle-sous-systemd-0013"})
            refuse = ""
        except module_secrets.SecretsIndisponibles as exc:
            refuse = str(exc)
        verifier("un OBSIA_UI_SOPS périmé fait refuser la saisie",
                 "sops" in refuse and "cle-sous-systemd-0013" not in refuse, refuse)

        # Et s'il redevient joignable, la saisie repart : le chemin est lu à l'appel.
        os.environ["OBSIA_UI_SOPS"] = os.path.join(installe.bacs, "sops")
        verifier("le chemin est relu à chaque appel", module_secrets.sops_present(),
                 module_secrets.sops())
    finally:
        os.environ["PATH"] = ancien_path
        os.environ.pop("OBSIA_UI_SOPS", None)
        fake_sops.retirer()
        shutil.rmtree(installe.dossier, ignore_errors=True)


def tester_un_chiffrement_rate_ne_touche_a_rien():
    installe = fake_sops.installer()
    try:
        fake_sops.poser(installe)
        module_secrets.oublier()
        module_secrets.enregistrer({"aaaa": "premiere-cle-0000004"})
        avant = contenu(installe.fichier)

        os.environ["OBSIA_FAUX_SOPS_ECHEC"] = "1"
        try:
            module_secrets.enregistrer({"aaaa": "deuxieme-cle-0000005"})
            refuse = ""
        except module_secrets.SecretsIndisponibles as exc:
            refuse = str(exc)
        finally:
            os.environ.pop("OBSIA_FAUX_SOPS_ECHEC", None)
        verifier("un échec de sops est dit", "n'a pas voulu chiffrer" in refuse, refuse)
        verifier("l'ancien fichier reste intact", contenu(installe.fichier) == avant)
        verifier("aucun temporaire ne reste",
                 sorted(os.listdir(installe.config)) == [".sops.yaml",
                                                         "obsia-ui.secrets.enc.yaml"],
                 os.listdir(installe.config))
        verifier("le service ne connaît pas la clé refusée",
                 "deuxieme-cle-0000005" not in module_secrets.cles().values(),
                 module_secrets.cles())
    finally:
        fake_sops.retirer()
        shutil.rmtree(installe.dossier, ignore_errors=True)


def tester_le_registre_ne_garde_pas_la_cle():
    """`fournisseurs.json` ne porte plus la clé ; le refus remonte tel quel."""
    installe = fake_sops.installer()
    donnees = tempfile.mkdtemp(prefix="obsia-secrets-registre-")
    registre = module_fournisseurs.Registre(donnees)
    try:
        fake_sops.poser(installe)
        module_secrets.oublier()
        cree = registre.enregistrer("Mistral", "https://api.mistral.ai/v1",
                                    "sk-mistral-000000000006")
        json_ecrit = contenu(os.path.join(donnees, module_fournisseurs.FICHIER))
        verifier("le registre ne range pas la clé",
                 "sk-mistral-000000000006" not in json_ecrit, json_ecrit)
        verifier("le fichier de service la range",
                 "sk-mistral-000000000006" not in contenu(installe.fichier)
                 and cree["id"] in module_secrets.cles(), module_secrets.cles())
        verifier("la clé est retrouvée pour la connexion",
                 registre.cles_connues().get(cree["id"]) == "sk-mistral-000000000006")
        verifier("la réponse ne dit qu'une empreinte",
                 registre.public(cree).get("cle", {}).get("empreinte")
                 == module_secrets.empreinte("sk-mistral-000000000006"),
                 registre.public(cree).get("cle"))

        os.environ.pop("OBSIA_FICHIER_DE_SERVICE")
        try:
            registre.enregistrer("Autre", "https://api.example.test/v1",
                                 "sk-autre-000000000007")
            refuse = ""
        except module_secrets.SecretsIndisponibles as exc:
            refuse = str(exc)
        verifier("sans témoin, le registre refuse d'enregistrer", bool(refuse), refuse)
        verifier("aucun fournisseur n'a été ajouté malgré le refus",
                 len(registre.lister()) == 1, registre.lister())

        fake_sops.poser(installe)
        registre.effacer_cle(cree["id"])
        verifier("effacer la clé la retire du fichier de service",
                 cree["id"] not in module_secrets.cles(), module_secrets.cles())
    finally:
        fake_sops.retirer()
        shutil.rmtree(installe.dossier, ignore_errors=True)
        shutil.rmtree(donnees, ignore_errors=True)


def tester_le_temoin_nominatif():
    """Le témoin porte le nom du service, et il est comparé.

    Cas réel : une unité qui injecte le fichier d'un autre service. Le fichier
    serait réécrit avec les clés du voisin dedans ; le refus le dit — le nom du
    service n'est pas un secret, mais aucune valeur ne sort.
    """
    installe = fake_sops.installer()
    try:
        fake_sops.poser(installe)
        module_secrets.oublier()
        module_secrets.enregistrer({"aaaa": "cle-du-service-0008"})

        ecrit = fake_sops.lire(installe.fichier)
        verifier("le témoin écrit porte le nom du service",
                 ecrit.get(module_secrets.TEMOIN) == "obsia-ui", ecrit)

        os.environ[module_secrets.TEMOIN] = "autre-service-voisin"
        module_secrets.oublier()
        try:
            module_secrets.enregistrer({"bbbb": "cle-refusee-0000009"})
            refuse = ""
        except module_secrets.SecretsIndisponibles as exc:
            refuse = str(exc)
        verifier("le témoin d'un autre service est refusé", bool(refuse), refuse)
        verifier("le refus nomme le service reçu et le service attendu",
                 "autre-service-voisin" in refuse and "obsia-ui" in refuse, refuse)
        verifier("le refus ne recopie pas la valeur", "cle-refusee-0000009" not in refuse, refuse)
        verifier("le fichier du service n'a pas bougé",
                 fake_sops.lire(installe.fichier).get(module_secrets.TEMOIN) == "obsia-ui"
                 and "bbbb" not in module_secrets.cles(), module_secrets.cles())
    finally:
        fake_sops.retirer()
        shutil.rmtree(installe.dossier, ignore_errors=True)


def tester_la_migration_des_cles_en_clair():
    """Un registre d'avant la règle §4 garde ses clés en clair : au démarrage,
    elles passent dans le fichier de service, disparaissent du JSON, et le
    journal le dit sans nommer ni la clé ni le fournisseur."""
    installe = fake_sops.installer()
    donnees = tempfile.mkdtemp(prefix="obsia-secrets-migration-")
    chemin = os.path.join(donnees, module_fournisseurs.FICHIER)
    try:
        with open(chemin, "w", encoding="utf-8") as f:
            json.dump({"fournisseurs": [
                {"id": "aaaa1111bbbb", "nom": "Ancien", "adresse": "https://api.example.test/v1",
                 "cle": "ancienne-cle-en-clair-0010"}]}, f)
        os.chmod(chemin, 0o600)
        registre = module_fournisseurs.Registre(donnees)

        fake_sops.retirer()
        module_secrets.oublier()
        ligne = registre.migrer()
        verifier("sans fichier de service, la migration ne touche à rien", ligne == "", ligne)
        verifier("la clé encore en clair n'est pas dite rangée",
                 registre.lister()[0]["cle"]["source"] == "clair-a-migrer",
                 registre.lister()[0]["cle"])
        verifier("elle reste lisible pour la connexion",
                 registre.cles_connues().get("aaaa1111bbbb") == "ancienne-cle-en-clair-0010")

        fake_sops.poser(installe)
        module_secrets.oublier()
        ligne = registre.migrer()
        verifier("au démarrage, la migration reprend la clé", "1 clé" in ligne, ligne)
        verifier("elle ne dit aucune valeur", "ancienne-cle-en-clair-0010" not in ligne, ligne)
        verifier("elle ne nomme pas le fournisseur", "Ancien" not in ligne, ligne)
        verifier("la clé quitte le JSON", "ancienne-cle-en-clair-0010" not in contenu(chemin))
        verifier("elle est dans le fichier de service",
                 module_secrets.cles().get("aaaa1111bbbb") == "ancienne-cle-en-clair-0010")
        verifier("le registre la dit désormais rangée",
                 registre.lister()[0]["cle"]["source"] == "fichier",
                 registre.lister()[0]["cle"])
        verifier("une seconde fois, il n'y a plus rien à reprendre", registre.migrer() == "")
    finally:
        fake_sops.retirer()
        shutil.rmtree(installe.dossier, ignore_errors=True)
        shutil.rmtree(donnees, ignore_errors=True)


def tester_la_migration_au_demarrage():
    """Le service reprend les clés en clair **en démarrant**, et son journal le
    dit — sans nom ni valeur. C'est le câblage, pas seulement la méthode."""
    installe = fake_sops.installer()
    coffre = tempfile.mkdtemp(prefix="obsia-secrets-coffre-")
    donnees = tempfile.mkdtemp(prefix="obsia-secrets-demarrage-")
    os.makedirs(os.path.join(coffre, "OBSIA", "IA", "agents"), exist_ok=True)
    with open(os.path.join(coffre, "OBSIA", "IA", "agents", "assistant.md"), "w", encoding="utf-8") as f:
        f.write("---\nname: assistant\ndescription: un agent\nread_only: true\n---\n\nBonjour.\n")
    chemin = os.path.join(donnees, module_fournisseurs.FICHIER)
    with open(chemin, "w", encoding="utf-8") as f:
        json.dump({"fournisseurs": [
            {"id": "cccc2222dddd", "nom": "Ancien", "adresse": "https://api.example.test/v1",
             "cle": "cle-en-clair-avant-0011"}]}, f)
    os.chmod(chemin, 0o600)
    avant = {nom: os.environ.get(nom) for nom in (
        "OBSIA_UI_TOKEN", "OBSIA_VAULT_PATH", "OBSIA_UI_HOST", "OBSIA_UI_PORT", "OBSIA_UI_DATA")}
    try:
        fake_sops.poser(installe)
        module_secrets.oublier()
        os.environ.update({"OBSIA_UI_TOKEN": "j", "OBSIA_VAULT_PATH": coffre,
                           "OBSIA_UI_HOST": "127.0.0.1", "OBSIA_UI_PORT": "0",
                           "OBSIA_UI_DATA": donnees})
        from obsia_ui import config as module_config, server as module_serveur

        journal = io.StringIO()
        with contextlib.redirect_stderr(journal):
            srv = module_serveur.construire_serveur(module_config.charger())
        srv.server_close()

        dit = journal.getvalue()
        verifier("le démarrage reprend la clé restée en clair",
                 "1 clé(s) de fournisseur" in dit, dit.strip()[-300:])
        verifier("le journal ne dit ni la valeur ni le nom du fournisseur",
                 "cle-en-clair-avant-0011" not in dit and "Ancien" not in dit,
                 dit.strip()[-300:])
        verifier("la clé quitte le JSON", "cle-en-clair-avant-0011" not in contenu(chemin))
        verifier("elle est dans le fichier de service",
                 module_secrets.cles().get("cccc2222dddd") == "cle-en-clair-avant-0011",
                 module_secrets.cles())
    finally:
        for nom, valeur in avant.items():
            if valeur is None:
                os.environ.pop(nom, None)
            else:
                os.environ[nom] = valeur
        fake_sops.retirer()
        shutil.rmtree(installe.dossier, ignore_errors=True)
        shutil.rmtree(coffre, ignore_errors=True)
        shutil.rmtree(donnees, ignore_errors=True)


def tester_une_ecriture_ratee_ne_bloque_pas_le_demarrage():
    """La clé est chiffrée, puis l'effacement du JSON échoue (disque plein,
    dossier en lecture seule) : le service doit démarrer quand même.

    Rien n'est perdu : la clé est dans le fichier de service, le JSON la porte
    encore, et le démarrage suivant reprend la migration. Une exception ici
    ferait d'un disque plein une panne de démarrage.
    """
    installe = fake_sops.installer()
    donnees = tempfile.mkdtemp(prefix="obsia-secrets-oserror-")
    chemin = os.path.join(donnees, module_fournisseurs.FICHIER)
    try:
        with open(chemin, "w", encoding="utf-8") as f:
            json.dump({"fournisseurs": [
                {"id": "eeee3333ffff", "nom": "Ancien", "adresse": "https://api.example.test/v1",
                 "cle": "cle-en-clair-avant-0012"}]}, f)
        os.chmod(chemin, 0o600)
        fake_sops.poser(installe)
        module_secrets.oublier()
        registre = module_fournisseurs.Registre(donnees)

        def ecriture_ratee(_fournisseurs):
            raise OSError(28, "No space left on device")

        registre._ecrire = ecriture_ratee
        try:
            ligne = registre.migrer()
            remontee = ""
        except OSError as exc:
            ligne, remontee = "", type(exc).__name__
        verifier("une écriture ratée ne remonte pas du démarrage", remontee == "", remontee)
        verifier("elle ne dit rien au journal, faute d'avoir abouti", ligne == "", ligne)
        verifier("la clé est tout de même chiffrée",
                 module_secrets.cles().get("eeee3333ffff") == "cle-en-clair-avant-0012",
                 module_secrets.cles())
        verifier("le JSON la porte encore, pour la reprise au prochain démarrage",
                 "cle-en-clair-avant-0012" in contenu(chemin))
    finally:
        fake_sops.retirer()
        shutil.rmtree(installe.dossier, ignore_errors=True)
        shutil.rmtree(donnees, ignore_errors=True)


def main():
    tester_le_fichier_de_service()
    tester_les_refus()
    tester_les_noms_que_le_panneau_ne_gere_pas()
    tester_le_sops_de_l_unite()
    tester_le_temoin_nominatif()
    tester_la_migration_des_cles_en_clair()
    tester_la_migration_au_demarrage()
    tester_une_ecriture_ratee_ne_bloque_pas_le_demarrage()
    tester_un_chiffrement_rate_ne_touche_a_rien()
    tester_le_registre_ne_garde_pas_la_cle()
    if ECHECS:
        print(f"{len(ECHECS)} échec(s)")
        return 1
    print("Tout est vert.")
    return 0


if __name__ == "__main__":
    main()
    sys.exit(1 if ECHECS else 0)
