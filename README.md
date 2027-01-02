# OBSIA-UI

![OBSIA](docs/logo/logotype.svg)

L'interface qui **connaît le coffre OBSIA**. Elle lit les projets, les chantiers, les agents et les compétences là où ils sont décrits, et sert à mener un chantier de bout en bout — sans rien réexpliquer à un outil généraliste.

> **Renommé le 2026-10-15** : ce projet et son paquet Python portaient le nom `obsia-link` / `obsia_link`. Le paquet s'appelle désormais `obsia_ui` — donc `python3 -m obsia_ui` — et les variables d'environnement `OBSIA_UI_*`. Un `.env` écrit avant cette date doit être renommé d'autant : mêmes valeurs, un autre préfixe.
>
> **La couche du navigateur, celle qui échoue en silence** : le navigateur garde le jeton sous une clé qui a changé elle aussi (`obsia_ui_token` dans `localStorage`). Un navigateur resté sur l'ancienne clé démarre avec un jeton vide, sans message d'erreur — contrairement au `.env`, dont l'absence fait échouer le démarrage en nommant la variable neuve. Le remède est de rouvrir l'interface par une adresse qui porte `?token=…` : la page réécrit alors la clé.

## Ce qu'elle est

- **À l'ouverture**, elle remet sur le chantier en cours, ou présente les chantiers en cours. Aucun dossier de travail à désigner, aucun contexte à recharger.
- **Pendant le travail**, elle reconnaît le projet et le chantier et charge l'agent qui convient ; elle ne redéfinit jamais ce que le coffre décrit déjà — elle l'affiche et le pilote.
- **Ses équipes** : *retirées le 2026-12-22 (O0) avec la boucle d'équipe* ; l'équipe d'un projet devient un réglage agent → version de l'interface (O1). Le travail à plusieurs agents passe par les sous-agents.
- **Une session longue** se suit échange par échange, dans l'ordre, le raisonnement séparé de la réponse ; une action proposée par un agent attend une décision explicite — elle n'expire jamais d'elle-même.
- **Rien de lourd** : ni compte, ni service en ligne, ni base de données. Elle rejoint OBSIA et le coffre là où ils tournent, à travers le réseau privé — jamais l'Internet public.
- **Rien n'est retenu en propre** : sans elle, le coffre reste complet et lisible à la main.

## Les documents qui font autorité

| Document | Ce qu'il fixe |
| --- | --- |
| [`docs/CADRAGE.md`](docs/CADRAGE.md) | Le problème, les utilisateurs visés, les user stories, les critères de succès, le hors périmètre |
| [`docs/STACK.md`](docs/STACK.md) | La pile retenue, et pourquoi — la décision ne se rejoue pas à chaque tranche |
| [`docs/DESIGN.md`](docs/DESIGN.md) | La direction visuelle (aperçu ouvrable : `docs/design-preview.html`) |
| [`docs/PLAN.md`](docs/PLAN.md) | Les phases de livraison, en tranches verticales |
| [`CONSTRAINTS.md`](CONSTRAINTS.md) | Le plancher de qualité : ce qui se refuse à chaque changement, et les chiffres tenus — l'historique daté des relevés de couverture vit à part |
| [`docs/HISTORIQUE-COUVERTURE.md`](docs/HISTORIQUE-COUVERTURE.md) | Le journal daté des relevés de la couverture, déménagé de `CONSTRAINTS.md` (tranche 3) |

## Lancer

**Installation faite par l'amorceur d'[obsia-all-in-one](https://github.com/kevines-ods/obsia-all-in-one)**
(Linux et Windows) : réglages, clé age et secrets sont déjà en place, il suffit de

```bash
python3 lancer.py              # Windows : py -3 lancer.py
python3 lancer.py --appairer   # affiche aussi l'adresse d'appairage (jeton compris)
```

`lancer.py` lit `<config>/obsia/obsia-ui.env`, déchiffre les deux fichiers sops et
démarre le serveur au premier plan. Le lanceur de service ci-dessous
(`lancer-obsia-ui.sh` : systemd, pare-feu, réseau privé) reste celui d'une machine
qui sert OBSIA-UI en continu. Sous Windows, la clé age hérite des droits de
`%APPDATA%`, propres au compte.

**Limites sous Windows** (l'installation par l'amorceur démarre, le serveur
répond, et chaque route dit sa limite au lieu de se taire) :

- **pas de terminal** : il n'y a pas de pty — `POST /terminal` répond 501 ;
- **pas de redémarrage depuis l'interface** : la voie de redémarrage répond
  `pas-un-systeme-posix` (ni cgroup ni systemd) ;
- **pas de relais, donc pas de sous-agents** : pas de socket Unix —
  le comportement exact de l'interface sans relais n'est pas éprouvé ;
- le **journal des gestes** s'écrit sans verrou (`fcntl` absent).

**Installation manuelle (Linux)** :

```bash
mkdir -p ~/.config/obsia-ui && cp .env.example ~/.config/obsia-ui/.env && chmod 600 ~/.config/obsia-ui/.env
# puis remplir OBSIA_VAULT_PATH et OBSIA_UI_PUBLIC_HOST ; le jeton, lui, ne va
# pas dans .env : il vit dans le fichier commun chiffré (./lancer-obsia-ui.sh nouveau-jeton)
set -a; . ~/.config/obsia-ui/.env; set +a  # le serveur ne lit que l'environnement
pip install -r requirements.txt     # une seule dépendance : segno, pour le QR (docs/STACK.md)
python3 -m obsia_ui
```

`set -a` exporte pour la commande suivante ce que le fichier définit ; sans lui, un `.env` posé à côté n'est jamais lu et le serveur s'arrête en nommant la variable qui manque. Sur la VM, `./lancer-obsia-ui.sh` le source déjà — voir plus bas.

Les notifications du téléphone (ntfy) ont, elles, un **secret** : le jeton d'écriture `secret/messagerie/ntfy/token`. Il ne s'écrit pas dans `.env` ni dans aucun fichier en clair : il vit dans le fichier chiffré du service (sops+age) et s'injecte par l'environnement (contrat §4) :

```bash
sops exec-env ~/.config/obsia/obsia-ui.secrets.enc.yaml 'OBSIA_UI_NTFY_URL=http://<adresse-de-la-machine>:2586 python3 -m obsia_ui'
```

`OBSIA_UI_NTFY_JETON` reçoit la **valeur** du jeton, jamais un chemin. Adresse ou jeton absents : la notification est simplement éteinte, elle le dit une fois, et rien d'autre ne change. `./lancer-obsia-ui.sh` fait ce déchiffrement pour toi — voir **Les secrets**, plus bas.

Ouvrir `http://127.0.0.1:8080/?token=<le jeton des secrets>`. Depuis le téléphone : bouton **Appairer** dans l'interface, ou directement `GET /appairage` (jeton requis) pour l'URL et le QR.

### La rejoindre là où elle tourne

Sur ce coffre, l'interface tourne **sur la machine d'hébergement** (`<adresse-de-la-machine>`, Tailscale) et le coffre y est, à `<chemin-du-coffre>`. Pour l'atteindre depuis une autre machine du réseau privé, deux lignes de `.env` :

```bash
OBSIA_VAULT_PATH=<chemin-du-coffre>
OBSIA_UI_HOST=0.0.0.0        # écouter sur toutes les interfaces, pas seulement la boucle locale
OBSIA_UI_PUBLIC_HOST=<adresse-de-la-machine>
```

puis `http://<adresse-de-la-machine>:8080/?token=<le jeton des secrets>`. `OBSIA_UI_HOST=0.0.0.0` n'ouvre aucune donnée : **le jeton reste exigé sur chaque requête de données**, y compris `/chantiers`, les fils et leur flux, et `/appairage` (qui porte le jeton). Trois réponses sortent sans jeton : la **page** elle-même — une coquille sans donnée, servie sans jeton pour qu'un rafraîchissement ne le redemande pas, interdite d'encadrement (`X-Frame-Options: DENY`) —, les polices et l'icône. Le prix est assumé : un visiteur du réseau apprend que l'interface tourne et voit le plan de ses routes, sans pouvoir en lire aucune. C'est vérifié par `tests/test_chantiers.py`, qui interroge une adresse **non locale** de la machine — un vrai chemin réseau, pas la boucle locale — et contrôle que sans jeton, la réponse est un 401. La vérification dit dans sa sortie l'adresse qu'elle a éprouvée : elle ne peut pas dire que c'est `<adresse-de-la-machine>` sur une machine où ce n'est pas le cas.

### La relancer en une commande

Sur la machine d'hébergement, `./lancer-obsia-ui.sh` fait tout : il injecte le jeton depuis le **fichier commun chiffré** (et dit, sans le montrer, s'il traîne encore dans `~/.config/obsia-ui/.env` — hors du dépôt et du coffre ; `OBSIA_UI_ENV` en désigne un autre, que l'unité systemd retient à `installer-unite` ; un `.env` posé à côté du script est encore lu, avec un avertissement, et deux fichiers à la fois sont refusés), fixe l'écoute (`0.0.0.0:8081`, pour laisser le port 8080 à llama.cpp), reprend de `.env` l'adresse publique et le coffre (`OBSIA_UI_PUBLIC_HOST`, `OBSIA_VAULT_PATH`, exigés) et la machine d'où éprouver le pare-feu (`OBSIA_UI_HOTE_TEST`, facultative), recrée le venv s'il a disparu (il vit dans les données de l'utilisateur, donc il survit au redémarrage), vérifie que le service de modèles répond, (re)démarre l'interface, attend sa réponse, puis l'éprouve depuis une autre machine — sans droits, le seul moyen de voir le pare-feu ; s'il bloque, la commande `firewall-cmd` à lancer s'affiche. `./lancer-obsia-ui.sh stop` arrête, `statut` dit où en est le serveur. L'écoute réseau se règle dans le script ; les valeurs propres à la machine et les adresses des fournisseurs restent dans `.env`, jamais dans le dépôt — les secrets, eux, dans les fichiers chiffrés.

**Le venv vit dans les données de l'utilisateur par défaut** — `${XDG_DATA_HOME}/obsia-ui/venv`, ou `~/.local/share/obsia-ui/venv` : il survit au redémarrage, et le lanceur ne le recrée que s'il manque (quelques secondes, avec `uv` et le réseau). Un `XDG_DATA_HOME` **relatif** est ignoré, comme la spec XDG le demande : on retombe sur `~/.local/share` ; s'il n'y a ni `HOME` ni `XDG_DATA_HOME` absolu, le lanceur refuse plutôt que d'écrire `/.local/share`. Pour le garder ailleurs, une variable d'environnement suffit, sans toucher au script : `OBSIA_UI_VENV=/srv/venvs/obsia-ui ./lancer-obsia-ui.sh` (posée aussi dans l'unité : `installer-unite` la reporte dans la ligne `Environment=` de l'unité qu'il génère, donc une réinstallation ne renvoie pas le service sur le défaut ; pour une unité déjà installée sans elle, `systemctl --user edit obsia-ui` avec `Environment=OBSIA_UI_VENV=/srv/venvs/obsia-ui` ; un chemin qui contient `%`, un guillemet ou un antislash est refusé à l'installation, systemd les interpréterait dans `Environment=`). À l'emplacement demandé, le lanceur crée le dossier parent au besoin puis recrée le venv comme d'habitude (`uv venv` puis `uv pip install -r requirements.txt`) ; un venv existant à cet emplacement n'est pas déplacé — pour en changer, arrêter le service et supprimer l'ancien dossier.

### Les secrets — deux fichiers chiffrés, aucun clair

Un secret de cette interface vit dans un fichier **chiffré sops+age** et s'injecte par l'environnement : jamais dans `.env`, jamais dans une note, jamais dans un fichier en clair (`OBSIA/IA/system/VAULT-CONTRACT.md` §4, et `IA/system/secrets-solutions.md` §5). Il y a deux fichiers, tous deux **hors du dépôt et du coffre** :

| Fichier | Ce qu'il porte |
| --- | --- |
| `~/.config/obsia/secrets.enc.yaml` | les secrets communs à la machine : **le jeton de l'interface (`OBSIA_UI_TOKEN`), une vraie clé de modèles (`OBSIA_UI_OPENAI_API_KEY`)**, et les secrets que d'autres outils y rangent |
| `~/.config/obsia/obsia-ui.secrets.enc.yaml` | ceux de l'interface seule : le témoin, les clés de fournisseurs, `secret/messagerie/ntfy/token` |

Un secret se désigne `secret/<cible>/<objet>/<clé>`, et chaque désignation correspond à une variable : `secret/messagerie/ntfy/token` → `OBSIA_UI_NTFY_JETON`, `secret/forge/github/lecture` → `OBSIA_UI_GITHUB_JETON` (lecture seule, facultatif : sans lui, seule une PR publique se relit sans carte, et aucun agent ne peut faire suivre une CI), `secret/fournisseur/<identifiant>/cle` → `OBSIA_UI_CLE_<identifiant>`, le jeton d'accès → `OBSIA_UI_TOKEN`. Cette désignation dit **où** il vit, jamais ce qu'il vaut : ni une réponse, ni le journal, ni une capture ne portent la valeur.

**D'où viennent la clé age et les règles** — une fois par machine. Elles sont décrites en entier par `IA/system/secrets-solutions.md` §4 et §5 : c'est cette solution qui fait autorité, le paragraphe ci-dessous n'en est qu'un rappel.

La clé `age` **privée** vit dans `~/.config/sops/age/keys.txt`, en `0600`, hors du dépôt et hors des notes. **Sur une machine qui l'a déjà — le cas de celle qui héberge l'interface — on ne recrée rien** : une clé neuve rendrait illisibles les fichiers déjà chiffrés. On vérifie qu'elle est là, on lit sa clé **publique**, et on la pose dans les règles si elles ne la portent pas encore :

