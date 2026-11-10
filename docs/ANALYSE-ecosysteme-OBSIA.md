# Analyse de l'écosystème OBSIA — synthèse

> Synthèse de l'analyse en profondeur des quatre dépôts (`OBSIA-atelier`,
> `OBSIA`, `OBSIA-UI`, `ObsiaUi`), menée sur les arbres locaux de `main`.
> Document de travail : il constate, il ne décide pas.
>
> **Chiffres mesurés le 2026-11-10** : `app.js` 3 838 lignes, Python hors tests
> 14 187, `delegation.py` + `sous_agents.py` 1 105, `serveur/` 4 048, 162
> fichiers dans `tests/`. Ils vieilliront : c'est la mesure datée qui fait foi,
> pas le nombre.

## 1. Cartographie de l'écosystème

| Dépôt | Rôle | État |
|---|---|---|
| **OBSIA-atelier** | L'atelier privé : version de développement, `brouillon/`, features non publiées (équipe, délégation, secrets-solutions) | Actif |
| **OBSIA** | La distribution publique, dérivée de l'atelier par `scripts/publier.py` (flux à sens unique, fenêtre de validation) | Actif |
| **OBSIA-UI** | L'interface web Python qui connaît le coffre — remplace AionUi | Très actif, ≈ 18 000 lignes Python + JS, 162 fichiers de test |
| **ObsiaUi** (Rust/Tauri) | Première tentative d'interface native — gelée, conservée comme expérience | Figé, documenté comme tel |

Le flux est sain : **atelier → OBSIA** (publication filtrée, avec garde
anti-fuite sur les *valeurs* : IP, clés, jetons), et **OBSIA-UI lit le coffre
sans jamais le redéfinir**. Le coffre reste la seule source de vérité ;
l'interface reste remplaçable — preuve vécue : ObsiaUi a pu être gelé sans
rien casser.

## 2. OBSIA (le coffre) — ce qui est solide

- **Contrat central** (`IA/system/VAULT-CONTRACT.md`, ≈ 450 lignes, dont un
  noyau plafonné à 3 950 mots — il est à 3 943) : noyau autoritaire +
  annexes non contraignantes. La règle « toute règle qu'on peut enfreindre
  sans avoir rien chargé est au noyau » est une discipline remarquable.
- **Frontmatter strict** (`schema: 1`) comme frontière machine ;
  `verifier_coffre.py` rejette concrètement les défauts (name ≠ fichier,
  listes en chaîne, agents déclarant des skills absents…).
- **Zéro dépendance** : stdlib Python uniquement, `unittest` jamais `pytest` —
  cohérent avec le profil « connaissances de codage modestes ».
- **Robustesse des dates** : la suite tournée à 6 dates (dont 2028-02-29) a
  déjà attrapé un vrai bug (tolérance de bascule rouge au 2027-01-01).
- **Séparation outil/mémoire** : `OBSIA/` ne contient aucune mémoire ; mise à
  jour sans toucher aux notes, qui vivent dans leur propre Git.

### Points faibles / risques

1. **L'atelier a pris de l'avance sur la distribution** :
   `orchestration-equipe`, `contrat-delegation`, `secrets-solutions.md`,
   `equipe.md` n'existent que côté atelier. Plus la fenêtre s'allonge, plus
   la publication devient une grosse migration. → Publier plus souvent, par
   petits lots.
2. **Couplage au français littéral** : les scripts lisent les noms de
   dossiers (`0-EN-VRAC`, …) littéralement — assumé et documenté, mais un
   `schema: 2` avec alias sera nécessaire avant toute internationalisation.
3. **Le serveur MCP maison** (`serveur/`, ~4 000 lignes) est la partie la
   plus codeuse et la plus critique (écriture dans les notes) : un test de
   corruption partielle (écriture interrompue) y serait utile.
4. **Documentation très longue** : chaque README mélange usage, installation,
   contribution et journal de décisions. → Séparer « manuel d'usage » (1 page)
   et « journal » (déjà `HISTORIQUE.md`).

## 3. OBSIA-UI — analyse du code

**Architecture** : `http.server.ThreadingHTTPServer` stdlib, une seule
dépendance (`segno`), aucun build front (`app.js` 3 838 lignes vanilla),
serveur découpé en domaines (`gestionnaire/`), fournisseurs ACP
(`claude`, `opencode`, `vibe` via ponts distincts) + OpenAI-compat.

### Ce qui est très bien

