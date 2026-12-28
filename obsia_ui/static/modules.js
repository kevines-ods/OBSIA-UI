// --- Les modules et la disposition (phase 20, US-52 à US-55) ----------------
// Un module se déclare **une fois** : son identifiant, son titre, l'élément de la
// page qui le porte, **son chargeur** — ce qui remplit son contenu quand il
// arrive à l'écran, exigé (tranche C1) : ce qui charge un module vit avec lui,
// jamais dans un aiguillage central — et, s'il en a une, son entrée dans
// Configuration. Un `fermer` facultatif dit ce qu'il coupe quand il se range. La
// disposition dit ensuite où il vit : une disposition toute faite (des largeurs
// fixes) et, par colonne, la liste ordonnée de ses modules. Un module qu'elle ne
// place pas s'ouvre, depuis Configuration, dans le tiroir temporaire.
const MODULES = [];
// US-78 : les versions d'agent connues de la page, relues au panneau Agents ou
// après un changement de version (null : à relire).
let versionsConnues = null;
// US-83 : la version choisie en attente de « continuer ou vierge », et la
// conversation qu'elle vise.
let versionDemandee = null;
let sessionDemandee = null;
// Cadrage des versions d'agent (2026-12-09) : le modèle choisi dans le « + »
// en attente de la même question (`{outil, modele}`), et les modèles favoris
// connus de la page (null : à relire).
let modeleDemande = null;
let favorisConnus = null;
// Les cinq dispositions toutes faites (tranche C2, US-52) : preset → largeurs
// des colonnes en CSS grid. Pas de proportion sur mesure — les largeurs viennent
// des dispositions toutes faites, choisies d'avance.
const DISPOSITIONS_TOUTES_FAITES = {
  // Les conversations sur un quart, le fil sur le reste.
  "deux-fil-large": ["minmax(0, 1fr)", "minmax(0, 3fr)"],
  // Trois colonnes, le fil au centre, deux fois plus large.
  "trois-fil-centre": ["minmax(0, 1fr)", "minmax(0, 2fr)", "minmax(0, 1fr)"],
  // Trois colonnes égales.
  "trois-egales": ["minmax(0, 1fr)", "minmax(0, 1fr)", "minmax(0, 1fr)"],
  // Quatre colonnes égales.
  "quatre-egales": ["minmax(0, 1fr)", "minmax(0, 1fr)", "minmax(0, 1fr)", "minmax(0, 1fr)"],
  // Une seule colonne : le fil seul, l'écran épuré de l'ancien mode simple.
  "une-colonne-fil-seul": ["minmax(0, 1fr)"],
};
// Les titres des cinq dispositions, dans l'ordre du menu Apparence.
const TITRES_PRESETS = {
  "deux-fil-large": "Deux colonnes, fil large",
  "trois-fil-centre": "Trois colonnes, fil au centre",
  "trois-egales": "Trois colonnes égales",
  "quatre-egales": "Quatre colonnes égales",
  "une-colonne-fil-seul": "Une colonne, le fil seul",
};
// Le placement par défaut de chaque preset : où va chaque module quand on
// applique le preset. Le fil a toujours sa place réservée (la colonne la plus
// large, ou la seule) ; les conversations à gauche quand il y a de la place.
// C'est ce placement qui s'applique quand on change de preset — pas la
// troncature de l'ancienne disposition (relecture #84, S1 : le fil atterrissait
// dans la colonne étroite après « une colonne, le fil seul »).
const PLACEMENT_PAR_DEFAUT = {
  "deux-fil-large": [["conversations"], ["fil"]],
  "trois-fil-centre": [["conversations"], ["fil"], []],
  "trois-egales": [["conversations"], ["fil"], []],
  "quatre-egales": [["conversations"], ["fil"], [], []],
  "une-colonne-fil-seul": [["conversations", "fil"]],
};
const DISPOSITION_PAR_DEFAUT = { preset: "deux-fil-large", colonnes: [["conversations"], ["fil"]] };
let dispositionCourante = DISPOSITION_PAR_DEFAUT;
// La dernière disposition posée jusqu'au bout : `coque.js` reprend celle qui ne l'a pas été.
let dispositionPosee = null;
// US-69 (phase 24, tranche E4) : le module Conversations est rétractable —
// ce drapeau dit s'il est replié (contenu caché, barre d'en-tête visible).
let conversationsRetractees = false;