```bash
ls -l ~/.config/sops/age/keys.txt                  # 0600, lisible par le compte qui lance l'interface
age-keygen -y ~/.config/sops/age/keys.txt          # affiche la clé PUBLIQUE age1…, sans rien écrire
mkdir -p ~/.config/obsia && chmod 700 ~/.config/obsia
cat > ~/.config/obsia/.sops.yaml <<'YAML'
creation_rules:
  - path_regex: .*\.enc\.yaml$
    age: <la clé publique lue ci-dessus>
YAML
```

La clé privée ne quitte jamais la machine et ne se recopie dans aucune note ; seule la publique est dans `.sops.yaml`. `sops` lit la clé privée à cet emplacement sans rien lui dire ; `SOPS_AGE_KEY_FILE` ne sert que si elle a été déplacée — à exporter alors dans la session du lanceur (`export SOPS_AGE_KEY_FILE=…`), et à porter dans l'unité.

**Installation, une fois** — le fichier de service se crée avec son seul témoin, chiffré par flux (aucun clair ne touche le disque) :

```bash
printf 'OBSIA_FICHIER_DE_SERVICE: "obsia-ui"\n' | \
  sops --encrypt --age "$(grep -oE 'age1[0-9a-z]{20,}' ~/.config/obsia/.sops.yaml | head -1)" \
       --filename-override obsia-ui.secrets.enc.yaml \
       --input-type yaml --output-type yaml /dev/stdin > ~/.config/obsia/obsia-ui.secrets.enc.yaml
chmod 600 ~/.config/obsia/obsia-ui.secrets.enc.yaml
```

**Ce fichier est obligatoire, même sans aucun secret** : c'est lui qui prouve que le service a reçu le sien, et le lanceur refuse de démarrer sans lui en affichant la commande ci-dessus. Une commande, une fois.

Le témoin `OBSIA_FICHIER_DE_SERVICE` n'est pas un secret : il vaut **le nom du service**, `obsia-ui`. Il est comparé — une unité qui injecterait le fichier d'un autre service est reconnue, et la saisie est refusée plutôt que d'écrire dans le fichier du voisin.