- **`agents_cli.py`** : trois états distingués (installé-pilotable /
  installé-sans-pont / manquant), détection relue à chaque appel, ponts
  testés en empoisonnant le binaire. Le rechargement à chaud sans
  redémarrage est la bonne décision.
- **Sécurité cohérente** : jeton exigé sur chaque requête de données, page
  servie sans jeton mais sans donnée, test depuis une adresse *non locale*
  réelle, `X-Frame-Options: DENY`, secrets sops+age à deux fichiers avec
  témoin nominatif anti-collision.
- **Le plancher de couverture** (`CONSTRAINTS.md`) : refus de baisser un
  chiffre pour passer au vert, et aveu documenté de la mesure fausse en CI
  avant correction — une culture d'intégrité rare.
- **162 fichiers de test**, dont des tests de page réels (Chromium) — le JS
  n'est pas compté par le compteur d'instructions, et c'est *dit*.

### Points à améliorer, par priorité

1. **`app.js` monolithique (3 838 lignes)** — le module `MODULES`/disposition
   (phase 20) a commencé le découpage : chaque module porte son chargeur.
   → Continuer ce mouvement : un fichier JS par module, chargé à l'arrivée
   à l'écran (imports dynamiques natifs, sans build step). La plus grosse
   dette du projet.
2. **Couplage document↔code** : les commentaires citent encore d'anciens
   numéros d'US (reliquat reconnu dans `STACK.md`). → Un script de
   vérification des renvois `US-n`, sur le patron de `verifier_dates.py`.
3. **La couverture mesure le Python, pas le JS** (~20 % du code, 100 % de
   l'interaction). → Un plancher « tests de page par module UI » plutôt
   qu'un pourcentage.
4. **Tests nommés par phase** (`phase24e4.mjs`, `phase27_us84.mjs`) :
   lisibles aujourd'hui, illisibles dans un an. → Renommer vers le
   comportement testé (mouvement déjà entamé côté `.py`).
5. **`ThreadingHTTPServer`** : tient pour un utilisateur solo. Ne pas y
   toucher tant que l'usage reste « un utilisateur + téléphone sur
   tailnet » — c'est explicitement hors cadrage, et `STACK.md` a raison
   de le dire.

## 4. L'écosystème vu ensemble — les vraies pistes

**a) OBSIA-UI devient le harness de référence.** La piste n'est pas « faire
ce que fait AionUi », mais **ce qu'AionUi ne peut pas faire** : chantiers,
équipes en fichiers relisibles, carnet de session longue, seuil de contexte.
C'est déjà la direction prise ; le cadrage le dit explicitement.

**b) Un seul schéma de délégation, deux implémentations.** L'atelier a
`contrat-delegation.md` (ticket/compte rendu vers sous-agent *et* vers
membre d'équipe) ; OBSIA-UI a `delegation.py` + `sous_agents.py`
(1 105 lignes). Vérifier que les deux parlent le même format de ticket —
sinon l'interface et le coffre divergent silencieusement. **Contrôle
prioritaire.**

**c) Le mode simple supprimé (2026-10-21) mais les US-35/US-1 le citent
encore** dans le CADRAGE, avec amendement. Un nettoyage éviterait de coder
contre un mode mort.

**d) Publication atelier→public : cadence.** L'écart actuel (équipe,
délégation, secrets) est le plus gros jamais accumulé. Publier avant
d'ajouter.

**e) Documentation d'entrée.** OBSIA a son `GETTING-STARTED.md` ; OBSIA-UI
ne l'a pas. Un guide de démarrage par dépôt + renvoyer le reste vers
`docs/`.

## 5. Synthèse

L'écosystème est **architecturalement sain** : séparation nette
outil/mémoire/interface, contrat autoritaire, tests de discipline (dates,
fuites, pare-feu réel), licence AGPL cohérente avec l'ambition. Les
faiblesses sont des dettes de croissance, pas des défauts de conception :
`app.js` monolithique, avance de l'atelier sur la publication, couverture JS
non mesurée, tests nommés par phase.

Axes de travail recommandés, par ordre :
1. Aligner le format de délégation entre le coffre et l'interface (b).
2. Publier l'atelier (d) avant d'ajouter de nouvelles features.
3. Cadre le courrier inter-agents — voir le cadrage compagnon
   (`CADRAGE-courrier-inter-agents.md`) qui complète cette analyse.
4. Découpage de `app.js` (3.1), à cadence régulière plutôt qu'en bloc.