function moduleDe(id) { return MODULES.find((m) => m.id === id); }

// Le titre d'un module pour un message à l'utilisateur, ou son identifiant
// quand il n'est pas (encore) déclaré.
function titreModule(id) {
  const m = moduleDe(id);
  return m ? m.titre : id;
}

function declarerModule(module) {
  if (typeof module.charger !== "function") {
    throw new Error(`module « ${module.id} » déclaré sans chargeur : le registre le refuse`);
  }
  if (module.entree && !GROUPES_DU_MENU[module.groupe || "reglage"]) {
    throw new Error(`module « ${module.id} » : groupe « ${module.groupe} » inconnu (travail ou reglage)`);
  }
  if (moduleDe(module.id)) return;
  MODULES.push(module);
  if (!module.entree) return;
  // Son entrée dans Configuration naît ici, et nulle part ailleurs, avec le
  // seul geste qui vaille pour tous : basculer le module dans le tiroir.
  const bouton = document.createElement("button");
  bouton.id = module.bouton || `bouton-${module.id}`;
  bouton.type = "button";
  bouton.setAttribute("aria-pressed", "false");
  bouton.textContent = module.titre;
  bouton.dataset.titre = module.titre;
  bouton.onclick = () => basculerModule(module.id);
  // Deux groupes (DESIGN §1 bis, étape 3) : « Pendant le travail » ou
  // « Réglés une fois ». Sans `groupe`, une entrée va sous « Réglés une fois » ;
  // une valeur inconnue est refusée plutôt que rangée au hasard. Dans un
  // groupe, l'ordre est celui de la déclaration.
  const conteneur = document.getElementById(GROUPES_DU_MENU[module.groupe || "reglage"]) || document.getElementById("menu-configuration");
  conteneur.appendChild(bouton);
}
const GROUPES_DU_MENU = { travail: "groupe-travail", reglage: "groupe-reglages" };

// Placé : enfant direct d'une colonne. Le tiroir vit lui-même dans la colonne
// du fil — y être ne fait pas un module placé.
function estPlace(module) {
  const el = document.getElementById(module.element);
  return !!el && !!el.parentElement && el.parentElement.classList.contains("colonne");
}

// Ranger un module : le cacher et couper ce qu'il dit couper. Le seul chemin —
// l'entrée, le ✕ ou Échap du tiroir, la disposition qui le renvoie au tiroir :
// trois gestes qui rangent, un seul état (relecture #74, constat 2).
function rangerModule(module) {
  const el = document.getElementById(module.element);
  module.ouvert = false;
  if (el) el.style.display = "none";
  if (module.fermer) module.fermer();
}

// Charger un module affiché, sous garde. Seul le geste décide de l'affichage :
// aucun chargeur n'écrit `display` (relecture #74, constat B). Si le module a
// été rangé pendant que la réponse était en vol, ce que le chargeur a ouvert
// tard — le flux du terminal — est coupé à l'arrivée : c'est l'**intention**
// courante qui compte, pas le nombre de gestes (constat A). `fermer` peut donc
// passer deux fois pour un rangement — une fois au geste, une fois à l'arrivée ;
// il doit le supporter.
function chargerSousGarde(module) {
  module.ouvert = true;
  return Promise.resolve(module.charger()).then((r) => {
    if (!module.ouvert && module.fermer) module.fermer();
    return r;
  });
}

// Ouvrir un module : l'afficher, puis le charger sous garde.
function ouvrirModule(module) {
  const el = document.getElementById(module.element);
  if (el) el.style.display = "block";
  return chargerSousGarde(module);
}