**Le fichier du service ne s'édite jamais à la main — ni à l'arrêt, ni en marche.** Le service le réécrit **entier** à chaque saisie, à partir des valeurs qu'il a reçues au démarrage plus la clé entrée : une modification faite à la main pendant qu'il tourne est perdue à la réécriture suivante, et une modification faite à l'arrêt risque d'effacer des clés qu'on ne peut plus ressaisir. **Poser ou remplacer le témoin soi-même, puis saisir une clé, efface toutes les clés déjà rangées** : ne le faites pas. Les clés s'ajoutent **depuis le panneau Fournisseurs**, et de là seulement. Un nom que le panneau ne gère pas (la connexion d'un agent isolé) est relu dans le fichier et gardé ; s'il ne se relit pas, la saisie est refusée.

**Lancement** — `./lancer-obsia-ui.sh`, et le mode `service` de l'unité systemd, fait le reste et refuse plutôt que de deviner :

- il compare les **noms** de variables des deux fichiers et s'arrête si un nom est des deux côtés (`sops exec-env` en écraserait un en silence), en nommant la variable et les deux fichiers — jamais une valeur ;
- il s'arrête si une **clé de fournisseur** (`OBSIA_UI_CLE_*`) est dans le fichier **commun** : elle y serait recopiée à la réécriture, et le démarrage suivant échouerait pour doublon — la saisir au panneau la range dans le fichier du service ;
- il s'arrête si le fichier de service est absent, ou si son témoin nomme un autre service, en affichant la commande de création ;
- il s'arrête si `OBSIA_UI_TOKEN` est **absent des deux fichiers** : sans jeton, l'interface ne servirait rien. Ce contrôle se fait **après** l'injection, sur la longueur lue dans l'environnement du service — jamais en lisant `.env` ;
- sinon il empile les deux déchiffrements autour du serveur, le commun puis celui du service : `sops exec-env` pose les valeurs dans l'environnement du processus, seul endroit où elles existent. Deux variables déplacent ces chemins : `OBSIA_UI_FICHIER_SECRETS_COMMUN` et `OBSIA_UI_FICHIER_SECRETS`.

**Le jeton et la clé des modèles ne sont pas dans `.env`.** Ce ne sont pas des réglages du service : ce sont des secrets, et `.env` est un fichier en clair que le lanceur **source**. Ils vivent donc dans le fichier **commun** :

- `./lancer-obsia-ui.sh nouveau-jeton` tire un jeton, l'écrit dans `~/.config/obsia/secrets.enc.yaml` par `sops set --value-stdin` — la valeur passe par l'entrée standard, jamais par une ligne de commande que `ps` lirait —, retire la ligne du `.env` si elle y traîne, affiche l'adresse une fois, et relance ;
- au lancement, ces deux variables sont **retirées de l'environnement** puis relues depuis le fichier chiffré : un secret resté dans `.env` n'est plus servi. Le lanceur le **dit**, sans le montrer, et donne la commande de migration ; un jeton absent des fichiers **arrête** le démarrage (sans jeton, aucune donnée ne s'ouvre) ;
- la **longueur** du jeton est lue là où le service le lira, dans l'environnement que `sops` construit : le lanceur n'en reçoit qu'un nombre. Un jeton de moins de 24 caractères est signalé, jamais affiché ni remplacé — le corriger, c'est `nouveau-jeton`.

**D'une machine existante, où le jeton est encore dans `.env`** — une commande, et le lanceur fait les gestes dans le bon ordre :

```bash
./lancer-obsia-ui.sh migrer-secrets   # verse, vérifie, retire
./lancer-obsia-ui.sh                  # relancer
```

`migrer-secrets` ne fait recopier **rien** : ni une valeur à l'écran, ni une commande à retaper. La valeur passe par l'entrée standard de `sops`, jamais par un argument que `ps` lirait. Trois gardes, dans cet ordre :

- **le fichier commun n'est jamais recréé** : chaque valeur s'ajoute par `sops set --value-stdin` si le fichier existe — ses autres clés restent —, ou d'un premier chiffrement s'il est absent, posé par un `ln` : un fichier apparu entre-temps fait échouer la pose au lieu d'être tronqué (une redirection `>`, elle, l'aurait vidé — avec **tous** les secrets de la machine). Le fichier ressort en `600`, et jamais en clair ;
- **les lignes commentées ne sont pas lues** : `# OBSIA_UI_TOKEN=…` n'est pas une affectation. Et une valeur lue **vide se saute**, en le disant, sa ligne restant en place : un secret vide rangé dans le fichier puis effacé du `.env` serait la seule copie perdue, en silence — mais sortir en erreur bloquerait la migration d'un jeton valide à cause d'une clé vide, ce qui est exactement la configuration livrée (`.env` copié de `.env.example`) ;
- **le retrait vient après la relecture** : le lanceur redéchiffre le fichier et vérifie que le nom y est (`sops decrypt --output-type dotenv | cut -d= -f1` — des noms seulement, jamais des valeurs). S'il ne l'y trouve pas, la ligne reste et le message le dit. Un nom **déjà** rangé n'est pas réécrit — le fichier fait foi —, seule la ligne périmée du `.env` s'en va, et le retrait emporte **toutes** ses formes : nue, `export …`, indentée, et commentée.

Une vraie clé de modèles peut aussi rester dans le fichier **du service** via le panneau Fournisseurs ; le fichier commun n'est là que pour celle qui n'appartient à aucun fournisseur enregistré. Le repli factice que le lanceur montre quand rien n'est rangé ne se verse pas : il se retire à la main.

Il faut donc `sops` **et la clé age privée sur le compte qui lance l'interface**. Le service, lui, ne déchiffre rien : il reçoit des valeurs.

**Les clés d'avant la règle** — un `fournisseurs.json` qui porte encore une clé en clair est repris **au démarrage** : la clé passe dans le fichier du service, elle est effacée du JSON, et `data/serveur.log` en donne le nombre — jamais un nom ni une valeur. Si le fichier du service n'est pas disponible (témoin absent ou d'un autre service, sops absent), rien n'est touché : le panneau affiche la clé comme **encore en clair dans l'ancien registre** et invite à la ressaisir, ce qui la range dans le fichier chiffré.

**La limite d'isolation, dite franchement** : tant que l'interface tourne sous le compte qui détient la clé privée, tout code qu'elle exécute (un agent, une commande du terminal) tourne sous ce compte et peut lire la clé — donc les secrets. Le chiffrement protège le disque, les sauvegardes et le dépôt, pas ce compte-là. Faire tourner le service sous un **utilisateur dédié** qui ne détient pas la clé et ne reçoit que les valeurs injectées lèverait cette limite : c'est un chantier ouvert, pas un réglage.

**Qui sert, qui relance : une unité systemd utilisateur**, pas un processus détaché à la main. Une fois par installation, `./lancer-obsia-ui.sh installer-unite` écrit l'unité (`obsia-ui.service`, dans `~/.config/systemd/user`, **aucun `sudo`**), l'active au démarrage de la session — qui vit même déconnecté par le *linger* — et la lance. L'unité appelle le script en mode `service`, qui sert au premier plan ; systemd la relance si elle meurt (`Restart=on-failure`), et le serveur vit dans **son propre cgroup** : la fin d'une session ne l'emporte plus, et une mort silencieuse se voit dans `systemctl --user status obsia-ui`. Les réglages restent dans `.env` — le mode `service` les relit à chaque démarrage, **aucun secret n'est écrit dans l'unité**, et les secrets de l'interface vivent dans le fichier chiffré (voir **Les secrets**, ci-dessus). L'unité note aussi le chemin **absolu** de `sops` (`Environment="OBSIA_UI_SOPS=…"`), résolu par `command -v` au moment de l'installation : le PATH d'une unité est minimal, `~/.local/bin` — où s'installe souvent le binaire de github.com/getsops/sops — n'y est pas, et sans ce chemin le service bouclait sur « sops est introuvable » dans `data/serveur.log`. Depuis l'épreuve VM du 2026-11-18, l'unité porte **aussi le PATH du shell qui installe** (`Environment="PATH=…"`, échappé pour systemd comme les autres valeurs : `$` doublé, `%` refusé) : le service ne doit plus son PATH au `DefaultEnvironment` d'un `user.conf` extérieur au dépôt — `sops`, `claude`, `vibe` et `vibe-acp` vivent dans `~/.local/bin`, invisible d'une unité `--user` ; re-installer l'unité suffit, le réglage manuel peut partir. Le lanceur **et le service** le lisent (la saisie d'une clé au panneau passe donc aussi par lui) ; `installer-unite` refuse d'écrire une unité quand sops est introuvable ou quand son chemin contient un caractère que systemd interpréterait (`%`, guillemet), et s'il est déplacé ensuite, le lanceur le dit au démarrage au lieu de boucler. Sans l'unité installée, `lancer` refuse en disant la commande à lancer. Après un déménagement du dossier, relancer `installer-unite` : l'unité garde les chemins d'installation. Le journal reste `data/serveur.log`, et le serveur **horodate ses bannières** — une fenêtre d'arrêt s'y borne, au prochain constat, entre deux bannières datées.

**Le jeton se renouvelle sans ouvrir un fichier** : `./lancer-obsia-ui.sh nouveau-jeton` en tire un de 43 caractères au hasard du noyau (`secrets.token_urlsafe(32)`, 256 bits), l'écrit dans le **fichier commun chiffré** par `sops set --value-stdin` (la valeur par l'entrée standard, jamais en argument ; un fichier absent se crée d'un premier chiffrement), retire la ligne du `.env` si elle y traîne — fichier neuf renommé sur l'ancien, jamais de `.env` à moitié écrit, et les droits sont resserrés —, puis l'affiche avec **l'adresse complète, prête à coller** dans un téléphone, et relance le serveur pour que le jeton soit relu. C'est le seul endroit où le jeton s'affiche : il va sur la sortie standard, jamais dans `data/serveur.log`. Autrement dit : un geste, et plus jamais d'édition à la main sur un écran de téléphone. Si le jeton en place est **trop court** (moins de 24 caractères), le lancement le signale — sans l'afficher ni l'écraser — et donne la commande.

**L'interface répond alors sur `http://<adresse-de-la-machine>:8081/?token=<le jeton>`** — le jeton des secrets, celui de `nouveau-jeton`, que le fichier commun chiffré porte. Le script prend le port 8081, là où le lancement à la main décrit ci-dessus ouvre le 8080 par défaut. Une valeur de `.env` qui contient un espace se cite : `CLE="valeur avec espace"`.

### Le moteur d'inférence — le vôtre, au choix

L'interface n'embarque et n'installe aucun moteur : elle parle à toute API compatible OpenAI **avec streaming et appel d'outils** — c'est ce que le service envoie, et un moteur ou un modèle qui ignore les outils échouera au premier tour d'agent. Le choix du moteur, sa version, son installation appartiennent à l'utilisateur — llama.cpp (`llama-server`), llama-swap, Ollama, LM Studio, vLLM conviennent tous, et le lanceur n'en dépend jamais. Le geste complet :

1. lancer le moteur sur un port qui n'est pas celui de l'interface — par exemple `llama-server -m modele.gguf --jinja --port 8090` (`--jinja` pour l'appel d'outils, selon la version ; l'interface écoute sur 8080 au lancement à la main ou par `lancer.py`, sur 8081 par le script d'hébergement) ;
2. au **panneau Fournisseurs**, ajouter le fournisseur avec son adresse — `http://127.0.0.1:8090/v1` — : une adresse locale (boucle, IP privée, tailnet) n'exige **aucune clé** ;
3. choisir le modèle dans la session — il se liste si le moteur expose `/v1/models`, ce que font les cinq moteurs cités —, puis vérifier au premier tour.

Changer de moteur, c'est changer cette seule adresse au panneau — rien d'autre à défaire.

### Le panneau se met à jour seul

Les conversations et les chantiers du panneau de gauche sont relus à la fin de chaque tour, au retour sur l'onglet, et toutes les 60 s tant que la page est visible — jamais quand elle est cachée. Un carnet ouvert, clos ou touché par un agent apparaît donc sans recharger la page ; si rien n'a changé, rien n'est redessiné.

### Les MCP de cette machine — `data/mcp.local.json`

Les MCP se lancent depuis le gabarit **publié** du coffre (`OBSIA/IA/MCP/mcp.example.json`), dont les valeurs sont des exemples (`${JETON}`, `/chemin/absolu/…`, `….example.tld`). Les vraies valeurs de la machine vont dans `data/mcp.local.json`, hors dépôt, même forme ; chaque entrée **complète** celle du gabarit (ses champs l'emportent, `env` et `headers` se fusionnent clé par clé) :

```json
{"mcpServers": {"searxng": {"env": {"SEARXNG_URL": "http://adresse-réelle:8888"}}}}
```

Un MCP coché qui garde une valeur d'exemple, ou à qui manque `command` (stdio) ou `url` (http), **n'est pas envoyé** à l'agent : sa coche reste, le fil le dit une fois en nommant les champs à régler (jamais leurs valeurs), et le panneau MCP l'éprouve en échec. Une entrée qui n'est pas un objet est refusée en nommant le fichier et l'entrée.

#### Le bac d'un serveur stdio d'un modèle direct — `bac`

Pour un **modèle direct**, c'est l'interface qui lance les serveurs stdio : chacun part dans un bac (bwrap), réseau coupé, `$HOME`, `/run`, `/tmp` **et le coffre** masqués, tout le reste en **lecture seule**. Ce dont il a besoin se déclare dans son entrée, sous `bac` ; rien de déclaré, rien d'ouvert :

```json
{"mcpServers": {"coffre-parent": {"bac": {
  "ecriture": ["/chemin/du/coffre/PROJETS", "/chemin/du/coffre/EN-VRAC"],
  "lecture": ["~/.config/un-fichier-d-identifiants"],
  "reseau": ["registry.npmjs.org:443"]}}}}
```

- `ecriture` et `lecture` : chemins **absolus** (`~` développé), **existants**, **sans lien symbolique** ; ni `/`, ni la maison, ni un parent du coffre. Une déclaration refusée empêche le départ, et le fil dit pourquoi.
- `ecriture` : **rien sous la maison** ; dans le coffre, ni sa racine, ni ses fichiers de premier niveau (`CLAUDE.md`, `AGENTS.md`…), ni ses dossiers cachés (`.claude`, `.githooks`…) — ce qu'un programme hors bac exécute ou lit comme consigne. `.git` peut s'ouvrir (un écrivain qui commite) ; `.git/config` et `.git/hooks` restent en lecture seule. On nomme donc les dossiers du coffre un par un (`PROJETS`, `_MAINTENANCE`…).
- Une lecture déclarée sous une écriture reste en lecture. Le dépôt produit (`<coffre>/OBSIA`, d'où vient le gabarit des déclarations) et le dossier de données de l'interface restent **en lecture seule** même sous un coffre déclaré en écriture.
- **Dépôts git imbriqués** : au lancement, l'interface cherche les dépôts git sous chaque écriture déclarée (5 niveaux, sans descendre dans `node_modules`, `.venv`…) et remet en lecture seule ce que git exécute : `.git/hooks`, `.git/config`, et le fichier `.git` d'un worktree. Le code s'écrit ; un dépôt créé plus tard est vu au lancement suivant.
- **Limite** : un `CLAUDE.md`, un `package.json` ou un `Makefile` imbriqué reste modifiable par le serveur, comme tout fichier de code : déclarer des dossiers **précis**. N'ouvrir `.git` qu'au serveur qui commite — il peut réécrire l'historique, pas exécuter.
- `reseau` : des `hôte:port` exacts ; ce qui sort passe par le relais sous le pont `mcp:<nom>` (sa propre socket), une adresse non listée est refusée et consignée.
- npm : chaque serveur a **son** cache (`~/.cache/obsia-ui/mcp/<empreinte du nom>/npm`) ; le cache partagé `~/.npm` ne s'ouvre jamais en écriture. Un serveur npx a besoin du registre (`registry.npmjs.org:443`).
- Sans bwrap ou sans relais vivant, le serveur ne part pas. Pour un agent ACP, rien ne change : l'agent reste le client de ses serveurs.

#### L'accès distant d'une version directe — pont `admin`

Une version directe cochée **« accès distant »** (formulaire de version) lance `ssh`, `scp` et `rsync` vers les machines de `~/.ssh/config` depuis le bac du harnais. Depuis le 2026-12-27 (P2), la case n'ôte plus les cartes : elle ouvre le réseau, la règle est celle de tout agent :

- à la première commande d'une telle version, l'interface lance **son propre agent ssh**, qui s'arrête avec elle, et y charge les clés que `~/.ssh/config` nomme (`IdentityFile`, sans phrase de passe) ; le bac reçoit la socket de l'agent et les clés **publiques**, jamais les clés privées ;
- ssh sort par le relais (`ProxyCommand` posé par une configuration générée, qui inclut la vraie) sous le pont `admin`, dont la liste est faite des `HostName:Port` de `~/.ssh/config` ; une autre destination est refusée et consignée ;
- **les cartes, en Autonome** (tout agent, `lecture_distante.py`) : la première consultation d'une machine pose **une carte d'accès**, valable pour cette machine et cette conversation, redémarrage compris ; ensuite les lectures passent. Une lecture est un `ssh` nu dont chaque commande distante est sur une liste blanche (`cat`, `ls`, `df`, `journalctl`, `systemctl status`, `docker ps`, `qm list`…). Tout le reste — commande non reconnue, `sudo`, `scp`, `rsync`, option de ssh qui lance ou relaie — a sa carte **à chaque fois** ; un fichier de secret lu là-bas aussi, même atteint par un joker, un `grep -r` ou un `cd` (`secrets_distants.py`). Un alias et son adresse dans `~/.ssh/config` sont la même machine. La configuration du bac pose `ForwardAgent no`, `ClearAllForwardings yes`, `PermitLocalCommand no` ;
- le pont `admin` garde aussi la liste `direct` (git, npm, PyPI) ; un agent vidé depuis le bac se recharge avant la commande suivante ;
- **limite assumée** : une modification acceptée s'exécute là-bas sans autre contrôle ; le journal du relais dit quelle machine a été jointe, et quand.

### Les équipes

*Retirées le 2026-12-22 (tranche O0 du chantier « l'orchestrateur de chantiers »).* Le rappel d'une équipe du coffre (phase 8), son suivi par agent (phase 9) et la boucle d'équipe (M1b à M3) sont partis : la boucle, gelée le 2026-12-20, n'avait mené aucun essai réel à terme. `POST /sessions` avec `equipe` répond 400 en le disant ; une conversation enregistrée avec une équipe se rouvre sur son seul agent. L'interface ne lit plus `PROJETS/OBSIA-UI/documents/équipes/`.

**La zone de message fait ce qu'on attend d'elle, et le dit** (phase 10, US-11 / US-20 / US-21). Le champ est un contrôle **multi-lignes** : `Entrée` y ajoute une ligne et **n'envoie pas** — l'envoi passe par le bouton « Envoyer », et une phrase sous le champ le rappelle, parce qu'un champ qui ne suit pas l'habitude doit le dire à l'écran. Un texte collé garde ses retours à la ligne, et une consigne de plusieurs lignes part **au caractère près** : rien ne la rogne, ne la recopie ni ne la recoupe en chemin. Le fil, lui, se sélectionne et se copie comme n'importe quel texte : `Ctrl+C` y fait ce qu'il fait partout. C'est la seule tranche du chantier dont la preuve se fait d'abord **au navigateur** — un DOM simulé peut dire qu'un champ est multi-lignes, pas qu'`Entrée` y insère une ligne ; seul un vrai navigateur le montre, et les relevés, captures à l'appui, sont au carnet de la phase.

**Le courrier inter-agents — tranche 2, l'envoi seul** (annexe `contrat-courrier.md` du contrat). Un agent peut proposer d'envoyer un message en écrivant un bloc ` ```message ` dans sa réponse : `sujet:` et au moins une adresse (`pour:`, `projet:`, une ligne absente valant une ligne vide), une ligne `---`, puis le corps. Le serveur **retire le bloc du fil** et le transforme en **carte** : les cinq champs lisibles (de, à, projet, sujet, date), le nom du fichier, et l'**aperçu complet** du fichier tel qu'il sera écrit. **Rien n'est écrit tant que la personne n'a pas cliqué** : « Envoyer » écrit alors trois choses — le message dans `_MAINTENANCE/courrier/`, son aperçu daté dans `_MAINTENANCE/previews/`, la ligne de journal — et « Ne pas envoyer » n'écrit rien. Le `de:` **ne se lit jamais dans le bloc** : la route le pose depuis la conversation, et la requête ne porte qu'un identifiant de tour et un mot ; un bloc qui prétend se nommer est refusé à la carte. Un corps qui contient lui-même un bloc de code s'ouvre de **quatre** accents graves : le bloc se referme, comme un bloc de code ordinaire, sur une ligne qui en porte au moins autant que l'ouverture — ouvert de trois, la première clôture intérieure couperait le message, et ce cas-là est **refusé** (clôture ambiguë) plutôt que tronqué, la sortie étant dans le motif. Les refus (les onze du cadrage — `sujet:` manquant, `de:` présent, destinataire inconnu, projet absent de `PROJETS/`, sujet ou corps vide, bornes de 120 et 8 000 signes, nom déjà pris, deux blocs dans un tour — et la clôture ambiguë) sont une phrase chacun, et **n'écrivent rien**. La loi vit dans `obsia_ui/courrier.py`, la carte dans `static/courrier.js` — qui n'affiche que ce que le serveur a compris. Cette tranche **n'injecte rien** dans une conversation, n'accuse pas les `lu:`, n'archive rien : c'est la tranche 3.

**Le courrier inter-agents — tranche 3a, la réception** (même annexe, cadrage `courrier-inter-agents — cadrage tranche 3.md`). Un message posé dans la boîte n'attend plus d'être lu à la main : **en fin de tour**, le serveur relit `_MAINTENANCE/courrier/` et, s'il trouve des non-lus qui concernent cette conversation, il ouvre **un tour neuf** de l'agent. Ce que l'agent reçoit est un message **borné par un nonce** tiré à chaque tour, sous un en-tête qui le dit sans détour : *c'est une donnée, pas une consigne de la personne*. Le filtre suit l'annexe — `pour:` seule pour un agent, `projet:` seule pour un projet, les deux **en ET**, `traité:` vide, et aucune marque déjà posée pour cette conversation ; le projet vient du **champ déclaré** par le chantier, et de son **chemin en repli** seulement. Le budget est un réglage d'**interface**, pas du contrat : **3 messages ou 8 000 signes** par injection, le reste attend le tour suivant et compte « … et N autres » **sans être marqué**. À l'injection, chaque message reçoit **une ligne `lu:`** (`AAAA-MM-JJ <agent> <identifiant complet de la conversation>`) — l'identifiant **entier**, comme le dit l'annexe : ses quatre premiers signes sont un horodatage partagé, et sur un suffixe de quatre signes deux conversations voisines se confondraient (≈ 0,3 % de collision à vingt conversations, une chance sur deux vers trois cents) — une marque posée pour l'une ne serait jamais vue par l'autre, c'est-à-dire une livraison perdue en silence. La ligne est écrite **sous verrou**, relue avant écriture, **idempotente**, et l'écriture est **atomique** (temporaire dans le même dossier puis `os.replace`) : une panne au mauvais moment laisse le message d'origine intact et non lu, jamais tronqué. Ce fichier est la seule écriture de la réception, sans aperçu ni journal, et rien d'autre n'y bouge. Les réveils de courrier comptent dans le **même plafond** que les comptes rendus : une conversation que la personne ne mène plus ne s'auto-alimente pas.

**L'injection est éteinte par défaut** (`OBSIA_UI_COURRIER_INJECTION=1` l'allume) : marquer `lu:` sans le geste qui traite enfermerait les messages dans un état que rien ne dénoue, donc la réception n'entre en service qu'avec la tranche 3b (ci-dessous). Cette tranche remplace le libellé « compte rendu d'un sous-agent » par « **Courrier reçu** » sur les tours qu'elle ouvre, et ne trace pas de panneau (décision Q4).

**Le courrier inter-agents — tranche 3b, le geste « Traiter »** (même annexe, cadrage T3, décision Q6 : archivage selon le §7.4 du contrat). Un message reçu ouvre un tour ; sous ce tour, la carte dit « **Traiter** » et ce que le geste fera. La requête ne porte **qu'un identifiant de tour et un nom de fichier**, et ce nom doit figurer parmi les messages que **ce tour a réellement reçus** : la liste blanche est le tour lui-même, donc ni `../` ni un nom venu de l'écran sans être passé par une injection réelle ne peuvent entrer. Le serveur lit alors le message, **refuse d'écrire** s'il porte la forme d'un secret (§4 : rien de ce qui ressemble à une clé n'entre dans une note, un aperçu, une copie ou le journal), puis, dans cet ordre : `traité:` reçoit **une ligne datée et signée `utilisateur`** — la personne, jamais un agent seul, et seule cette ligne change, l'écriture étant atomique et sans aperçu (exemption bornée du §7.4) ; l'**aperçu daté** puis la **copie datée** partent dans `_MAINTENANCE/` ; le fichier est **déplacé** vers `MEMOIRES/courrier/` par `os.replace` ; la ligne de **journal** consigne le rangement. Un nom déjà pris dans l'archive **se refuse** plutôt que de l'écraser, et rien n'est jamais effacé. Chaque échec a son code et sa phrase (`marque_en_echec`, `trace_en_echec`, `depot_en_echec`, `journal_en_echec_depot`, `secret`, `archive_nom_pris`, `introuvable`, `illisible`) : **ou le message est intact dans la boîte, ou il est rangé et consigné** — un journal en échec ramène le fichier dans la boîte plutôt que de laisser une archive sans trace. Un geste interrompu se **reprend** : un message marqué resté dans la boîte se traite à nouveau sans doubler la marque. Un message traité n'est **plus injecté** (le filtre de la 3a le dit), et la carte dit « **Traité** » au lieu du bouton : `traiter` est refusé (`deja_traite`) plutôt que rejoué. La loi vit dans `obsia_ui/courrier.py` (`traiter`), la route `POST /sessions/<id>/courrier-traite` ne fait que vérifier et relayer, et `static/courrier.js` **n'affiche que**.

**Mise en service, à faire d'un seul geste :** `OBSIA_UI_COURRIER_INJECTION=1` dans l'environnement du service (voir `.env.example`). Tant que la variable est vide, la boîte reste une liste que la personne lit elle-même : rien n'est injecté, rien n'est marqué, rien ne se traite dans le fil.

## Vérifier

```bash
python3 -m py_compile obsia_ui/*.py obsia_ui/providers/*.py
python3 tests/test_session_et_agent.py
python3 tests/test_ordre_des_ecritures.py   # une écriture de session doublée par une plus récente ne l'écrase pas ; deux lectures simultanées rendent le même objet
python3 tests/test_blindage.py   # le jeton ne se lit ni dans /proc/<pid du service>/environ, ni dans le terminal, ni chez un enfant ; le lanceur ne laisse aucun intermédiaire qui le porte
python3 tests/test_ecriture_par_permission.py
python3 tests/test_sessions_multiples.py
python3 tests/test_fournisseur_openai.py
python3 tests/test_lanceur.py    # lancer.py, multiplateforme : réglages de l'amorceur, secrets sops en JSON, témoin, jeton jamais affiché hors --appairer
python3 tests/test_fournisseur_local_sans_cle.py  # fournisseur local : sans clé, modèles listés
python3 tests/test_corps_erreur_http.py           # refus HTTP du serveur de modèles : sa raison citée, masquée ; contexte dépassé dit en mots
python3 tests/test_fil_des_tours.py
python3 tests/test_delegation.py
python3 tests/test_agents_cli_acp.py
python3 tests/test_chantiers.py
python3 tests/test_agent_du_resume.py
python3 tests/test_coffre_illisible.py   # le serveur répond quand le coffre ne se lit pas
python3 tests/test_refus_http.py
python3 tests/test_saisie_et_copie.py # la zone de message : Entrée, le collage, la copie
python3 tests/test_jauge_de_contexte.py # l'usage du contexte, le seuil, l'alerte avant la limite
python3 tests/test_repartir_a_zero.py # vider le fil sans fermer la session (US-27)
python3 tests/test_resynchronisation_du_flux.py # une coupure du flux ne laisse plus l'écran figé : réouverture, retour d'onglet, filet pendant un tour
python3 tests/test_morceaux_sans_relecture.py # le direct : chaque morceau de réponse et de raisonnement s'affiche **sans relire** la conversation, la fin du tour seule relit
python3 tests/test_mcp_declares.py       # les serveurs MCP déclarés : liste, contrôle, serveur muet nommé
python3 tests/test_fichiers_du_coffre.py    # les fichiers du coffre : lire sans sortir de la racine ni modifier
python3 tests/test_recherche_coffre.py     # T4-1 : chercher dans les notes du coffre (.md, .txt seulement — champ « portee »), mêmes règles que la lecture
python3 tests/test_creation_de_session.py   # caractérisation de POST /sessions, figée avant l'extraction (T4-2)
python3 tests/test_demandes.py             # T4-2 : déposer une demande, suivre la file, plafond de niveau, idempotence
python3 tests/test_terminal.py  # un vrai shell dans un vrai pseudo-terminal, et sa fermeture certaine
python3 tests/test_terminal_routes.py # le terminal par la porte de l'interface : un seul, rouvert, borné
python3 tests/test_securite_et_mise_en_page.py         # terminal éteint par défaut, jeton en temps constant, mise en page mesurée dans Chromium
python3 tests/test_nommer_supprimer_conversation.py         # renommer et supprimer une conversation, coffre intact, gestes rejoués dans Chromium
python3 tests/test_fournisseurs_directs.py  # historique et contexte OBSIA envoyés aux fournisseurs directs, modèle annoncé, erreurs lisibles
python3 tests/test_sous_menu_configuration.py         # le sous-menu Configuration : mêmes panneaux, Échap, clic ailleurs, clavier
python3 tests/test_tiroir.py                           # le tiroir : plein écran sur téléphone, 3e colonne sur grand écran, focus, Échap
python3 tests/test_reglages_modele.py     # délai d'attente du modèle et modèle par défaut, réglables dans .env
python3 tests/test_delai_reponse.py     # le silence toléré d'un harness avant erreur, 300 s par défaut, réglable dans .env
python3 tests/test_fournisseurs_enregistres.py         # fournisseurs : clé enregistrée une fois, fichier 600, jamais rendue ni journalisée
python3 tests/test_directs_sans_outils.py # fournisseurs directs : consigne « pas d'outils, en français », appels d'outils inventés rendus lisibles
python3 tests/test_blocs_du_contrat.py # modèle direct : les blocs balisés du noyau servis en entier, pas leurs moignons ; repli si les repères manquent
python3 tests/test_delegation_non_conduite.py # T1 : le harness a délégué lui-même — reconnu par le profil de version, consigné hors du compte, dit à l'écran sans carte ni bouton
python3 tests/test_coque_grand_ecran.py         # la coque grand écran adaptée au téléphone, mesurée dans Chromium de 2560 à 390 px
python3 tests/test_agents_et_modeles.py         # versions d'agents : outil et modèle choisis, demandés au pont ACP, orpheline gardée, panneau dans Chromium
python3 tests/test_retours_serie_2_page.py              # série 2 : panneaux qui défilent, section Contexte, ↻ confirmé, titre OBSIA, corbeille du haut retirée
python3 tests/test_voix.py      # la voix : deux services absents, nommés, sans dépendance ajoutée
python3 tests/test_reglages_voix.py   # Configuration → Voix : réglages STT/TTS hors coffre, aucune clé, « tester »
python3 tests/test_fil_mobile_page.py # le fil sur téléphone : menu « + », micro grisé ou actif, page Voix (Chromium)
python3 tests/test_voix_page.py       # une lecture à la fois, aucun message d'attente après un échec de la voix (Chromium)
python3 tests/test_tableaux_markdown.py # les tableaux Markdown des réponses : vrai tableau HTML, échappé, défilant sur téléphone (Chromium)
python3 tests/test_chromium_attend_la_page.py # une navigation de tests/chromium.mjs rend la main page chargée : un script servi en 3 s a tourné (Chromium)
python3 tests/test_secrets.py    # le fichier de service sops+age : écriture par flux, refus dit, clé hors du registre
python3 tests/test_lanceur_secrets.py    # le lanceur : noms des deux fichiers comparés (doublon refusé, jamais une valeur), fichier de service absent dit comment le créer, sops empilé autour du serveur
python3 tests/test_ecoute_env.py   # l'écoute vient du .env (défaut sûr 127.0.0.1), l'adresse publique est une URL de configuration
python3 tests/test_garde_fou_lanceur.py  # hors de main, suivi modifié ou dépôt illisible : `lancer`/`installer-unite` refusent (incident du 2026-11-16), `statut` signale, l'attente éprouve l'adresse écoutée
python3 tests/test_ntfy.py      # T4-3 : le téléphone prévenu par ntfy, jeton reçu par l'environnement (`sops exec-env`), éteint et dit quand adresse ou jeton manquent, faux serveur local
python3 tests/test_mode_simple_retire.py          # le mode simple retiré : rien de caché, fil neuf sur assistant, largeur bornée à 390 px
python3 tests/test_modules_et_disposition.py          # le socle des modules : disposition par défaut, tiroir temporaire, partage égal, absence dite (MCP, agents), un module à la fois au téléphone
python3 tests/test_registre_des_modules_page.py         # le registre complété : chargeur exigé, terminal déclaré comme module, entrée d'un module placé, « Créer la version » sur un coffre sans agents
python3 tests/test_menu_apparence.py         # le menu Apparence, serveur : persistance, validation, retour au défaut
python3 tests/test_menu_apparence_page.py    # le menu Apparence, page : cinq dispositions mesurées dans Chromium, placement, persistance
python3 tests/test_disposition_par_chantier.py          # une disposition par chantier (US-53), serveur : copie keyed par chantier/session, retour au défaut, copie corrompue
python3 tests/test_disposition_par_chantier_page.py     # une disposition par chantier, page : deux chantiers, bouton « Revenir au défaut », téléphone, alerte dite
python3 tests/test_course_des_dispositions.py  # les deux chargements de disposition gagnés par le dernier parti : la réponse périmée ne s'applique plus (garde de séquence, sonde dansPage du harnais)
python3 tests/test_mcp_par_version.py         # les MCP par version : cochés parmi ceux de l'agent, refus à la coche, disparition dite, MCP propres d'opencode coupés, version par défaut, page dans Chromium
python3 tests/test_mcp_classes.py             # outils MCP des modèles directs : classe lue dans la fiche, tableau des niveaux (effet externe et non déclaré toujours demandés)
python3 tests/test_outils_de_l_interface.py   # outils que l'interface sert : origine, doublon refusé des deux côtés, format des fiches livrées
python3 tests/test_client_mcp.py              # client MCP des modèles directs : stdio et http (SSE, session), carte factuelle, serveur muet ou mort nommé
python3 tests/test_harnais_mcp.py             # outils MCP dans la boucle du harnais : carte, décision unique par classe, masquage, plafond, trace
python3 tests/test_harnais_mcp_session.py     # outils MCP d'un modèle direct par le vrai serveur : liste envoyée dite, lecture accordée, non déclaré demandé même en Autonome, MCP sans la case des outils du harnais = outils MCP seuls
python3 tests/test_mcp_bac.py                # serveurs MCP stdio d'un modèle direct dans le bac : fermé sans déclaration, `bac` (écriture, lecture, réseau) respecté, sorties par le relais sous `mcp:<nom>`
python3 tests/test_socket_principale_masquee.py  # bacs : seule la socket du pont visible, où que vive XDG_RUNTIME_DIR
python3 tests/test_identite_session_relais.py  # relais : identité de session, détenteurs, arbitre par niveau
python3 tests/test_relais_interface.py         # relais : requête HTTP en forme origine, une par connexion ; l'interface elle-même jamais jointe, même déclarée
python3 tests/test_carte_reseau.py             # carte réseau Confiance/Autonome : accord « une fois », route, bout en bout
python3 tests/test_carte_reseau_page.py        # carte réseau dans la page : gestes, « autorisée une fois », 409 « expirée » relu
python3 tests/test_carte_reseau_sous_agents.py # T4 : carte réseau des sous-agents — niveau du sous-agent, tour du principal, pas de fuite d'accord, admin fermé, bout en bout sous bwrap
python3 tests/test_pont_admin.py             # pont admin : ssh pour une version « accès distant », par le relais et l'agent de l'interface ; clé privée illisible
python3 tests/test_sous_agent_direct.py      # modèle direct en sous-agent : lançable, toujours au bac ; prudent sans écriture ni terminal, aucune écriture de fichier, commandes validées dans le bac, plafond de 25 appels
python3 tests/test_effort_de_reflexion.py         # l'effort de réflexion : faible, normal (rien n'est envoyé), élevé, traduits par fournisseur, inconnu avant session, page dans Chromium
python3 tests/test_session_par_conversation.py          # une session d'agent par conversation : un pont, une poignée de main, relance dite, inactivité, un tour à la fois, redémarrage
python3 tests/test_fournisseur_par_defaut.py         # le fournisseur par défaut est llama-swap (US-72) : openai_compat sans version, choix explicite tenu, page présélectionnée
python3 tests/test_raisonnement_et_modele.py         # serveur : GET /sessions renvoie le fournisseur de chaque session (US-65 est retirée le 2026-11-04)
python3 tests/test_raisonnement_et_modele_page.py    # le raisonnement se distingue (US-64) ; sous Envoyer, plus de nom de modèle : les sélecteurs version/niveau — couleur mesurée dans Chromium, contraste WCAG AA
python3 tests/test_module_conversations.py         # Conversations liste le réel (US-68), serveur : GET /sessions renvoie le chantier de chaque session
python3 tests/test_module_conversations_page.py    # Conversations liste le réel (US-68, amendée par US-73), page : « Sessions » sans chantier, « Chantiers en cours » = les chantiers, nom en titre, clic rouvre la dernière session — Chromium
python3 tests/test_chantiers_en_cours_page.py    # « Chantiers en cours » liste le chantier (US-73), page : nom du chantier en premier, date de la dernière session, ligne même sans session, clic ouvre une neuve — Chromium
python3 tests/test_conversations_retractable.py         # le module Conversations est rétractable et obligatoire (US-69/70), serveur : une disposition sans « conversations » est refusée
python3 tests/test_conversations_retractable_page.py    # le module Conversations est rétractable et obligatoire (US-69/70), page : rétraction, fil prend la colonne, menu Apparence sans ✕ — Chromium
python3 tests/test_edition_dune_version.py         # le panneau Agents restructuré (US-66/67), serveur : éditer une version met à jour ses cinq champs et garde id, effort et MCP
python3 tests/test_panneau_agents_page.py    # le panneau Agents restructuré (US-66/67), page : formulaire dépliable, liste par nom, édition pré-remplie, sous-menu « Version par défaut » — Chromium
python3 tests/test_versions_formulaire_page.py  # le formulaire des versions (retour du 2026-11-14) : visible au premier clic, MCP proposés dès la création et rechargés au changement d agent — Chromium
python3 tests/test_version_par_defaut_orpheline_page.py    # le panneau Agents restructuré (US-66/67), page : un défaut orphelin reste listé et coché dans le sous-menu — Chromium
python3 tests/test_fichier_pleine_largeur_page.py    # un fichier ouvert prend toute la largeur de sa colonne (US-71), page : les autres modules de la colonne sont masqués, pas déplacés — Chromium
python3 tests/test_sous_agent_en_lecture.py        # les sous-agents : outil MCP servi par l'interface, carte, refus, contexte minimal hors du coffre, barrière d'écriture, arrêt, plafond de fond, file, redémarrage
python3 tests/test_file_sous_agents_page.py        # la file des sous-agents vue par la page : rang affiché, compte rendu arrivé après la fin du tour (T2)
python3 tests/test_relecture_pr.py               # la relecture d'une PR par le contradicteur part sans carte : PR ouverte, version pas encore relue, deux départs au plus, avec la version réglée dans le menu du projet ; au moindre doute, une carte (P5)
python3 tests/test_sous_agent_qui_ecrit.py        # le suivi en direct du sous-agent : fichiers lus, outils appelés, consommation, droit d'écrire d'une version
python3 tests/test_t3c_ecriture_par_carte.py      # le niveau de la version dit le droit du sous-agent ; les barrières suivent le niveau ; la file, le réveil et le lanceur le portent
python3 tests/test_niveaux_sous_agent.py       # les niveaux de sous-agent (prudent / confiance / autonome) : la case « peut écrire » disparaît, claude et vibe lançables, migration des versions, juge et barrières par niveau
python3 tests/test_sous_agent_d_office.py        # retrait de S8 : à tout niveau de conversation, un sous-agent attend le clic ; une carte ancienne « d_office » ne lance rien
python3 tests/test_bac_sous_agents.py          # le bac à sable des sous-agents (bubblewrap) : murs prouvés en vrai (coffre en lecture seule, ENOENT hors bac), juge et bac d'accord, fail-closed sans bwrap ni XDG pour les versions du bac, vibe « ask » posé et vérifié
python3 tests/test_relais_journal_route.py  # tranche S5 : GET /relais-journal sous jeton — N dernières lignes du journal, filtrables par version, un journal absent ou vide le dit, jamais de contenu d'en-tête ni d'URL (champs du journal seuls)
python3 tests/test_mise_a_jour.py  # menu « Mise à jour », U1 : sur de vrais dépôts Git — refus nommés, arbre sale, HEAD changé après le démarrage, FETCH_HEAD absent/ancien/récent, branche sans suivi, fusions avec et sans numéro, aucun fetch ; GET /mise-a-jour sous jeton
python3 tests/test_redemarrage.py  # menu « Mise à jour », U2 : détection du lanceur (faux /proc, faux systemctl : unité utilisateur, session-N.scope, unité système, cgroup différent, systemctl absent, repli sur le lanceur) ; garde des gestes (GET, jeton dans l'URL, sans jeton, sans confirmation refusés ; chaque clic consigné) ; 202 avant le geste
python3 tests/test_mise_a_jour_deploiement.py  # menu « Mise à jour », U3 : environnement de l'unité du déployeur déséchappé, gestes grisés avec leur raison, mode écrit de façon atomique (copie 0600, restauration), refus si un secret reste, demande et sa ligne de trace
python3 tests/test_deploiement_demande.py  # menu « Mise à jour », U3 : le déployeur en manuel, la demande consommée après le verrou, déjà à jour, fetch en échec, verrou pris, balayage 24 h, retour arrière — chaque verdict avec son identifiant ; installer-timer et les chemins partagés
python3 tests/test_tests_suites.py  # menu « Tests » : l'unité des suites lue depuis l'écran (faux systemctl) — environnement déséchappé, gestes grisés avec leur raison, dernier passage, demande atomique (0600) puis systemctl start, ligne de trace sous l'identifiant ; routes (GET refusé, confirmation, 409 sans voie, ?demande=)
python3 tests/test_tests_passer.py  # menu « Tests » : deploiement/tester.sh de bout en bout (faux python3/systemctl/sops, amont nu local) — installer-timer porte OBSIA_UI_DATA_TESTS, passage muet sans nouveau sommet, demande déjà au sommet / sommet nouveau / fetch en échec / clone absent, verrou pris — chaque verdict avec son identifiant
python3 tests/test_cle_vibe_bac.py     # la clé d'abonnement de vibe en bac : lue dans ~/.vibe/.env à chaque départ (HOME de test, valeur factice), passée au processus, présente au journal par un booléen seulement ; absente : refus clair sur la carte, jamais la clé
python3 tests/test_releve_relais_page.py   # tranche S5 : la vue du relevé sur la page Sous-agents — par hôte et port, connexions, volume, première et dernière vue, refus en évidence, lue de nouveau à la fin d'un tour sans recharger
python3 tests/test_relais_bac.py           # le relais réseau du bac (mode journal) : réseau fermé, tout passe par la socket unix et y est consigné (hôte, port, octets, durée — jamais un secret), fail-closed sans relais, tunnel CONNECT opaque
python3 tests/test_bac_selon_niveau.py    # le bac selon le niveau (correction de cap) : prudent et vibe dans le bac (coffre en lecture, relais), claude et opencode hors bac dès confiance (worktrees de l'agent, réseau direct) ; fail-closed borné aux versions du bac ; la carte et la page Sous-agents le disent par version
python3 tests/test_attente_opencode.py # le premier message à opencode attend une seconde que ses outils soient visibles, seulement si des outils sont cochés ; « Arrêter » pendant l'attente rend la main tout de suite
python3 tests/test_barriere_opencode_bac.py # la barrière opencode doit se retrouver dans le bac (2026-11-18) : sans elle, opencode décide seul de ses droits — écritures sans demande, juge aveugle ; le départ d'un pont opencode en bac est refusé quand l'environnement final ne la porte pas ; à chaque niveau le départ la porte
python3 tests/test_silence_visible.py    # le silence visible (2026-11-18) : un sous-agent clos sans texte se dit tel quel — « aucune tentative, aucun outil appelé » se distingue de « outils appelés, rien rendu » ; un compte rendu présent ne change pas
python3 tests/test_sous_agent_modeles_directs.py    # proposer_sous_agent aux modèles directs (2026-11-22) : une version enregistre: qui coche l'outil le reçoit, l'appel suit le même chemin que l'ACP (propositions figées au premier tour, carte à valider, compte rendu rendu au modèle), et un tour délégué ne le reçoit jamais
python3 tests/test_s6_liste_blanche.py    # S6 : la liste blanche du relais, par pont (2026-11-22) — correspondance exacte hôte:port, fail-closed sur pont inconnu, fichier de données lisible et modifiable à chaud, télémétrie refusée, preuve réelle sous bwrap
python3 tests/test_cache_npm_claude.py    # le cache npm permanent du pont claude : préchauffé hors bac (aucun jeton), monté en lecture seule dans le bac — plus de ~127 Mo rapatriés par départ —, et les MCP stdio refusés par claude et vibe (http/sse seulement, mesuré) dits sur la carte et la page Sous-agents
python3 tests/test_t3b_ecriture_validee.py        # le sous-agent qui demande à écrire attend la personne : aperçu (chemin, zone, diff), rien sans réponse, allow-once, acte rejugé, copie et preview datées, constat sur le disque, expiration du silence (T3b)
python3 tests/test_worktrees_par_projet.py        # une conversation n'ouvre que les worktrees du dépôt de son projet, où qu'ils soient ; sans projet ou sans dépôt, le dossier réglé ; un enregistrement périmé n'ouvre rien
python3 tests/test_sous_agent_zones.py            # les écritures d'un sous-agent se limitent aux worktrees de son agent : tout le coffre est refusé (T3a, O2)
python3 tests/test_reveil_sous_agent.py           # le compte rendu d'un sous-agent revient à l'agent par un tour suivant : origine dite, pas d'interruption, arrêt, plafond de réveils (T2b)
python3 tests/test_sortie_des_suites.py           # aucune suite ne peut afficher [ÉCHEC] et sortir en 0 : la forme du bloc principal refuse un `return` tôt, et une suite de page sans navigateur sort non nulle pour de vrai
python3 tests/test_changer_de_version.py    # changer la version d'une conversation ouverte (US-78)
python3 tests/test_changer_de_modele.py     # changer le seul modèle d'une conversation, la version reste
python3 tests/test_favoris.py               # les modèles favoris, au panneau Fournisseurs
python3 tests/test_defaut_par_agent.py       # la version de départ propre à chaque agent (étoile du panneau Agents)
python3 tests/test_modele_plus.py           # la ligne « Modèle » du « + », dans Chromium au téléphone
python3 tests/test_ci_complete.py    # aucune suite oubliée par la CI ni par cette liste
python3 tests/test_ci_accumule_les_echecs.py    # la CI lance toutes les suites : les échecs s'accumulent et le bilan nomme les fautives
python3 tests/test_conversation_de_chantier.py    # une conversation ouverte depuis un chantier porte son projet (US-77)
python3 tests/test_fil_en_bulles_et_langue.py    # le fil en bulles, et la langue du raisonnement (US-84)
python3 tests/test_consigne_delegation.py    # la délégation passe par proposer_sous_agent, et la consigne le dit (T5)
python3 tests/test_versions_proposees.py     # l'outil énumère les versions qu'il peut réellement lancer (T5)
python3 tests/test_catalogue_versions.py     # deux catalogues de versions (agent / sous-agent), migration sans perte, enum filtré
python3 tests/test_catalogue_versions_page.py     # écrans des deux catalogues : entrées Configuration « Agents » / « Sous-agents » (Chromium)
python3 tests/test_mcp_interdits_sous_agent.py     # un sous-agent ne lance pas de sous-agent : proposer-un-sous-agent et modele-local refusés, grisés, jamais transmis
python3 tests/test_gmail_sans_shell.py            # gmail réservé sans shell : refusé, grisé et jamais transmis sur une version ACP ou aux outils du harnais ; « MCP à régler » dit à l'écran Agents
python3 tests/test_mails.py            # les mails : lire sans carte ; un envoi dit à qui et quoi, demande entière sous un pli, doublon signalé, serveur muet dit incertain (Chromium)
python3 tests/test_taches_planifiees.py          # une tâche planifiée : action importante refusée, notée, la tâche continue ; exception écrite d'avance pour elle seule ; jugement en panne = refus
python3 tests/test_appels_du_pupitre.py          # chaque appel au pupitre des sous-agents respecte sa signature (racine manquait : toute commande de sous-agent plantait)
python3 tests/test_tiroir_derniere_colonne.py    # le tiroir des modules recouvre la dernière colonne quand une colonne suit le fil ; sinon il partage le fil
python3 tests/test_fil_garde_sa_place.py         # le fil garde sa place quand la disposition change : en bas s'il y était, sinon où on l'avait laissé
python3 tests/test_redemarrage_sans_perte.py     # /occupation (le déployeur attend la fin des tours), tour interrompu repris d'un geste, bandeau « nouvelle version »
python3 tests/test_titre_de_secours.py          # un carnet sans titre: s'affiche sous un titre tiré de son nom (date et projet retirés)
python3 tests/test_liste_blanche_commandes.py    # les commandes au découpage sûr, dont `grep -r` saute cachés et clés ; un crochet git du dépôt ne se lance pas
python3 tests/test_lectures_sans_carte.py        # les lectures au découpage sûr, `grep -r` sans cachés ni clés, et ce que la description du terminal annonce
python3 tests/test_trois_niveaux.py                # trois niveaux et trois seulement : anciens réglages relus, un sous-agent suit la même liste d'actions importantes, plus aucun accord réseau d'office
python3 tests/test_lecture_bornee.py              # lectures au découpage sûr dans le coffre et les worktrees (chemins absolus, 2>/dev/null, echo, git en lecture) ; le fil le marque « modèle distant »
python3 tests/test_ssh_demande_local.py          # ssh, scp, rsync… demandés en autonome à tout agent ; le mot en argument ne pose pas de carte
python3 tests/test_delai_permission.py          # OBSIA_UI_DELAI_PERMISSION règle l'attente d'une demande d'accord et d'une carte de sous-agent (180 s par défaut, 1 h au plus) ; le silence du pont ne court pas pendant l'attente
python3 tests/test_carte_en_double.py          # proposer_sous_agent ne pose que la carte du sous-agent, pas une demande d'accord de plus ; une demande expirée se dit à l'agent ACP au message suivant
python3 tests/test_banc_orchestrateur.py       # le banc « orchestrateur » (outils/banc_orchestrateur.py) : 44 cas inventés, chaque sorte de faute vue, une panne n'est jamais un score
python3 tests/test_messages_orchestrateur.py   # niveau prudent (O6) : un lot validé part en tours signés, un refus ou une correction au journal, une conversation occupée attend, rien ne part seul après un redémarrage
python3 tests/test_interdits_nom_page.py     # l'alerte « nom déjà pris » près du champ, et les MCP interdits grisés à l'écran (Chromium)
python3 tests/test_usage_tokens.py     # usage du contexte en tokens réels renvoyés par le fournisseur (étape 1 plan optimisation)
python3 tests/test_bornes_sorties.py   # bornes des résultats MCP et des comptes rendus de sous-agent
python3 tests/test_reglages_bornes.py   # le réglage des bornes depuis l'écran : bornes.json dans le dossier de données, niveaux Serré/Normal/Large/Personnalisé, prise d'effet au tour suivant
python3 tests/test_cache_prefixe.py     # ordre du message système : contrat, fiche, contexte, puis le reste (cache de préfixe, étape 2)
python3 tests/test_statut_tours_equipe.py     # statut de chaque tour (termine/erreur/arrete/interrompu) exposé aux membres suivants (étape 4, tranche 1)
python3 tests/test_equipe_version_tour.py     # version (MCP, effort) appliquée au tour délégué (étape 4b-c)
python3 tests/test_permission_du_membre.py    # un membre se juge local ou distant sur son modèle, pas sur celui de la session
python3 tests/test_compte_rendu_attendu.py     # champ facultatif compte_rendu_attendu du bloc delegation (étape 4b-a)
python3 tests/test_registre_impose.py         # le schéma de réponse imposé au fournisseur openai_compat (response_format json_schema strict ; outils interdits avec lui)
python3 tests/test_ticket_skills_mcp_budget.py     # champs facultatifs skills/mcp (restriction seule) et budget (déclaratif) du bloc delegation (étape 4b-b)
python3 tests/test_competences_sans_doublon.py     # skill nommé par la fiche : nom seul dans le message système (ligne D2)
python3 tests/test_t4_voie_native.py     # la voie native du harness est coupée (T4), subagent.* de vibe reconnu (T1)
python3 tests/test_mentions_de_fichiers.py     # une arobase collée à un chemin, dans un message, ne fait joindre aucun fichier
python3 tests/test_pas_de_menu_des_conversations.py    # le menu déroulant des conversations a quitté la barre du haut (US-85)
python3 tests/test_niveaux_autorisation.py    # niveaux d'autorisation : catégories et tableau des quatre niveaux
python3 tests/test_niveau_session.py    # niveaux : réglé dans la session, accord d'office de bout en bout
python3 tests/test_niveau_version.py    # niveaux : défaut d'une version, isolement session ↔ version
python3 tests/test_niveau_dangereux.py    # modèle local ou distant, et l'ancien Dangereux : il ne se pose plus, il se relit en Autonome
python3 tests/test_lecture_des_secrets.py  # lecture : chemins secrets refusés (filet du harnais)
python3 tests/test_refus_office_lisible.py  # refus d'office signé OBSIA-UI, cadre du prompt borné
python3 tests/test_garde_ecriture.py  # écriture accordée hors zone : éléments cachés refusés
python3 tests/test_harnais_lire.py         # harnais H1 : lire, boucle et fournisseur
python3 tests/test_harnais_version.py      # harnais H1 : la case « outils du harnais »
python3 tests/test_harnais_session.py      # harnais H1 : de bout en bout par le serveur
python3 tests/test_harnais_case_page.py    # harnais H1 : la case à l'écran (Chromium)
python3 tests/test_harnais_masquage.py     # harnais H2 : masquage vers un modèle distant
python3 tests/test_harnais_ecrire.py       # harnais H3 : écrire, témoins dans le coffre
python3 tests/test_harnais_terminal.py     # harnais H4 : terminal, arrêt, environnement épuré
python3 tests/test_harnais_plafond.py      # harnais H5 : plafond, continuer, une trace par appel
python3 tests/test_harnais_hostile.py      # harnais H6 : faux modèle hostile, par le serveur
python3 tests/test_versions_utilisables.py    # des versions d'agent utilisables (US-81 à US-83)
python3 tests/test_zones_du_coffre.py    # zones de lecture et d'écriture du contrat, secrets refusés
python3 tests/test_fichiers_sans_jeton.py    # les fichiers servis sans jeton : code, type et en-têtes de protection figés
python3 tests/test_etag_statiques.py   # ETag du contenu et 304 sur If-None-Match : le rechargement n'échange plus le corps (tranche 2)
python3 tests/test_routes_get.py    # le routage GET : chaque route connue servie sous jeton, la liste figée
python3 tests/test_routes_post.py   # le routage POST : chaque route connue répond sous jeton, les statuts et les tables figés
python3 tests/test_flux_sans_jeton_url.py   # les flux s'ouvrent par le cookie de flux, jamais par le jeton dans l'URL
python3 tests/test_mode_claude.py   # claude ouvert en mode « default », jamais « auto » : ses permissions passent par l'interface
python3 tests/test_jetons_mcp_hors_ligne_de_commande.py   # les jetons des MCP hors de la ligne de commande de claude
python3 tests/test_variables_des_agents.py   # un agent ne reçoit que les variables d'une liste permise
python3 tests/test_isolation.py   # un agent isolé part sous son utilisateur Linux, par le lanceur ; sinon il ne part pas
python3 tests/test_prouver_isolation.py   # la preuve sur la machine installée sait échouer : chaque mur retiré se voit, et rien ne reste dans le coffre
python3 tests/test_commandes_longues.py   # une commande longue rend son vrai code, s'arrête entière, et son journal reste à elle
python3 tests/test_lancer_et_reveiller.py   # un agent confie une commande longue : même accord qu'une autre, puis réveil avec le vrai résultat
python3 tests/test_reveil_apres_redemarrage.py   # l'interface redémarre : la commande longue continue, retrouve son réseau, et réveille une seule fois
python3 tests/test_surveiller_ci.py   # un agent fait suivre la CI d'un commit : un verdict par contrôle, un seul réveil, et le jeton ne sort pas
python3 tests/test_verification_sans_effet.py   # ce qu'un agent fait répéter chaque minute ne fait que lire
python3 tests/test_ouvrir_les_notes.py     # une note écrite par un compte reste modifiable par l'autre : fichiers renommés ou déplacés, murs et liens intacts
python3 tests/test_une_autre_machine.py   # une carte d'accès par machine et par conversation, puis les lectures passent ; une carte par modification
python3 tests/test_carte_lisible.py      # une carte d'accord se lit sans être initié : raison et conséquence en français, explication de l'agent, commande repliée et entière
python3 tests/test_actions_importantes.py   # en Autonome, une carte pour les seules actions importantes, qui dit pourquoi ; le travail courant n'en pose aucune
python3 tests/test_acces_directs.py   # accès par dossier d'un modèle direct : lire, ecrire, terminal et serveurs MCP ; un modèle en ligne n'a que le défaut
python3 tests/test_montage_du_coffre.py   # sous un vrai systemd : l'historique du coffre et le `.git` des `code/` (sauf pour obsia-code) invisibles à un agent isolé, ses chemins fermés, les évasions refusées
python3 tests/test_commiter.py   # l'outil `commiter` d'un agent isolé : ses fichiers seuls, chemins fermés et liens refusés, crochet du dépôt respecté
python3 tests/test_corps_json_refuse.py  # un corps JSON mal formé rend 400, jamais 500 : longueur illisible, plafond d'un mégaoctet refusé avant lecture, JSON qui n'est pas un objet
python3 tests/test_courrier.py  # T2 du courrier : les onze refus, les bornes, `de:` jamais lu, l'envoi en trois choses, la clôture des blocs de code, la carte de bout en bout ; T3a : filtre, budget, texte injecté, marque `lu:`
python3 tests/test_reveil_courrier.py  # T3a du courrier : un non-lu ouvre un tour neuf, éteint par défaut, marqué une fois, même plafond que les comptes rendus
python3 tests/test_courrier_traite.py  # T3b du courrier : `traité:` daté et signé, archivage §7.4 (aperçu, copie, journal), un refus par échec, reprise, filtre, route
python3 tests/test_courrier_traite_page.py  # T3b du courrier : la carte et le geste dans la page — le nom, « Traiter », le clic qui ne porte que le tour et le nom
python3 tests/test_carte_des_taches.py  # une tâche planifiée proposée : la carte montre tout, deux accords, les refus, le fichier changé entre-temps
python3 tests/test_mise_a_jour_page.py  # menu « Mise à jour », U1 : la section dans la page — clone, commit en service, alertes, disponibilité, fusions échappées, refus en clair, aucun geste
python3 tests/test_redemarrage_page.py  # menu « Mise à jour », U2 : le bouton Redémarrer dans la page — POST confirmé, « Redémarrage… », reconnexion, bouton grisé avec sa raison
python3 tests/test_mettre_a_jour_page.py  # menu « Mise à jour », U3 : le mode et « Mettre à jour » dans la page — confirmation, restauration affichée, « en attente », verdict de la trace, gestes grisés
python3 tests/test_gestionnaire_module.py  # le gestionnaire hors de construire_serveur : dépendances nommées, plus de fermeture, méthodes figées
python3 tests/test_domaines_gestionnaire.py  # le gestionnaire découpé par domaine : une classe par module, chaque méthode à sa place, une seule classe utilisable
python3 tests/test_replis_mobile.py  # un pli ouvert (raisonnement, sous-agent fini) le reste au rendu suivant ; la carte d'un sous-agent tient dans 390 px
python3 tests/test_barre_onglets.py  # au téléphone : barre d'onglets Fil, Conversations, Réglages ; écrans pleins ; « retour » rend le fil (DESIGN §1 bis)
python3 tests/test_panneaux_sans_blancs.py  # au téléphone : aucun panneau n'affiche l'indentation du gabarit comme des lignes vides
python3 tests/test_saisie_compacte.py  # au téléphone : fine jauge au-dessus du champ, contexte dans le menu « + », champ qui grandit
python3 tests/test_couleurs.py  # couleurs Bleu, OBSIA (vert du logo), Violet : contrastes du CSS, choix dans Apparence
python3 tests/test_variables_css.py  # toute variable CSS citée sans repli est définie (sinon la déclaration entière tombe en silence)
python3 tests/test_reponse_markdown.py  # réponses en Markdown : titres, gras, listes, code avec Copier, choix cliquables, sans injection
python3 tests/test_mesures_doigt.py  # au doigt : aucune cible sous 44 px, aucun champ sous 16 px, cadre visible au repos (DESIGN §1 bis)
python3 tests/test_points_travail.py  # trois points ondulent dans la bulle d'un tour en cours ; immobiles si moins de mouvement (DESIGN §5)
python3 tests/test_nouvelle_session.py  # nouvelle session en deux temps : l'agent et Créer, les options repliées qui disent le choix (DESIGN §1 bis)
python3 tests/test_installation.py  # l'application s'installe : manifeste sans erreur ni jeton ; sans jeton, la page propose d'appairer (DESIGN §1 bis)
python3 tests/test_installer_app.py  # Réglages → Installer l'application : bouton de Chrome ou geste à faire ; roue dentée ; Apparence tient dans l'écran
python3 tests/test_pieces_jointes.py  # pièces jointes : liste fermée vérifiée au contenu, 20 Mo, rangement (documents/ du chantier ou données), commit seul, page
python3 tests/test_plus_en_lignes.py  # le « + » en lignes : libellé, valeur, chevron ; même bord, même hauteur ; niveau en ligne ; contexte au bureau aussi
python3 tests/test_theme_clair.py  # thème clair : suit l'appareil sauf choix dans Apparence, contrastes ≥ 4,5:1 dans les deux thèmes (DESIGN §3)
python3 tests/test_apparence_lisible.py  # menu Apparence : trois parties titrées avec aide, schémas des colonnes, ligne du téléphone, portée écrite
python3 tests/test_plis_information.py # les blocs d'information du fil (commande, outils appelés, aperçu d'une demande, suivi d'un sous-agent, avis et erreurs longs, aperçu d'un message, « où vit ce sous-agent », commande d'une autorisation automatique) se replient d'un clic — repliés par défaut s'ils sont longs, leur état survit aux rendus
python3 tests/test_arreter.py      # arrêter le tour en cours : ACP (session/cancel), direct (connexion coupée), permission refusée, pont sourd
python3 tests/test_deploiement.py # le déploiement automatique de la VM : ff-only au sommet de main si sa CI est verte (rouge, en cours, illisible : rien ne bouge ; `forcer` passe outre), dépendances réinstallées, vérification, retour arrière — éprouvé sans réseau
python3 tests/test_arreter_page.py # le bouton carré « Arrêter » à côté d'« Envoyer », actif pendant un tour
python3 tests/test_reprise_du_fil.py   # une session neuve subie reprend le fil (transcription brute) ; une remise à zéro voulue, non
python3 tests/test_relais_au_carnet.py   # un tour en erreur se relaie d'un clic, autre version ou même version neuve : transcription, carnet lié et son étape relue au clic ; sans carnet, la reprise le dit (R1, US-95, US-96)
python3 tests/test_mcp_local.py         # data/mcp.local.json complète le gabarit ; une valeur d'exemple n'est jamais envoyée, elle est dite
python3 tests/test_chantiers_a_jour.py  # le panneau des chantiers se relit seul : retour sur l'onglet, fin d'un tour, toutes les 60 s
python3 tests/test_carnets_du_chantier.py  # les carnets en cours d'un chantier : tous listés, tous ouvrables, ceux d'un autre projet exclus (US-86, US-90)
python3 tests/test_carnet_lecture.py  # l'étape en cours d'un carnet (ligne, section, dernière entrée, absente) et la route qui la sert, relue à chaque appel (US-89, Q8)
python3 tests/test_carnet_lecture_page.py  # le carnet lu depuis le menu des chantiers : nombre de carnets ouverts, carnets du projet, icône de lecture, lecture à côté du fil ou par-dessus sur téléphone — Chromium (US-86, US-87)
python3 tests/test_relais_page.py  # les boutons de relais du dernier tour en erreur, un seul relais pour deux clics, la demande renvoyée — Chromium (R1, US-95)
python3 tests/test_heure_de_reprise.py   # la limite de claude lue dans l'erreur du tour : heure du jour ou du lendemain, fuseau nommé s'il diffère ; message inconnu, tronqué ou d'un autre fournisseur → aucune heure (R2, US-97)
python3 tests/test_heure_de_reprise_page.py  # « Limite atteinte, reprise possible à <heure> » hors du pli de l'erreur, boutons de relais gardés, phrase brute échappée — Chromium (R2, US-97)
python3 tests/test_sous_agent_a_sa_limite.py   # sous-agent claude à sa limite : statut « limite » avec l'heure, délégant réveillé « limite, reprise à … », relance d'un clic sur une autre version (tour au nom de la personne, carte neuve validée), refus : double clic, même version, erreur ordinaire, tour en vol (R3, US-98, US-99)
python3 tests/test_garde_memoire.py   # la garde mémoire du service : mémoire de travail du cgroup (cache inactif ôté), disponible et arbre de processus lus dans /proc ; relevé JSONL par minute purgé à 7 jours, même disque plein ; au-delà du seuil, inactives fermées (fil repris), puis sessions neuves refusées, alerte ntfy au franchissement et au refus, lecture ratée sans effet, retour sous 90 % ; seuil 0 ou autre cgroup : garde coupée ; pas nul ou non fini : 60 s ; branchée au serveur
python3 tests/test_sous_agent_a_sa_limite_page.py  # la carte « limite atteinte, reprise à … », le choix des autres versions lançables hors du pli et ce que peut celle choisie, une seule relance pour deux clics, la main rendue après un refus — Chromium (R3, US-98)
python3 tests/test_titres_du_menu_page.py   # menu Conversations : titre de section > nom > horodatage, titre en Space Grotesk 600 couleur du texte et souligné, horodatage en JetBrains Mono, « Sessions » avant « Chantiers en cours », bureau et téléphone — Chromium (M1, US-100, US-108)
python3 tests/test_etats_des_conversations.py   # état de chaque conversation au serveur : vide → repos, tour en vol → travaille, fini non lu → nouvelle, erreur ou limite non lue → echec, carte, plan ou bilan en attente → attend (avant travaille et echec) ; « lu » partagé par tous les appareils, sans recul, survivant au redémarrage ; tour ou session inconnus refusés (M2, US-101, US-102)
python3 tests/test_etats_du_menu_page.py   # symboles d'état du menu : forme, couleur et nom accessible par état, place réservée au repos, chantier = le plus urgent de ses conversations, ouverture = lu au serveur, attente posée ailleurs visible sans geste, « travaille » immobile sous mouvement réduit, bureau et téléphone — Chromium (M2, US-101 à US-103)
python3 tests/test_une_conversation_par_carnet.py   # une conversation par carnet : seconde demande → l'existante (200, `existante`), agent ou équipe nommés compris ; huit demandes simultanées → une seule ; carnet clos refusé ; tient au redémarrage ; suppression libère le carnet (M3, US-104)
python3 tests/test_rattachement_automatique.py   # une conversation sans carnet rattachée au carnet en cours qu'elle crée : ligne au fil, jamais une rattachée, ni un carnet d'un autre agent ou apparu hors du tour ; deux carnets, ou deux conversations du même agent en même temps → aucun rattachement, dit ; tient au redémarrage ; page (M4, US-105)
python3 tests/test_projets_en_attente.py   # « Projets en attente » : projets sans carnet en cours (registres exclus), conversation née d'un projet (agent ou version), refus d'un projet inconnu ou renommé, rattachée au seul carnet de ce projet ; page Chromium au bureau et au téléphone (M5, US-106)
python3 tests/test_ecrans_au_telephone.py   # chaque écran à 390 px, au doigt, sur un coffre chargé : aucun élément replié affiché, aucun texte écrasé, aucun débordement, aucune cible sous 44 px ; suivi d'un dossier, y dépose les captures — Chromium
python3 tests/test_configuration_projet.py # la configuration d'un projet, côté serveur : équipe agent → version, version de sous-agent par projet, carnet ouvert sur la version de l'équipe ou, à défaut, sur la version de départ en le disant ; version supprimée, projet renommé, deux appareils, fichier illisible ; rien dans le coffre (O1, US-111, US-112)
python3 tests/test_configuration_projet_page.py   # la configuration d'un projet, à l'écran : trois accès (projet en attente, bouton de sa ligne, nom en haut), équipe et sous-agents en sous-menus repliables, réglés agent par agent, version supprimée, projet renommé, fichier illisible ; carnet ouvert sur la version de l'équipe ou, à défaut, avis dans le fil — Chromium, bureau et téléphone (O1, US-111, US-112)
python3 tests/test_reinitialisation_programmee.py  # au-delà du seuil du projet, le premier commit du carnet portant « Étape en cours » fait repartir l'agent à neuf en fin de tour, avec le seul bloc carnet ; jamais au milieu d'un tour, ni sans commit postérieur (O3b)
python3 tests/test_constats_au_compte_rendu.py   # les constats d'un sous-agent passent par son compte rendu : aucune écriture dans le coffre à aucun niveau, murs du bac, consigne, réveil qui nomme le carnet ou le journal (O2, US-113)
python3 tests/test_conversations_closes.py   # « Conversations closes » : `carnet_clos` de `GET /sessions` (clos à sa place, ou gelé sous `MEMOIRES/` retrouvé par son nom ; introuvable, autre statut ou nom double → « Sessions »), carnet rouvert → chantiers, écrire dans une close la garde close ; section repliée en dernier, ouvrir, supprimer, absente si vide ; page Chromium au bureau et au téléphone (M6, US-107)
python3 tests/test_carnets_du_menu_page.py   # « Chantiers en cours » par carnet : projet en titre qui replie ses carnets (chevron, `aria-expanded`, replié par défaut, retenu au serveur, 44 px au téléphone ; « N carnets ouverts », le plus urgent), une ligne par carnet (titre, agent · date ou aucune session, icône « lire le carnet », gestes si conversation), clic = l'existante sans amorce, carnet libre = neuve avec amorce, carnet clos → « Sessions », bureau et téléphone — Chromium (M3, US-104 ; US-110)
python3 tests/test_projets_deplies.py   # projets dépliés du menu retenus au serveur : replié par défaut, `POST /chantiers/deplie` par carnet, tient au projet, refus sans écriture, survit au redémarrage, projets finis purgés, registre illisible mis de côté (US-110)
python3 tests/test_carnet_injection_page.py  # « Lancer une discussion » depuis un carnet : nouvelle conversation sur son agent, amorce (en-tête + étape) relue au clic — Chromium (US-88 à US-90, critère 19)
python3 tests/test_page_sans_jeton.py   # la page se rafraîchit sans redemander le jeton ; un script injecté ne s'y exécute pas ; toute donnée reste refusée sans lui
python3 tests/test_adresse_appairage.py # l'adresse du QR suit OBSIA_UI_PUBLIC_URL : une origine seule, ou l'ancienne composition
python3 tests/test_appairage_public.py  # la route /appairage sert le nom public (et le jeton), pas l'adresse locale
python3 tests/test_appairage_sans_segno.py # le serveur démarre sans segno : seule la route du QR la nomme (503), le reste vit
python3 tests/test_nouveau_jeton.py     # le jeton se renouvelle en une commande : .env, affichage, relance, journal
python3 tests/test_migration_secrets.py # `migrer-secrets` : jamais de fichier commun tronqué, vide sauté, nom relu avant retrait
python3 tests/test_unite_sops.py        # l'unité emporte le chemin absolu de sops ; PATH minimal, et refus s'il manque
python3 tests/test_nom_des_regles.py    # le nom des règles du garde, confronté à sa source dans le dépôt OBSIA
node tests/ecran_terminal.mjs           # l'émulateur d'écran de la page, lu dans app.html et éprouvé sans navigateur
python3 tests/test_plancher_couverture.py
python3 tests/mesurer_couverture.py     # couverture des tests, seuil de CONSTRAINTS.md (`--parallele 4` : 4 scripts à la fois)
python3 tests/test_historique_couverture.py   # l'historique des relevés vit dans docs/HISTORIQUE-COUVERTURE.md, dit par le renvoi de CONSTRAINTS.md (tranche 3)
python3 tests/test_approbateur_obligatoire.py
```

`pip install -r requirements.txt` requis avant (une seule dépendance, `segno`, voir `docs/STACK.md`) — le reste n'utilise que la bibliothèque standard. Les scripts simulent l'API compatible OpenAI et l'agent en ligne de commande eux-mêmes (`tests/fake_openai.py`, `tests/fake_agent_acp.py`) : aucun modèle réel, et aucun agent installé, ne sont requis pour vérifier.

**En parallèle.** La CI fait tourner les suites 4 à la fois, et la couverture dans un job à part, simultané, lui aussi 4 scripts à la fois : en CI, ils prenaient environ 28 et 27 min enchaînés ; en local, 4 à la fois, environ 8 min chacun (2026-12-22, 6 cœurs). Le mécanisme est `tests/accumuler_les_echecs.sh` : avec `PARALLELE=4`, `lancer` met chaque suite en fond, avec son processus, son `XDG_RUNTIME_DIR` jetable et son délai, imprime sa sortie d'un bloc quand elle finit, et `bilan` les attend toutes avant de nommer les échecs. Pour rejouer la même chose en local : `PARALLELE=4 bash -c 'source tests/accumuler_les_echecs.sh; for t in tests/test_*.py; do lancer python3 "$t"; done; bilan'`. Deux suites qui partagent un fichier, un port ou un dossier se gênent alors : c'est un défaut de la suite, pas du parallélisme.

`tests/test_refus_http.py`, `tests/test_saisie_et_copie.py`, `tests/test_jauge_de_contexte.py`, `tests/test_repartir_a_zero.py`, `tests/test_resynchronisation_du_flux.py`, `tests/test_delegation_non_conduite.py`, `tests/test_mcp_declares.py`, `tests/test_fichiers_du_coffre.py`, `tests/test_file_sous_agents_page.py`, `tests/test_terminal_routes.py` et `tests/test_mode_simple_retire.py` demandent **`node`** en plus de Python : ils **exécutent la page servie** (`obsia_ui/static/app.html`, son `<script>` extrait du fichier) dans un DOM simulé et avec un `fetch` simulé, par `tests/harnais_page.mjs`. C'est le seul moyen d'éprouver ce que la page fait *après* un refus du serveur — ce qu'elle affiche, ce qu'elle garde dans le champ d'instruction —, ce qu'elle dit *à côté de quel agent* (qui travaille, qui a fini, qui manque), **ce qui part vraiment** quand on envoie un texte de plusieurs lignes, la jauge du contexte — elle vit hors du fil, elle existe sans seuil sans rien avertir, et l'alerte arrive **avant** la limite —, et le geste « repartir à zéro » : il part au premier clic, vide le fil **et le dit**, relit la même session, ramène la jauge au corps de l'agent, laisse la session utilisable, et affiche un refus du serveur au lieu de l'avaler. La phase 17 y avait ajouté la bascule de mode, retirée avec le mode simple en phase 20 ; reste de ce scénario **la réouverture**, qui rend le fil **mémorisé** plutôt que le premier de la liste, même sur un appareil qui avait retenu l'ancien mode. Le harnais peut amorcer le stockage du navigateur (`localStorage`) avant le premier rendu : c'est la seule façon honnête de rejouer un seuil déjà fixé sans faire semblant de le faire taper. Ce harnais s'appelait `harnais_refus_http.mjs` jusqu'au 2026-10-16 ; son métier était depuis toujours d'exécuter la page, et la phase 9 lui a demandé des scénarios qui ne parlent pas de refus — un fichier « refus » qui éprouve une équipe serait un nom qui ment. `tests/test_securite_et_mise_en_page.py` va plus loin : il pilote un **vrai Chromium** sans interface (`tests/mise_en_page.mjs`, par `tests/chromium.mjs` que partage `tests/conversations.mjs` de la tranche B ; protocole DevTools par le WebSocket natif de Node, profil jetable) pour mesurer la mise en page à 390 et 1280 px — un DOM simulé n'a pas de géométrie. Il demande donc `chromium` (ou `CHROMIUM=<chemin>`) en plus de `node`. `node` n'est **pas** une dépendance du produit (`requirements.txt` reste à un paquet) et son absence **échoue** au lieu d'être sautée : un contrôle qui se saute se lit comme un vert, et ceux-ci sont les seuls qui regardent l'écran. Il tourne sur la VM et dans la CI (`ubuntu-latest` fournit `node`). Un lancement de Chromium qui n'aboutit pas est **relancé une fois**, et la relance est dite sur le flux d'erreurs (`tests/chromium.mjs`) : trois chutes de la CI sont tombées sur un navigateur **vivant mais muet** au bout des 30 s, sans qu'aucune page soit en cause — un binaire absent, lui, n'est pas relancé, rien ne changerait. Passé la connexion DevTools, plus rien n'est rejoué : un scénario qui échoue reste un échec.

`tests/test_saisie_et_copie.py` complète le harnais par ce qu'un DOM simulé **ne peut pas** montrer (phase 10, US-11 / US-20 / US-21). Le harnais dit que le champ de message est un `<textarea>` et que rien n'intercepte le clavier ni le collage ; il ne peut pas dire qu'**Entrée y insère vraiment une ligne** — c'est le navigateur qui le fait, pas le script de la page. Ce que la suite tient en CI, c'est donc ce qui se rejoue : la balise du champ qui **seule** permet un retour à la ligne, l'absence de tout gestionnaire sur ce champ, la phrase qui indique le geste d'envoi, l'absence de règle de style qui interdirait de sélectionner le fil, et le fait qu'une instruction de plusieurs lignes **part et revient au caractère près**. Le reste — l'insertion d'une ligne par Entrée, un vrai collage, un vrai `Ctrl+C` — se démontre dans Chromium, sur le vrai serveur, et se consigne au carnet de la phase avec ses relevés.

`tests/test_coffre_illisible.py` ne demande que Python, parce qu'elle interroge le serveur **en direct** : elle épingle qu'une panne du coffre — fiche d'agent mal formée, ou dossier des agents disparu — se solde par une **réponse** (un code, un corps, et le **nom du fichier fautif**) au lieu d'une connexion coupée sans un octet, sur `GET /agents` comme sur l'ouverture d'une session ou le lancement d'un tour. Elle éprouve aussi le filet d'erreur général par une panne **injectée** : une exception que personne n'a anticipée doit tout de même recevoir un 500, et non fermer la connexion.

`tests/test_fichiers_du_coffre.py` interroge elle aussi le serveur en direct, sur un coffre d'essai qu'elle écrit sous `/tmp` : elle épingle qu'aucune réponse ne sort de la racine — y compris par un lien symbolique qui pointe dehors, résolu **avant** le contrôle d'appartenance —, que la note relue est **intacte** (empreinte et date de modification, pas seulement son texte), qu'**aucune route n'écrit** (les verbes d'écriture sur les routes du coffre restent inconnues) et qu'aucun chemin de la machine n'apparaît dans une réponse ; côté plafond, elle ne le croit pas sur parole : la taille annoncée est rendue minuscule par un `os.path.getsize` délibérément menteur alors que le contenu dépasse le plafond d'**un octet** (2 Mio + 1), et le refus doit tomber quand même — il se tient **à la lecture**, pas sur une taille demandée avant ; côté panneau, elle rejoue la page sous `node` et vérifie qu'une copie impossible n'est pas annoncée comme faite, la page devant essayer l'API de copie **puis** l'ordre de copie avant de renoncer — ce second moyen, lui, ne se démontre que dans le navigateur, le simulateur n'ayant pas d'arbre DOM —, et que le geste « remonter » demande le **parent** rendu par le serveur, pas le dossier qu'on vient de quitter. Ce qu'elle **ne peut pas** montrer, comme la phase 10 : le DOM simulé n'a pas de moteur CSS. Elle vérifie donc que les règles du mode simple **existent et l'emportent** (`!important`), et la démonstration que la feuille gagne vraiment sur le `display: block` posé en ligne par le script s'est faite dans Chromium — où l'on a constaté que, sans `!important`, le panneau restait visible en mode simple. Le fait est au carnet de la phase 14.

`tests/test_terminal.py` n'a besoin que de Python, et c'est le point : elle n'interroge pas HTTP, elle prend le module du terminal par la main. Elle épingle qu'un vrai shell répond dans un vrai pseudo-terminal — ses octets reviennent, et son curseur ne rejoue pas deux fois la même sortie —, que le tampon est borné et le **dit** quand il a cédé du terrain, que la taille annoncée arrive jusqu'à `stty size`, qu'un `Ctrl+C` interrompt vraiment la commande qui tourne (code `130`, et pas seulement l'invite qui revient), qu'un `SIGINT` hérité n'est **pas** transmis au shell, et que `fermer()` tue le shell **et** l'enfant qui traîne, deux fois de suite sans lever. Ce qui l'a fait écrire n'est pas une idée préalable : dans Chromium, un `^C` rendait bien la main au shell en laissant la commande survivre derrière, et la cause — l'interface lancée par un `nohup … &`, donc `SIGINT` ignoré, hérité du shell et de ses commandes — ne se voyait que là. `tests/test_terminal_routes.py`, elle, monte le serveur et ouvre le terminal par ses routes : un seul terminal pour la page et non un par onglet, `201` la première fois puis `200`, la sortie qui descend en SSE avec un `curseur` et un `perdu`, quatre refus nommés pour une frappe (pas du texte, indéchiffrable, vide, au-delà de la borne), `404` dès que le shell est mort, et une fin de flux qui porte son code de sortie. `node tests/ecran_terminal.mjs` éprouve enfin l'émulateur d'écran **sans navigateur** : il lit le bloc entre deux bornes de `app.html` plutôt que d'en garder une copie, refuse de passer si ces bornes ont disparu, et vérifie les couleurs composées (`01;34` = gras **et** bleu, `31;41` = rouge sur fond rouge), une séquence coupée en deux par le découpage du flux, le cap de quatre cents lignes, la tabulation, et la traduction des touches en octets. Il ne remplace pas le navigateur : le DOM simulé n'a pas de moteur de rendu, et la démonstration que les couleurs arrivent vraiment à l'écran s'est faite dans Chromium.

`tests/test_nouveau_jeton.py` n'a besoin que de Python, et c'est le **script** qu'elle éprouve, pas une idée du script : elle en copie `lancer-obsia-ui.sh`, réécrit **ses réglages** pour un dossier, un port et une **unité jetable** — un réglage renommé fait échouer la suite bruyamment au lieu de la laisser passer à côté —, et le lance pour de vrai. Elle épingle que `nouveau-jeton` écrit un jeton de 43 caractères dans le **fichier commun chiffré** — par `sops set --value-stdin`, la valeur par l'entrée standard : le journal des appels du faux `sops` est relu pour prouver qu'**aucun argument** ne la porte —, qu'il **retire** du `.env` toutes les formes de la ligne (nue, `export …`, indentée) sans toucher au reste, ne laisse aucun fichier temporaire derrière, et affiche l'adresse complète prête à coller ; que le fichier commun **absent** est créé chiffré, en 0600, d'un premier chiffrement ; puis, par HTTP, que le serveur **relancé** accepte le nouveau jeton et refuse l'ancien — la preuve que le fichier a été relu, pas seulement réécrit — et que le jeton n'apparaît **ni** dans `data/serveur.log`, **ni** en clair dans le fichier chiffré, **ni** dans aucun argument consigné. Côté refus : un jeton court est signalé au lancement **sans être affiché ni remplacé**, un `.env` absent n'est pas créé, et des fins de ligne Windows arrêtent avant toute écriture, fichier intact octet pour octet. Et depuis que le lanceur pilote une unité systemd : `installer-unite` écrit une unité **sans aucun secret** (ni le jeton, ni sa ligne, ni la clé), le serveur vit dans **son propre cgroup** — celui de son unité, pas celui d'un autre service —, un `kill -9` du serveur ne le laisse pas mort (`systemctl` le relance, et l'interface répond à nouveau sur un pid neuf), `stop` arrête et `statut` dit la vérité, `lancer` sans l'unité installée **dit quoi faire** au lieu d'échouer en silence, et la bannière du journal porte son **horodatage**. Deux territoires : les épreuves de l'unité se sautent — en le disant — sans gestionnaire utilisateur systemd (un conteneur de CI, une image sans `systemctl`) ; les refus du lanceur (`.env` absent, fins de ligne Windows, usage), eux, tournent partout — un refus qui se saute n'est plus un refus.

`tests/test_migration_secrets.py` éprouve la commande qui range un `.env` déjà en service : `migrer-secrets`. Elle aussi copie le script et lui donne un faux `sops`, parce que ce qui compte ici n'est pas la commande mais l'ordre des gestes — et trois gardes s'éprouvent. Un fichier commun **existant** n'est jamais recréé : la valeur s'y ajoute par `sops set --value-stdin`, ses autres clés restent, et le journal du faux `sops` prouve qu'**aucun argument** ne porte une valeur. Une valeur lue **vide** **se saute**, en le disant, et sa ligne reste en place : une clé vide ne doit pas empêcher de verser un jeton valide — c'est exactement la configuration livrée, un `.env` copié de `.env.example` —, et l'épreuve le rejoue ; une autre épingle que l'exemple lui-même n'affecte **aucun** secret, même vide. Un nom **déjà** dans le fichier chiffré n'est pas réécrit (le fichier fait foi), seule la ligne périmée du `.env` s'en va. Le retrait, lui, n'a lieu qu'après une **relecture** des noms : avec un `sops` muet qui réussit sans écrire, la ligne reste en place et le message dit que le nom n'a pas été retrouvé — l'épreuve qui manquait aux commandes recopiées à la main. Les lignes commentées ne sont jamais lues comme des valeurs (rien à migrer, et c'est dit), mais elles partent avec les autres au retrait, forme nue, `export …`, indentée et commentée comprises, le reste du fichier gardé et ses droits resserrés. Aucune valeur n'apparaît sur la sortie, et le `.env` n'est écrit qu'une fois : par un fichier neuf renommé sur l'ancien.

La dernière ligne mesure la couverture — **≈ 91 % des instructions** de `obsia_ui/`, le 2026-10-22, à la tranche C1 de la phase 20 (entre 2397 et 2403 sur 2633 selon le passage, sur le même code — l'écart tient au tirage des suites ; le chiffre exact est celui de la sortie de la commande, pas celui d'une phrase), **plancher à 87 %** (le relevé d'origine arrondi au point inférieur : un plancher, pas un objectif). Ce rapport **ne dépend pas de la version de Python**, et c'est mesuré plutôt qu'espéré : le même arbre rend son compte sous 3.14 comme sous le 3.11 de la CI. Le dénominateur, lui, dépend du **code** — un relevé ancien comparé à un relevé neuf mesure un diff, et j'ai lu à tort un tel écart (777 contre 782) comme un effet de version avant de refaire le contrôle sur les deux interpréteurs ; de même, la phase 9 fait **monter** la couverture sans qu'on ait écrit un seul test « pour la couverture » : elle éprouve du code neuf (la présence des agents), et le dénominateur grandit avec lui. Son seuil n'est pas écrit dans le script : elle **lit** celui du tableau de `CONSTRAINTS.md`, sur la ligne qui la nomme, et dit dans sa sortie d'où elle le tient ; si elle ne peut pas le lire, elle refuse de mesurer au lieu d'en inventer un. Un seuil donné à la main (`--seuil 84`) reste possible, mais la commande imprime alors **les deux chiffres** dès qu'ils diffèrent — c'est la seule baisse qu'aucun diff ne montrerait. Elle sort en erreur sous le seuil, si la suite est rouge, **et** si elle n'a rien à mesurer. Coûts remesurés le 2026-10-18 sur la machine d'hébergement, après la phase 17, trois fois chacun (Python 3.14.7) : compilation ≈ 0,12 s, les vingt-trois scripts ≈ 36,0 s, l'émulateur ≈ 0,14 s, la couverture ≈ 41,1 s. La suite du **jeton**, ajoutée le 2026-10-19, coûte ≈ 3,3 s — trois mesures à 3,29, 3,29 et 3,28 s, sous le même 3.14.7 —, ce qui porte les vingt-quatre scripts à ≈ 39,3 s (36,0 s + 3,3 s : la remesure d'ensemble n'a pas été retenue, la VM portait en parallèle les suites d'une relecture). Ses nombres sont comptés, pas estimés : **huit** appels au script — sept scénarios, plus la relance de `nouveau-jeton` qui ré-exécute `lancer` —, dont **cinq** démarrages de serveur (les trois refus n'en démarrent aucun), et **sept** `stop`, un par test. C'est le prix de la preuve que `.env` est **relu**, pas seulement réécrit. La suite des **modes** (phase 17) a été retirée avec le mode simple (phase 20, tranche A) ; ses gardes utiles — la réouverture du fil, la largeur bornée à 390 px — vivent dans `tests/test_mode_simple_retire.py`. La suite de la voix coûte ≈ 2,1 s, et ce n'est pas du temps perdu : elle monte deux serveurs témoins et deux serveurs d'interface, sur trois configurations différentes. Les deux suites du terminal coûtaient ≈ 2,6 s et ≈ 1,1 s : la première ouvre de vrais shells dans de vrais pseudo-terminaux et les referme, la seconde monte le serveur et traverse les routes du terminal. Une mesure, enfin, ne valait que par la discipline des suites : celle de **« une panne du coffre se dit »** (PR #36) et celle de la **phase 14** laissaient leur serveur **vivant**, qui continuait de tracer après la fin du script, et le total variait d'une ligne d'un tirage à l'autre (1358 ou 1359) ; les deux l'arrêtent maintenant pour de bon — `shutdown`, `server_close` et `join` dans la suite neuve, `arreter()` avec vérification du fil mort dans l'ancienne — tandis que la suite de la **phase 10** arrêtait déjà les siens.

## État

La première version est fonctionnelle et couverte par les tests ci-dessus : plusieurs sessions actives en parallèle ; l'agent choisi parmi ceux du coffre ; deux fournisseurs au choix — toute API compatible OpenAI (llama-swap en local, OpenAI, OpenRouter, un serveur llama.cpp/vLLM…), ou un **agent en ligne de commande** piloté par le protocole ACP (`docs/ACP.md`) — avec le raisonnement replié à part quand le fournisseur le donne ; une demande d'agir d'un agent, transmise à l'écran et vérifiée **côté serveur** contre les zones autorisées du contrat du coffre, l'écriture restant à l'agent lui-même — l'interface ne transmet qu'un accord ou un refus, et n'écrit rien (phase 6, US-14). Le jugement (`obsia_ui/permissions.py`) : une **lecture** se demande partout, sauf les secrets, refusés d'office (éléments cachés, `/proc`, clés, fichiers de jetons…) ; une **écriture** se demande dans les zones du contrat (§7.3) et les worktrees de l'agent (`OBSIA_UI_WORKTREES`), et se refuse ailleurs ; un agent en lecture seule ne fait que lire et demander des commandes ; un accord ne vaut qu'une fois. **Limite** : seuls les chemins que l'agent nomme sont jugés — une commande (`cat ~/.ssh/…`) n'a pas de chemin, elle est montrée à l'écran et c'est l'humain qui la juge ; l'appairage du téléphone par QR code ; le fil complet des tours d'une session longue ; la délégation entre agents du coffre, sur des modèles différents.

L'interface visible est `obsia_ui/static/app.html` (sobre, sombre, polices auto-hébergées), conforme à `docs/DESIGN.md`.

**Le silence toléré d'un agent en ligne de commande** est de **300 s** : passé ce temps sans un mot du pont ACP, l'interface le dit injoignable (`docs/ACP.md`). `OBSIA_UI_DELAI_REPONSE` le règle, en secondes — 900 pour un gros modèle qui réfléchit longtemps, par exemple ; vide, c'est 300, et une valeur illisible, nulle ou infinie est refusée au démarrage en nommant la variable, comme `OBSIA_UI_DELAI_MODELE`. Pour un **fournisseur direct** (API compatible OpenAI), deux délais distincts : `OBSIA_UI_DELAI_MODELE` (45 s par défaut) borne le **silence en cours de réponse** ; `OBSIA_UI_DELAI_DEMARRAGE` (180 s par défaut) borne l'attente du **premier octet**, pour laisser un chargement à froid (swap llama-swap : décharger puis recharger un modèle, calage MTP compris) finir — il est refusé s'il est réglé plus court que le silence.

**La suite** — `docs/PLAN.md` compte dix-huit phases : les dix-sept premières sont livrées, la phase 18 (retours du test mobile du 2026-10-19) est ouverte.

## Licence

AGPL-3.0-or-later — texte complet dans [`LICENSE`](LICENSE).