// Le geste d'une entrée. Un module placé vit dans sa colonne : on l'amène sous
// les yeux, on ne le ferme pas — c'est le retirer de la disposition qui le fait
// partir (tranche C2). Un module en tiroir s'ouvre — chargé — ou se range.
function basculerModule(id) {
  const module = moduleDe(id);
  const el = module && document.getElementById(module.element);
  if (!el) return undefined;
  if (estPlace(module)) {
    if (el.scrollIntoView) el.scrollIntoView({ block: "nearest" });
    return undefined;
  }
  if (el.style.display === "block") return rangerModule(module);
  return ouvrirModule(module);
}

// Les chargeurs sont appelés au geste, jamais à la déclaration : les fonctions
// qu'ils nomment sont définies plus bas dans la page.
for (const m of [
  { id: "conversations", titre: "Conversations", element: "panneau-gauche", charger: () => chargerSessions() },
  { id: "fil", titre: "Le fil", element: "module-fil", charger: () => rafraichir() },
  // L'ordre des entrées (DESIGN §1 bis, étape 3, 2026-12-09) : d'abord ce
  // qu'on touche pendant le travail, puis ce qu'on règle une fois.
  // Rien à charger : les réglages du contexte gardent leurs propres gestes.
  { id: "contexte", titre: "Contexte", element: "contexte", entree: true, groupe: "travail", charger: () => undefined },
  { id: "agents", titre: "Agents", element: "agents", entree: true, groupe: "travail", charger: () => chargerVersions() },
  // Cadrage 2026-11-06 : entrée Configuration à part, sa propre page.
  { id: "sous-agents", titre: "Sous-agents", element: "sous-agents", entree: true, groupe: "travail", charger: () => chargerSousAgents() },
  // O4b (US-116) : le modèle de l'orchestrateur et ce qu'il propose.
  { id: "orchestrateur", titre: "Orchestrateur", element: "orchestrateur", entree: true, groupe: "travail", charger: () => chargerOrchestrateur() },
  // 2026-11-16 : les services de la voix, réglés depuis l'écran.
  { id: "voix-reglages", titre: "Voix", element: "voix-reglages", entree: true, groupe: "travail", bouton: "bouton-voix", charger: () => chargerReglagesVoix() },
  { id: "fichiers", titre: "Fichiers", element: "fichiers", entree: true, groupe: "travail", charger: () => ouvrirCoffre() },
  // Le terminal est un module (décision du 2026-10-21) : l'ouvrir lance son
  // shell et rejoue l'écran ; se ranger coupe le flux, jamais le shell.
  { id: "terminal", titre: "Terminal", element: "terminal", entree: true, groupe: "travail", charger: () => terminalOuvrir(), fermer: () => terminalCouperFlux() },
  { id: "fournisseurs", titre: "Fournisseurs", element: "fournisseurs", entree: true, groupe: "reglage", charger: () => chargerFournisseurs() },
  { id: "mcp", titre: "MCP", element: "mcp", entree: true, groupe: "reglage", charger: () => chargerMcp() },
  { id: "appairage", titre: "Appairer", element: "appairage", entree: true, groupe: "reglage", bouton: "bouton-appairer", charger: () => chargerAppairage() },
  // Retour de test du 2026-12-11 : au téléphone, rien ne disait où installer l'application.
  { id: "installation", titre: "Installer l'application", element: "installation", entree: true, groupe: "reglage", bouton: "bouton-installer", charger: () => chargerInstallation() },
  // Cadrage du menu « Mise à jour », U1 : la version en service, en lecture seule.
  { id: "mise-a-jour", titre: "Mise à jour", element: "mise-a-jour", entree: true, groupe: "reglage", charger: () => chargerMiseAJour() },
  // Cadrage du menu « Tests » : l'unité des suites, lue depuis l'écran (état, demande).
  { id: "tests", titre: "Tests", element: "tests", entree: true, groupe: "reglage", charger: () => chargerTests() },
  { id: "chantiers", titre: "Chantiers", element: "chantiers", charger: () => chargerChantiers() },
  // US-87 : pas d'entrée de menu — il s'ouvre depuis la liste des carnets d'un chantier.
  { id: "carnet", titre: "Carnet", element: "carnet", charger: () => chargerCarnet() },
  // US-125 (M7) : pas d'entrée de menu — elle s'ouvre depuis « Projets en attente ».
  { id: "projet", titre: "Projet", element: "page-projet", charger: () => chargerPageProjet() },
]) declarerModule(m);

const GRAND_ECRAN = matchMedia("(min-width: 900px)");

// Range les modules d'après une disposition. Sous 900 px, un module à la fois
// (US-54) : le fil seul à l'écran, les conversations derrière ☰, le reste dans
// le tiroir. Un module placé garde ses gestes : il change de place, pas de nature.
// US-69 (phase 24, tranche E4) : quand les conversations sont rétractées,
// la colonne qui les porte est réduite à une barre étroite (48 px) pour que
// le fil prenne visuellement la première colonne — le panneau reste visible
// (sa barre d'en-tête), seul son contenu est caché. Le module « conversations »
// reste dans sa colonne : on ne le retire pas, on réduit la piste.
// 2026-11-18 (retour de Kev) : le tiroir des modules s'ouvrait toujours dans
// la colonne du fil, qu'il coupait en deux — même quand la disposition garde
// une colonne libre à droite. Sur grand écran, s'il existe une colonne **après**
// celle du fil, le tiroir se pose par-dessus la dernière : il ne masque que les
// modules qui y vivent, et le fil garde sa largeur. Sinon (deux colonnes, fil
// seul, téléphone), il reste dans la colonne du fil, comme avant.
function placerLeTiroir(conteneur, tiroirs, fil) {
  conteneur.querySelectorAll(".colonne.porte-tiroir").forEach((c) => c.classList.remove("porte-tiroir"));
  const colonnes = [...conteneur.querySelectorAll(":scope > .colonne")];
  const iFil = colonnes.findIndex((c) => c.contains(fil));
  const derniere = colonnes[colonnes.length - 1];
  if (GRAND_ECRAN.matches && iFil >= 0 && colonnes.length - 1 > iFil) {
    derniere.classList.add("porte-tiroir");
    if (tiroirs.parentElement !== derniere) derniere.appendChild(tiroirs);
  } else if (tiroirs.parentElement !== fil) {
    fil.appendChild(tiroirs);
  }
  // Déplacer le tiroir ne réveille pas `accorder()` (rien ne change dans son
  // contenu) : le partage du fil se recalcule ici, sinon il resterait celui
  // de l'ancienne place.
  fil.classList.toggle("tiroir-ouvert", tiroirs.classList.contains("ouvert") && tiroirs.parentElement === fil);
}

function appliquerDisposition(disposition) {
  dispositionCourante = disposition;
  // US-69 : si les conversations sont rétractées, le panneau reste dans sa
  // colonne mais celle-ci est réduite à une barre étroite (48 px) — le fil
  // occupe alors visuellement la première colonne. Si d'autres modules
  // partagent la colonne, elle garde sa largeur normale.
  let largeurs = DISPOSITIONS_TOUTES_FAITES[disposition.preset] || DISPOSITIONS_TOUTES_FAITES["deux-fil-large"];
  if (conversationsRetractees) {
    largeurs = largeurs.map((largeur, i) => {
      const colonne = disposition.colonnes[i] || [];
      // Réduire la colonne si elle ne contient que « conversations ».
      if (colonne.length === 1 && colonne[0] === "conversations") return "48px";
      return largeur;
    });
  }
  const conteneur = document.getElementById("disposition");
  const tiroirs = document.getElementById("tiroirs");
  const fil = document.getElementById("module-fil");
  const gauche = document.getElementById("panneau-gauche");
  const places = new Set();
  const arrivants = [];
  // Un élément détaché perd son défilement (2026-11-20) : le fil d'un chantier
  // à disposition propre se rouvrait au tout début. Sa place se relève avant
  // le déplacement et se rend après — en bas s'il y était.
  const zoneFil = document.getElementById("zone-fil");
  const filEnBas = zoneFil.scrollHeight - zoneFil.scrollTop - zoneFil.clientHeight < 8;
  const filHaut = zoneFil.scrollTop;
  // Les modules sortent de leurs colonnes **avant** que celles-ci ne partent :
  // retirer une colonne emporterait les modules qu'elle porte hors de la page.
  conteneur.querySelectorAll(".colonne").forEach((c) => {
    while (c.firstElementChild) conteneur.appendChild(c.firstElementChild);
    c.remove();
  });
  if (GRAND_ECRAN.matches) {
    conteneur.style.gridTemplateColumns = largeurs.join(" ");
    largeurs.forEach((_, i) => {
      const colonne = document.createElement("div");
      colonne.className = "colonne";
      colonne.dataset.colonne = String(i);
      // FAIBLE 4 (relecture #90) : quand le panneau est rétracté, sa ligne
      // dans la grille passe à 48 px — les autres modules de la colonne (le
      // fil) récupèrent la hauteur, au lieu de laisser une bande vide.
      const idsColonne = disposition.colonnes[i] || [];
      if (conversationsRetractees && idsColonne.includes("conversations")) {
        colonne.style.gridTemplateRows = idsColonne
          .map((id) => (id === "conversations" ? "48px" : "minmax(0, 1fr)"))
          .join(" ");
      }
      for (const id of idsColonne) {
        const m = moduleDe(id);
        const el = m && document.getElementById(m.element);
        if (!el || places.has(id)) continue;
        // Un module qui arrive à l'écran depuis le tiroir est chargé (8.4) ;
        // il est affiché par la disposition, pas par un geste.
        if (el.style.display === "none" || el.parentElement === tiroirs) arrivants.push(m);
        // Le filet de l'ancien `!important` : tout panneau placé est affiché,
        // qu'il ait une entrée ou non (relecture #74, constat 4).
        if (id !== "conversations" && id !== "fil") el.style.display = "block";
        el.classList.add("module");
        el.dataset.module = id;
        colonne.appendChild(el);
        places.add(id);
      }
      conteneur.appendChild(colonne);
    });
  } else {
    conteneur.style.gridTemplateColumns = "";
    conteneur.appendChild(gauche);
    conteneur.appendChild(fil);
    places.add("fil");
  }
  // Ce qui n'est pas placé rentre au tiroir, fermé.
  for (const m of MODULES) {
    if (places.has(m.id) || m.id === "fil" || m.id === "conversations") continue;
    const el = document.getElementById(m.element);
    if (!el || el.parentElement === tiroirs) continue;
    el.classList.remove("module");
    if (el.style.display !== "none") rangerModule(m);
    tiroirs.appendChild(el);
  }
  if (!places.has("conversations")) {
    // US-70 : le serveur refuse une disposition sans « conversations », mais
    // si elle arrive (page seule), le panneau reste dans le conteneur.
    gauche.classList.remove("module");
    if (gauche.parentElement !== conteneur) conteneur.appendChild(gauche);
  }
  if (!places.has("fil")) conteneur.appendChild(fil);
  placerLeTiroir(conteneur, tiroirs, fil);
  zoneFil.scrollTop = filEnBas ? zoneFil.scrollHeight : filHaut;
  // Après le placement, pour qu'un chargeur trouve son module en place ; en
  // microtâche (une promesse résolue), pour que les fonctions qu'il appelle soient prêtes au premier
  // passage, quand la page n'a pas fini de se lire.
  // Un module retiré entre-temps par une autre disposition n'est pas chargé.
  Promise.resolve().then(() => arrivants.filter((m) => estPlace(m)).forEach((m) => chargerSousGarde(m)));
  // US-71 : la reconstruction des colonnes perd la classe `fichier-ouvert` ;
  // la reposer si un fichier est ouvert (les modules viennent d'être placés).
  appliquerEtatFichierOuvert();
  // Enquête du filet (2026-11-13) : toute application d'une disposition re-marque
  // le menu Apparence. Avant, seule la relecture de session marquait — une
  // application tardive (le défaut du démarrage, une relecture en retard) laissait
  // le bouton coché contredire l'écran. Ici, la coche suit l'appliqué par
  // construction : aucune application ne peut passer sans que le menu suive.
  if (typeof rafraichirMenuApparence === "function") rafraichirMenuApparence();
  dispositionPosee = disposition;
}

