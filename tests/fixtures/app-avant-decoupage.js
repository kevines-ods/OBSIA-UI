// Le script de la page (obsia_ui/static/app.html), servi sans jeton à /app.js.
const params = new URLSearchParams(location.search);
let jeton = params.get("token") || localStorage.getItem("obsia_ui_token") || "";
if (jeton) localStorage.setItem("obsia_ui_token", jeton);
// Le jeton quitte l'adresse dès qu'il est lu (US-47) : une capture d'écran,
// l'historique ou un partage de lien ne le montrent plus. Il reste dans le
// stockage local, d'où la page le relit.
if (params.has("token")) {
  params.delete("token");
  const reste = params.toString();
  history.replaceState(null, "", location.pathname + (reste ? "?" + reste : "") + location.hash);
}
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
  document.getElementById("menu-configuration").appendChild(bouton);
}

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
  // Rien à charger : les réglages du contexte gardent leurs propres gestes.
  { id: "contexte", titre: "Contexte", element: "contexte", entree: true, charger: () => undefined },
  { id: "mcp", titre: "MCP", element: "mcp", entree: true, charger: () => chargerMcp() },
  { id: "equipes", titre: "Équipes", element: "equipes", entree: true, charger: () => chargerEquipes() },
  { id: "agents", titre: "Agents", element: "agents", entree: true, charger: () => chargerVersions() },
  // Cadrage 2026-11-06 : entrée Configuration à part, sa propre page.
  { id: "sous-agents", titre: "Sous-agents", element: "sous-agents", entree: true, charger: () => chargerSousAgents() },
  { id: "appairage", titre: "Appairer", element: "appairage", entree: true, bouton: "bouton-appairer", charger: () => chargerAppairage() },
  { id: "fournisseurs", titre: "Fournisseurs", element: "fournisseurs", entree: true, charger: () => chargerFournisseurs() },
  // Le terminal est un module (décision du 2026-10-21) : l'ouvrir lance son
  // shell et rejoue l'écran ; se ranger coupe le flux, jamais le shell.
  { id: "terminal", titre: "Terminal", element: "terminal", entree: true, charger: () => terminalOuvrir(), fermer: () => terminalCouperFlux() },
  { id: "fichiers", titre: "Fichiers", element: "fichiers", entree: true, charger: () => ouvrirCoffre() },
  { id: "chantiers", titre: "Chantiers", element: "chantiers", charger: () => chargerChantiers() },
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
  // Après le placement, pour qu'un chargeur trouve son module en place ; en
  // microtâche (une promesse résolue), pour que les fonctions qu'il appelle soient prêtes au premier
  // passage, quand la page n'a pas fini de se lire.
  // Un module retiré entre-temps par une autre disposition n'est pas chargé.
  Promise.resolve().then(() => arrivants.filter((m) => estPlace(m)).forEach((m) => chargerSousGarde(m)));
  // US-71 : la reconstruction des colonnes perd la classe `fichier-ouvert` ;
  // la reposer si un fichier est ouvert (les modules viennent d'être placés).
  appliquerEtatFichierOuvert();
}

// --- Le menu Apparence (tranche C2, US-52) --------------------------------
// Choisir une disposition toute faite, placer, déplacer, retirer et ordonner
// les modules — au clavier aussi, sans glisser-déposer obligatoire. Le réglage
// s'applique tout de suite et est enregistré au serveur (dossier de données,
// jamais le coffre — critère 16).

// Le preset courant.
function presetCourant() { return dispositionCourante.preset; }

// Appliquer un preset : les largeurs changent. Les modules déjà placés gardent
// leur colonne quand elle existe encore dans le nouveau preset ; les autres
// suivent le placement par défaut du preset (relecture #84, S1 : avant, la
// troncature de l'ancienne disposition envoyait le fil dans la colonne étroite
// après « une colonne, le fil seul »). Le fil est toujours placé, à sa place
// réservée par le preset. Les modules dont la colonne disparaît partent au
// tiroir — et c'est dit (relecture #84, M4 : avant, ils disparaissaient sans un
// mot). Le message part **après** l'enregistrement, pas dans le corps : sinon
// « tenter » le lèverait à l'aboutissement du POST, avant qu'on ait pu le lire
// (relecture #84, 2e passe, M4-bis).
//
// Retourne { promesse, auTiroir } : la promesse d'enregistrement, et la liste
// des modules partis au tiroir — vide si aucun. L'appelant (le clic du menu)
// annonce après l'aboutissement ; un appel direct (console) reçoit la liste.
function appliquerPreset(preset) {
  if (!DISPOSITIONS_TOUTES_FAITES[preset]) {
    throw new Error(`Disposition inconnue : « ${preset} ».`);
  }
  const nbColonnes = DISPOSITIONS_TOUTES_FAITES[preset].length;
  const defaut = PLACEMENT_PAR_DEFAUT[preset];
  // Partir du placement par défaut du preset, puis réintégrer les modules
  // déjà placés qui tiennent dans une colonne du nouveau preset. Exception :
  // « une colonne, le fil seul » épure l'écran — le preset ne garde que le fil
  // et les conversations (obligatoires, US-70), les autres modules placés
  // partent au tiroir (et c'est annoncé, M4).
  const reintegrer = preset !== "une-colonne-fil-seul";
  const colonnes = defaut.map((c) => [...c]);
  const places = new Set(colonnes.flat());
  const auTiroir = [];
  for (const [i, colonne] of (dispositionCourante.colonnes || []).entries()) {
    for (const id of colonne) {
      if (places.has(id)) continue;
      // Le fil a sa place réservée par le preset : on ne le déplace pas.
      if (id === "fil") continue;
      if (!reintegrer || i >= nbColonnes) { auTiroir.push(id); continue; }
      colonnes[i].push(id);
      places.add(id);
    }
  }
  const nouvelle = { preset, colonnes };
  appliquerDisposition(nouvelle);
  return { promesse: enregistrerDisposition(nouvelle), auTiroir };
}

// Annonce les modules partis au tiroir. Deux motifs : « une colonne, le fil
// seul » épure l'écran par choix (ce n'est pas un manque de colonnes), les
// autres presets manquent réellement de colonnes (relecture #84, 2e passe,
// N2-bis : avant, le même message « n'a pas assez de colonnes » couvrait les
// deux cas, et invitait à « réparer » un preset qui fait exactement ce qu'il
// dit). Pour le preset épuré, on ne propose pas de replacer : le prochain clic
// sur le même preset repurgerait le module (relecture #84, 3e passe).
function annoncerTiroir(preset, auTiroir) {
  if (!auTiroir.length) return;
  const titres = auTiroir.map(titreModule).join(", ");
  const verbe = auTiroir.length > 1 ? "partent" : "part";
  if (preset === "une-colonne-fil-seul") {
    annoncerRefus("La disposition « " + (TITRES_PRESETS[preset] || preset)
      + " » ne garde que le fil et les conversations : " + titres + " " + verbe + " au tiroir.");
  } else {
    annoncerRefus("La disposition « " + (TITRES_PRESETS[preset] || preset)
      + " » n'a pas assez de colonnes : " + titres + " " + verbe + " au tiroir."
      + " Replacez-les depuis le menu Apparence.");
  }
}

// Placer un module dans une colonne, à une position. Refuse un module inconnu.
async function placerModule(id, colonne, position) {
  const module = moduleDe(id);
  if (!module) {
    throw new Error(`Module inconnu : « ${id} ». Choisissez parmi ceux déclarés.`);
  }
  const nbColonnes = DISPOSITIONS_TOUTES_FAITES[dispositionCourante.preset].length;
  if (colonne < 0 || colonne >= nbColonnes) {
    throw new Error(`Colonne ${colonne + 1} inexistante : « ${dispositionCourante.preset} » en porte ${nbColonnes}.`);
  }
  // Retirer le module de sa colonne actuelle, puis l'insérer à la position.
  // Une position absente, NaN ou négative place en tête (relecture #84, F7 :
  // avant, `splice(NaN)` insérait en tête sans un mot, `splice(-3)` à 3 du bout).
  const positionEncadree = Math.max(0, Math.floor(Number(position) || 0));
  const colonnes = dispositionCourante.colonnes.map((c) => c.filter((m) => m !== id));
  colonnes[colonne].splice(Math.min(positionEncadree, colonnes[colonne].length), 0, id);
  const nouvelle = { preset: dispositionCourante.preset, colonnes };
  appliquerDisposition(nouvelle);
  return enregistrerDisposition(nouvelle);
}

// Retirer un module de la disposition : il part au tiroir, fermé.
async function retirerModule(id) {
  // Le fil ne se retire jamais.
  if (id === "fil") {
    throw new Error("Le fil est obligatoire : la conversation ne disparaît jamais sans un mot.");
  }
  // US-70 (phase 24, tranche E4) : le module Conversations est obligatoire
  // aussi — le suivi des conversations ne disparaît jamais sans un mot.
  if (id === "conversations") {
    throw new Error("Le module Conversations est obligatoire : le suivi des conversations ne disparaît jamais sans un mot. Utilisez le bouton ▾ pour le rétracter.");
  }
  // Refuser un module absent de la disposition (relecture #84, F8 : avant,
  // retirer un module non placé écrivait une disposition inchangée, sans un mot).
  const present = (dispositionCourante.colonnes || []).some((c) => c.includes(id));
  if (!present) {
    throw new Error(`Module « ${id} » non placé : rien à retirer.`);
  }
  const colonnes = dispositionCourante.colonnes.map((c) => c.filter((m) => m !== id));
  const nouvelle = { preset: dispositionCourante.preset, colonnes };
  appliquerDisposition(nouvelle);
  return enregistrerDisposition(nouvelle);
}

// Masque le chemin absolu du fichier de disposition dans un message : on ne
// montre que son nom. Ceinture, pas bretelle : depuis la relecture #84, 5e
// passe (FAIBLE-1), le serveur ne met plus le chemin dans ses messages
// d'erreur — il le journalise. Cette fonction reste en défense : si un chemin
// fuite un jour (autre exception, autre version du serveur), il est masqué
// ici (relecture #84, 2e passe N9-bis ; 3e passe : regex corrigée ; 4e passe :
// fonction commune aux deux appels).
function masquerChemin(raison) {
  return raison.replace(/\S*\/disposition\.json/g, "disposition.json");
}

// Enregistrer la disposition au serveur (dossier de données, jamais le coffre).
// Un refus ne passe pas sous silence (relecture #84, M3 : avant, un
// `disposition.json` illisible rendait chaque clic muet — l'écran changeait,
// rien ne persistait, et l'utilisateur ne le savait pas). Le refus est
// re-levé avec un message complet : c'est celui que « tenter » affichera, et un
// appel direct (console, module) le recevra tel quel.
// Tranche D (US-53) : avec une session ouverte, la disposition part avec la
// **cible** courante — la copie propre du chantier, ou de la session sans
// chantier. Sans session ouverte, c'est le défaut global.
async function enregistrerDisposition(disposition) {
  const cible = cibleCourante();
  const corps = cible ? { ...disposition, cible } : disposition;
  try {
    return await appel("POST", "/disposition", corps);
  } catch (e) {
    if (e instanceof Refus) {
      throw new Refus(e.statut, "La disposition n'a pas été enregistrée : " + masquerChemin(e.raison)
        + " L'écran montre le changement, mais il ne survivra pas au rechargement.");
    }
    throw e;
  }
}

// Charger la disposition depuis le serveur au démarrage. Si le serveur ne
// répond pas, on garde la disposition par défaut — la page reste utilisable.
// Un refus se dit quand même (relecture #84, M3) : un fichier illisible ne doit
// pas passer pour « aucune disposition enregistrée ».
async function chargerDisposition() {
  try {
    const rep = await appel("GET", "/disposition");
    if (rep && rep.preset && DISPOSITIONS_TOUTES_FAITES[rep.preset]) {
      // Ne pas réappliquer une disposition identique à celle déjà affichée :
      // ce serait un clignotement d'une frame pour rien (relecture #84, N3).
      const identique = rep.preset === dispositionCourante.preset
        && JSON.stringify(rep.colonnes) === JSON.stringify(dispositionCourante.colonnes);
      if (!identique) {
        appliquerDisposition({ preset: rep.preset, colonnes: rep.colonnes });
      }
      rafraichirMenuApparence();
    }
  } catch (e) {
    if (e instanceof Refus) {
      // Le chemin absolu du fichier est masqué comme à l'enregistrement
      // (relecture #84, 4e passe, N9-bis). Le refus est marqué : sinon
      // l'enchaîneur qui englobe l'appel lèverait le message à la fin de
      // l'action (relecture #85, M1).
      annoncerRefus("La disposition enregistrée n'a pas pu être lue : " + masquerChemin(e.raison)
        + " La disposition par défaut est affichée.");
      refusAnnonce = true;
    }
    // Pas de disposition enregistrée, ou serveur injoignable : le défaut suffit.
  }
}

// --- La disposition par chantier (tranche D, US-53) -------------------------
// Une session **avec chantier** a sa copie keyed par le chantier (le carnet) ;
// une session **sans chantier** a sa copie keyed par la session. Sans session
// ouverte, le réglage est le défaut global. La cible courante se déduit de la
// session ouverte et de son chantier — jamais saisie à la main.

// La cible de la copie propre pour la session courante, ou null (défaut
// global) quand aucune session n'est ouverte.
function cibleCourante() {
  if (!idSessionCourante) return null;
  const chantier = dernierEtat && dernierEtat.chantier;
  if (chantier) return "chantier:" + chantier;
  return "session:" + idSessionCourante;
}

// La dernière cible dont la disposition a été chargée — pour ne recharger que
// quand la session (ou son chantier) change, pas à chaque événement du fil.
let derniereCibleDisposition = null;
// La disposition affichée est-elle une copie propre (true) ou le défaut
// global (false) ? Le bouton « Revenir au défaut » n'a de sens qu'avec une
// copie propre.
let dispositionPropre = false;

// Charger la disposition de la session courante depuis le serveur : sa copie
// propre si elle existe, le défaut global sinon. Une copie corrompue retombe
// sur le défaut, et le serveur le dit (`alerte`) — la page l'annonce.
async function chargerDispositionPourSession() {
  const cible = cibleCourante();
  if (cible === derniereCibleDisposition) return;
  if (!cible) {
    // Pas de session ouverte : le défaut global s'applique.
    derniereCibleDisposition = cible;
    dispositionPropre = false;
    await chargerDisposition();
    return;
  }
  try {
    const rep = await appel("GET", "/disposition?cible=" + encodeURIComponent(cible));
    if (rep && rep.preset && DISPOSITIONS_TOUTES_FAITES[rep.preset]) {
      const identique = rep.preset === dispositionCourante.preset
        && JSON.stringify(rep.colonnes) === JSON.stringify(dispositionCourante.colonnes);
      if (!identique) {
        appliquerDisposition({ preset: rep.preset, colonnes: rep.colonnes });
      }
      dispositionPropre = rep.propre === true;
      if (rep.alerte) {
        // L'alerte est un refus annoncé : le marquer, sinon l'enchaîneur qui
        // englobe `rafraichir` lèverait le message à la fin de l'action.
        // Le garde n'est PAS posé : le prochain rafraîchissement doit recharger
        // et ré-annoncer, tant que la copie corrompue est sur le disque
        // (relecture #85, M3).
        annoncerRefus(rep.alerte);
        refusAnnonce = true;
      } else {
        derniereCibleDisposition = cible;
      }
      rafraichirMenuApparence();
    } else {
      // 200 avec un preset inconnu : retomber sur le défaut et le dire
      // (relecture #85, M2).
      derniereCibleDisposition = cible;
      dispositionPropre = false;
      annoncerRefus("La disposition enregistrée pour cette conversation n'est pas reconnue. La disposition par défaut est affichée.");
      refusAnnonce = true;
      await chargerDisposition();
      rafraichirMenuApparence();
    }
  } catch (e) {
    if (e instanceof Refus) {
      // Le refus est marqué (relecture #85, M1) et le défaut est VRAIMENT
      // appliqué, pas seulement annoncé (relecture #85, M2).
      annoncerRefus("La disposition de cette conversation n'a pas pu être lue : "
        + masquerChemin(e.raison) + " La disposition par défaut est affichée.");
      refusAnnonce = true;
    }
    derniereCibleDisposition = cible;
    dispositionPropre = false;
    await chargerDisposition();
    rafraichirMenuApparence();
  }
}

// « Revenir à la disposition par défaut » (US-53) : efface la copie propre de
// la cible courante, puis applique le défaut global. Refusé sans copie propre
// (le bouton est caché dans ce cas, mais un appel direct doit le dire).
async function revenirAuDefaut() {
  const cible = cibleCourante();
  if (!cible) {
    throw new Error("Aucune conversation ouverte : la disposition affichée est déjà le défaut.");
  }
  try {
    await appel("POST", "/disposition/defaut", { cible });
  } catch (e) {
    // Pas de préfixe : le message du serveur est affiché tel quel, comme pour
    // les autres écritures (renommer, réinitialiser) — le harnais de refus
    // éprouve ce geste en comparant le texte à la route (relecture #85, M4).
    if (e instanceof Refus) throw e;
    throw e;
  }
  dispositionPropre = false;
  derniereCibleDisposition = null;  // force le rechargement du défaut global
  await chargerDisposition();
  await chargerDispositionPourSession();
}

// Le menu Apparence dans Configuration : les cinq dispositions, et sous chacune
// la liste des modules placés par colonne — déplaçables d'une colonne à l'autre
// (◀ ▶) et retirables (✕) — plus les modules au tiroir, plaçables dans la
// colonne de son choix. ↑ ↓ circulent, Échap ferme (relecture #84, M2 : avant,
// placer/déplacer/retirer n'existait que dans la console ; F10 : Échap ne fermait
// pas le panneau).
function construireMenuApparence() {
  const entree = document.createElement("button");
  entree.id = "bouton-apparence";
  entree.type = "button";
  entree.textContent = "Apparence ▾";
  entree.setAttribute("aria-expanded", "false");
  entree.setAttribute("aria-controls", "menu-apparence");
  const menu = document.createElement("div");
  menu.id = "menu-apparence";
  menu.className = "menu-config";
  menu.setAttribute("role", "group");
  menu.setAttribute("aria-labelledby", "bouton-apparence");
  menu.hidden = true;
  // Les cinq dispositions, dans l'ordre.
  for (const preset of Object.keys(DISPOSITIONS_TOUTES_FAITES)) {
    const b = document.createElement("button");
    b.type = "button";
    b.dataset.preset = preset;
    b.textContent = TITRES_PRESETS[preset] || preset;
    // L'annonce du tiroir part après l'enregistrement : dans le corps de
    // l'action, « tenter » la lèverait à l'aboutissement du POST, avant qu'on
    // ait pu la lire (relecture #84, 2e passe, M4-bis). Et seulement si le POST
    // a réussi : « tenter » renvoie undefined sur refus, et dans ce cas le
    // message de persistance (M3) ne doit pas être écrasé par celui du tiroir
    // (relecture #84, 3e passe, M3-bis).
    b.onclick = () => {
      const { promesse, auTiroir } = appliquerPreset(preset);
      tenter(() => promesse).then((r) => {
        if (r !== undefined) annoncerTiroir(preset, auTiroir);
        rafraichirMenuApparence();
      });
    };
    menu.appendChild(b);
  }
  // La liste des modules placés, par colonne, et ceux au tiroir.
  const liste = document.createElement("div");
  liste.id = "liste-placement";
  liste.setAttribute("role", "group");
  liste.setAttribute("aria-label", "Placement des modules");
  menu.appendChild(liste);
  // « Revenir à la disposition par défaut » (tranche D, US-53) : efface la
  // copie propre de la conversation courante. Visible seulement quand une
  // copie propre existe — sans copie, il n'y a rien à effacer.
  const defaut = document.createElement("button");
  defaut.id = "bouton-defaut-disposition";
  defaut.type = "button";
  defaut.textContent = "Revenir à la disposition par défaut";
  defaut.onclick = () => { tenter(() => revenirAuDefaut()).then(rafraichirMenuApparence); };
  menu.appendChild(defaut);
  const fermer = (rendreFocus) => {
    menu.hidden = true;
    entree.setAttribute("aria-expanded", "false");
    if (rendreFocus) entree.focus();
  };
  entree.onclick = (e) => {
    e.stopPropagation();
    if (menu.hidden) {
      // Ouvrir Apparence ferme le menu Configuration : les deux panneaux ne
      // flottent pas l'un sur l'autre (relecture #84, 2e passe, N7-bis).
      const menuConfig = document.getElementById("menu-configuration");
      if (menuConfig && !menuConfig.hidden) {
        menuConfig.hidden = true;
        document.getElementById("bouton-configuration").setAttribute("aria-expanded", "false");
      }
      rafraichirMenuApparence(); menu.hidden = false; entree.setAttribute("aria-expanded", "true");
    }
    else fermer(true);
  };
  menu.addEventListener("click", (e) => { if (e.target.closest("button")) e.stopPropagation(); });
  menu.addEventListener("keydown", (e) => {
    const listeBoutons = [...menu.querySelectorAll("button")].filter((b) => getComputedStyle(b).display !== "none");
    const i = listeBoutons.indexOf(document.activeElement);
    if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); fermer(true); }
    else if (!listeBoutons.length) return;
    else if (e.key === "ArrowDown") { e.preventDefault(); listeBoutons[(i + 1) % listeBoutons.length].focus(); }
    else if (e.key === "ArrowUp") { e.preventDefault(); listeBoutons[(i - 1 + listeBoutons.length) % listeBoutons.length].focus(); }
  });
  entree.addEventListener("keydown", (e) => { if (e.key === "Escape" && !menu.hidden) { e.stopPropagation(); fermer(true); } });
  document.addEventListener("click", (e) => { if (!menu.hidden && !e.target.closest("#menu-apparence") && !e.target.closest("#bouton-apparence")) fermer(false); });
  document.getElementById("menu-configuration").appendChild(entree);
  document.getElementById("zone-configuration").appendChild(menu);
}

// Rafraîchit l'état du menu Apparence : coche le preset courant, liste les
// modules placés par colonne avec leurs gestes (◀ ▶ ✕), et ceux au tiroir
// avec un bouton « Placer » par colonne. La liste est reconstruite à chaque
// geste : le focus est mémorisé avant (module + geste) et reposé après, pour
// que le clavier ne perde pas sa place (relecture #84, 2e passe, N1-bis :
// avant, chaque geste jetait le focus hors du panneau, et les flèches mouraient).
function rafraichirMenuApparence() {
  const menu = document.getElementById("menu-apparence");
  if (!menu) return;
  // Coche le preset courant.
  for (const b of menu.querySelectorAll("[data-preset]")) {
    b.setAttribute("aria-pressed", String(b.dataset.preset === dispositionCourante.preset));
  }
  // « Revenir au défaut » n'a de sens qu'avec une copie propre (tranche D).
  const defaut = document.getElementById("bouton-defaut-disposition");
  if (defaut) defaut.style.display = dispositionPropre ? "" : "none";
  // Reconstruit la liste des modules placés, par colonne.
  const liste = document.getElementById("liste-placement");
  if (!liste) return;
  // Mémorise le focus : le bouton actif, identifié par son module et son geste.
  const actif = document.activeElement;
  const jetonActif = actif && actif.closest ? actif.closest(".jeton-module") : null;
  const focusAReposer = actif && jetonActif && liste.contains(actif)
    ? { module: jetonActif.dataset.module, geste: actif.dataset.geste || null }
    : null;
  liste.textContent = "";
  const nbColonnes = (dispositionCourante.colonnes || []).length;
  const places = new Set((dispositionCourante.colonnes || []).flat());
  for (const [i, colonne] of (dispositionCourante.colonnes || []).entries()) {
    const ligne = document.createElement("div");
    ligne.className = "ligne-placement";
    ligne.dataset.colonne = String(i);
    const titre = document.createElement("span");
    titre.className = "titre-colonne";
    titre.textContent = `Colonne ${i + 1}`;
    ligne.appendChild(titre);
    for (const id of colonne) {
      const jeton = document.createElement("span");
      jeton.className = "jeton-module";
      jeton.dataset.module = id;
      jeton.textContent = titreModule(id);
      // ◀ déplace d'une colonne vers la gauche, ▶ vers la droite, ✕ retire.
      if (i > 0) {
        const gauche = document.createElement("button");
        gauche.type = "button";
        gauche.textContent = "◀";
        gauche.dataset.geste = "gauche";
        gauche.title = `Déplacer « ${titreModule(id)} » dans la colonne ${i}`;
        gauche.setAttribute("aria-label", gauche.title);
        gauche.onclick = () => { tenter(() => placerModule(id, i - 1)).then(rafraichirMenuApparence); };
        jeton.appendChild(gauche);
      }
      if (i < nbColonnes - 1) {
        const droite = document.createElement("button");
        droite.type = "button";
        droite.textContent = "▶";
        droite.dataset.geste = "droite";
        droite.title = `Déplacer « ${titreModule(id)} » dans la colonne ${i + 2}`;
        droite.setAttribute("aria-label", droite.title);
        droite.onclick = () => { tenter(() => placerModule(id, i + 1)).then(rafraichirMenuApparence); };
        jeton.appendChild(droite);
      }
      // US-70 (phase 24, tranche E4) : le fil et Conversations sont
      // obligatoires — pas de ✕ pour les retirer.
      if (id !== "fil" && id !== "conversations") {
        const retirer = document.createElement("button");
        retirer.type = "button";
        retirer.textContent = "✕";
        retirer.dataset.geste = "retirer";
        retirer.title = `Retirer « ${titreModule(id)} » (au tiroir)`;
        retirer.setAttribute("aria-label", retirer.title);
        retirer.onclick = () => { tenter(() => retirerModule(id)).then(rafraichirMenuApparence); };
        jeton.appendChild(retirer);
      }
      ligne.appendChild(jeton);
    }
    liste.appendChild(ligne);
  }
  // Les modules au tiroir, avec un bouton « Placer » par colonne.
  // US-70 (phase 24, tranche E4) : Conversations est obligatoire — il n'est
  // jamais au tiroir (ni retirable, ni plaçable).
  const auTiroir = MODULES.filter((m) => !places.has(m.id) && m.id !== "conversations");
  if (auTiroir.length > 0) {
    const ligne = document.createElement("div");
    ligne.className = "ligne-placement";
    ligne.dataset.colonne = "tiroir";
    const titre = document.createElement("span");
    titre.className = "titre-colonne";
    titre.textContent = "Au tiroir";
    ligne.appendChild(titre);
    for (const m of auTiroir) {
      const jeton = document.createElement("span");
      jeton.className = "jeton-module";
      jeton.dataset.module = m.id;
      jeton.textContent = m.titre;
      for (let i = 0; i < nbColonnes; i++) {
        const placer = document.createElement("button");
        placer.type = "button";
        placer.textContent = `→ ${i + 1}`;
        placer.dataset.geste = `placer-${i}`;
        placer.title = `Placer « ${m.titre} » dans la colonne ${i + 1}`;
        placer.setAttribute("aria-label", placer.title);
        placer.onclick = () => { tenter(() => placerModule(m.id, i)).then(rafraichirMenuApparence); };
        jeton.appendChild(placer);
      }
      ligne.appendChild(jeton);
    }
    liste.appendChild(ligne);
  }
  // Repose le focus sur le bouton du même module et du même geste, s'il existe
  // encore. Après un déplacement, le geste « droite » du module existe dans sa
  // nouvelle colonne (s'il n'est pas en dernière position) ; après un retrait,
  // le module est au tiroir — on retombe sur son premier bouton « Placer ».
  if (focusAReposer) {
    const jeton = [...liste.querySelectorAll(".jeton-module")].find((j) => j.dataset.module === focusAReposer.module);
    if (jeton) {
      const boutons = [...jeton.querySelectorAll("button")];
      const cible = focusAReposer.geste
        ? (boutons.find((b) => b.dataset.geste === focusAReposer.geste) || boutons[0])
        : boutons[0];
      if (cible) cible.focus();
    }
  }
}

// Pour l'épreuve et pour les modules à venir : déclarer et appliquer, rien d'autre.
globalThis.obsiaModules = {
  declarer: declarerModule,
  appliquer: appliquerDisposition,
  liste: () => MODULES.map((m) => ({ id: m.id, charger: typeof m.charger })),
  appliquerPreset,
  placer: placerModule,
  retirer: retirerModule,
  enregistrer: enregistrerDisposition,
  presetCourant,
  cible: cibleCourante,
  propre: () => dispositionPropre,
  revenirAuDefaut,
};
appliquerDisposition(DISPOSITION_PAR_DEFAUT);
construireMenuApparence();
chargerDisposition();
GRAND_ECRAN.addEventListener("change", () => appliquerDisposition(dispositionCourante));

let idSessionCourante = null;
// La dernière liste des conversations reçue : le panneau de gauche la redessine
// sans redemander au serveur quand seule la conversation courante change.
let derniereListeSessions = [];
// US-73 (phase 25, tranche F1) : la dernière liste des chantiers reçue —
// « Chantiers en cours » liste les chantiers du coffre, pas les sessions.
let derniereListeChantiers = [];
let source = null;
// Le dernier état reçu, gardé pour redessiner sans redemander au serveur quand c'est
// un réglage local (le seuil) qui change — pas la session.
let dernierEtat = null;

// Un refus du serveur, tel qu'il se transmet : le statut et la raison.
class Refus extends Error {
  constructor(statut, raison, code = "") {
    super(raison);
    this.name = "Refus";
    this.statut = statut;
    this.raison = raison;
    this.code = code; // le `code` du serveur, quand il en donne un
  }
}

// Le seul endroit qui connaisse le code HTTP. Un statut non-2xx **lève** : le corps
// d'un refus n'est jamais rendu comme un résultat, donc aucun code en aval ne peut
// le prendre pour une réussite et continuer. C'est ce qui rend le défaut corrigé
// impossible à réintroduire par distraction : il n'y a plus de « faux résultat ».
async function appel(methode, chemin, corps) {
  let rep;
  try {
    rep = await fetch(chemin, {
      method: methode,
      headers: { "Authorization": "Bearer " + jeton, "Content-Type": "application/json" },
      body: corps ? JSON.stringify(corps) : undefined,
    });
  } catch (e) {
    // Le réseau n'a pas répondu : c'est un autre cas que « le serveur a refusé »,
    // et le cadrage demande qu'il se dise en nommant ce qu'on ne joint pas.
    throw new Refus(0, "OBSIA-UI ne répond pas — l'interface n'a pas pu le joindre. "
      + "Vérifiez qu'il tourne, puis rechargez la page. (" + e.message + ")");
  }
  // Un corps qui n'est pas du JSON — la page d'erreur d'un proxy, par exemple — ne
  // doit pas effacer le statut : on lit ce qu'on peut, et le refus se dit quand même.
  const donnees = await rep.json().catch(() => null);
  if (!rep.ok) {
    throw new Refus(rep.status, donnees && donnees.erreur
      ? donnees.erreur
      : `Le serveur a refusé (${rep.status}) sans dire pourquoi.`, (donnees && donnees.code) || "");
  }
  return donnees;
}

// ---- La voix (phase 16, US-28 à US-30) -----------------------------------
// Deux services du réseau privé, deux gestes, et une règle qui passe avant les
// deux : **ne jamais perdre ce qui est déjà écrit dans la zone de message**.
// Un service vocal éteint ne coûte pas une phrase tapée — l'échec part par la
// zone de refus, celle qui sert à tous les gestes, et la zone de message n'est
// remplie qu'en cas de succès.
let voixEtat = { dictee: { disponible: false }, ecoute: { disponible: false } };
// Le dernier fil rendu, pour retrouver le texte d'un tour au clic sur
// « Écouter » : le bouton ne porte qu'un index, pas le texte — une réponse
// entière dans un attribut HTML serait échappée une seconde fois pour rien.
let dernierFil = { tours: [] };

async function chargerVoix() {
  // Une absence de voix n'est pas une panne : l'interface marche sans, donc
  // l'échec de cette requête ne s'annonce pas. Au pire, aucun bouton.
  try {
    voixEtat = await appel("GET", "/voix");
  } catch (e) {
    voixEtat = { dictee: { disponible: false }, ecoute: { disponible: false } };
  }
  const barre = document.getElementById("voix");
  const dicter = document.getElementById("bouton-dicter");
  if (!barre || !dicter) return;
  // `hidden` et non un style : le bouton absent ne prend pas le focus clavier.
  dicter.hidden = !(voixEtat.dictee && voixEtat.dictee.disponible);
  barre.hidden = dicter.hidden;
}

// L'état de la voix se dit à côté de ses boutons : « Transcription en cours »
// n'est pas un refus, c'est un progrès, et il n'a rien à faire dans la zone
// d'erreur. Les **échecs**, eux, prennent la même zone que tous les autres.
function direVoix(texte) {
  const zone = document.getElementById("voix-etat");
  if (zone) zone.textContent = texte || "";
}

// `fetch` directement, et non `appel` : `appel` parle JSON, ceci est un son.
// Le refus, lui, se lève exactement comme ailleurs (`Refus` porte le message du
// serveur, qui nomme déjà le service) — c'est ce qui fait que la voix n'a pas
// ses propres règles d'erreur.
async function appelAudio(chemin, corps, entetes) {
  let rep;
  try {
    rep = await fetch(chemin, {
      method: "POST",
      headers: Object.assign({ "Authorization": "Bearer " + jeton }, entetes),
      body: corps,
    });
  } catch (e) {
    throw new Refus(0, "OBSIA-UI ne répond pas — l'interface n'a pas pu le joindre. "
      + "Vérifiez qu'il tourne, puis rechargez la page. (" + e.message + ")");
  }
  if (!rep.ok) {
    const donnees = await rep.json().catch(() => null);
    throw new Refus(rep.status, donnees && donnees.erreur
      ? donnees.erreur
      : `Le serveur a refusé (${rep.status}) sans dire pourquoi.`);
  }
  return rep;
}

// Envoie un son au service de reconnaissance vocale et pose le texte rendu.
function envoyerDictee(blob, nom) {
  return tenter(async () => {
    direVoix("Transcription en cours…");
    const rep = await appelAudio("/voix/dictee", blob, {
      "Content-Type": blob.type || "application/octet-stream",
      "X-Nom-Fichier": nom || "dictee.webm",
    });
    const donnees = await rep.json();
    const champ = document.getElementById("instruction");
    if (champ && donnees && donnees.texte) {
      // On **ajoute** au lieu de remplacer : si une phrase était déjà tapée,
      // dicter la suite ne doit pas l'effacer.
      champ.value = champ.value.trim()
        ? champ.value.replace(/\s+$/, "") + " " + donnees.texte
        : donnees.texte;
      champ.dispatchEvent(new Event("input"));
    }
    direVoix("Dictée transcrite.");
  });
}

// Le micro n'existe qu'en contexte sûr (HTTPS ou localhost) et l'interface est
// servie en HTTP sur le réseau : là, dicter n'est pas possible, et le dire vaut
// mieux que d'afficher un bouton qui ne fait rien. Une dictée par fichier
// rejoindra ce chemin quand l'interface sera servie en HTTPS — pas avant, parce
// qu'un sélecteur de fichier dans cette page est interdit par l'US-4.
async function dicter() {
  // `typeof` et non `navigator.` : cette page tourne aussi dans le harnais de
  // test, où il n'y a pas de navigateur — une référence nue y ferait un rejet
  // non attrapé, alors que l'absence de micro est un cas normal.
  const micro = typeof navigator !== "undefined" && navigator.mediaDevices
    && navigator.mediaDevices.getUserMedia
    && typeof window !== "undefined" && window.MediaRecorder && window.isSecureContext;
  if (!micro) {
    direVoix("Le micro n'est disponible qu'en HTTPS ou sur localhost : ici, dicter n'est pas possible.");
    return;
  }
  let flux;
  try {
    flux = await navigator.mediaDevices.getUserMedia({ audio: true });
  } catch (e) {
    // Micro refusé (permission, matériel absent) : on le dit, sans appel serveur.
    direVoix("Le micro n'est pas accessible : " + (e && e.message ? e.message : "refusé") + ".");
    return;
  }
  const morceaux = [];
  const enregistreur = new MediaRecorder(flux);
  enregistreur.ondataavailable = (e) => { if (e.data && e.data.size) morceaux.push(e.data); };
  enregistreur.onstop = () => {
    flux.getTracks().forEach((p) => p.stop());  // le micro s'éteint vraiment
    const blob = new Blob(morceaux, { type: enregistreur.mimeType || "audio/webm" });
    envoyerDictee(blob, "dictee.webm");
  };
  enregistreur.start();
  direVoix("Parlez… un second clic arrête et transcrit.");
  const bouton = document.getElementById("bouton-dicter");
  if (bouton) {
    bouton.textContent = "Arrêter";
    bouton.onclick = () => {
      bouton.textContent = "Dicter";
      bouton.onclick = dicter;
      enregistreur.stop();
    };
    return;
  }
  enregistreur.stop();
}

// Lit une réponse. Le son ne touche jamais le disque : une URL d'objet, jouée,
// puis révoquée — un tour relu ne doit pas rester en mémoire de la page.
function ecouter(index) {
  return tenter(async () => {
    const tour = (dernierFil.tours || [])[index];
    if (!tour || !tour.reponse) return;
    direVoix("Préparation de la lecture…");
    const rep = await appelAudio(
      "/voix/ecoute",
      JSON.stringify({ texte: tour.reponse }),
      { "Content-Type": "application/json" },
    );
    const son = await rep.blob();
    const url = URL.createObjectURL(son);
    const audio = new Audio(url);
    audio.onended = () => URL.revokeObjectURL(url);
    await audio.play();
    direVoix("");
  });
}

// Un refus s'annonce **une fois**, au même endroit, quel que soit le geste qui l'a
// provoqué. La zone vit hors de `#tache` : voir le commentaire dans la page.
function annoncerRefus(message) {
  const zone = document.getElementById("refus");
  if (!zone) return;
  // `textContent` et non `innerHTML` : ces messages portent des noms venus du
  // coffre, on ne les interprète pas comme du balisage.
  zone.textContent = message;
  zone.style.display = "block";
}

function leverRefus() {
  const zone = document.getElementById("refus");
  if (!zone) return;
  // Le message part avec l'affichage : un texte périmé qui reste dans le
  // document finit toujours par se voir — un changement de style, une capture,
  // une lecture d'écran.
  zone.textContent = "";
  zone.style.display = "none";
}

// L'enchaîneur. **Tout ce qui suit un appel vit dans l'action** : un refus
// l'interrompt, donc rien ne s'exécute comme si l'appel avait réussi — vider le
// champ d'instruction, fermer un panneau, changer de session. Un enchaînement qui
// aboutit lève le refus précédent, sans effacer celui qu'un appel intérieur vient
// d'annoncer (`enchainements` compte les actions en vol : le plus extérieur décide).
let enchainements = 0;
let refusAnnonce = false;

async function tenter(action) {
  enchainements += 1;
  const premier = enchainements === 1;
  if (premier) refusAnnonce = false;
  try {
    return await action();
  } catch (e) {
    refusAnnonce = true;
    if (e instanceof Refus) {
      annoncerRefus(e.raison);
    } else {
      // Une erreur qu'on n'a pas prévue se dit quand même : le silence est le seul
      // cas inacceptable. La console garde la trace brute, l'écran dit l'essentiel.
      console.error(e);
      annoncerRefus("L'interface a rencontré une erreur inattendue : " + e.message);
    }
    return undefined;
  } finally {
    enchainements -= 1;
    if (premier && !refusAnnonce) leverRefus();
  }
}

function echapper(texte) {
  const d = document.createElement("div");
  d.textContent = texte;
  return d.innerHTML;
}

// `echapper` suffit pour du texte, pas pour une valeur placée entre guillemets
// dans un attribut : un guillemet y sortirait de l'attribut.
function attribut(valeur) {
  return String(valeur).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/"/g, "&quot;");
}


// --- le coffre comme point de départ (Phase 7, US-1 à US-4) ---------------
// Les chantiers sont ceux que le coffre porte au moment de l'appel : un carnet
// passé à « clos » disparaît de la liste de lui-même, sans rien recharger.
// Chaque ligne dit déjà quel agent convient et quel dossier le chantier porte
// — deux choses que le carnet a écrites, et que l'interface se contente de
// répéter. Ce dossier est le contexte présenté, jamais le lieu d'exécution :
// l'agent travaille toujours à la racine du coffre, là où vit son contrat.
// On n'y choisit donc ni agent ni dossier : on choisit un chantier.
function chargerChantiers() {
  return tenter(async () => {
    const { chantiers, courant } = await appel("GET", "/chantiers");
    const bloc = document.getElementById("chantiers");
    if (!chantiers.length) {
      bloc.innerHTML = `<div class="panel-head">Chantiers</div>
        <div class="etat-vide">Le coffre ne porte aucun chantier « en cours ».<br>
        Un carnet passe à « clos » quand le travail est fini : il quitte cette liste tout seul.</div>`;
      return;
    }
    // le chantier touché en dernier vient en tête : c'est celui où l'on s'était
    // arrêté (US-1)
    bloc.innerHTML = `<div class="panel-head">Chantiers en cours — dits par le coffre</div>
      <ul class="chantiers">${chantiers.map((c) => `
        <li>
          <div>
            <div class="nom">${echapper(c.nom)}${c.carnet === courant ? ` <span class="ici">· où je m'étais arrêté</span>` : ""}</div>
            <div class="ou">agent ${echapper(c.agent)} · ${echapper(c.dossier)}</div>
          </div>
          <button${c.carnet === courant ? ' class="accent"' : ""} data-chantier="${attribut(c.carnet)}">${c.carnet === courant ? "Reprendre" : "Ouvrir"}</button>
        </li>`).join("")}
      </ul>`;
  });
}

// Ouvrir un chantier : l'interface ne transmet que le chantier choisi dans la
// liste ci-dessus. Ni agent à nommer (US-3), ni dossier à désigner (US-4) — le
// serveur refuse d'ailleurs tout identifiant qui n'est pas un chantier du coffre,
// et la liste se ferme **après** l'accord du serveur : un chantier refusé laisse
// la liste ouverte, sinon on croirait l'avoir ouvert.
function ouvrirChantier(carnet) {
  return tenter(async () => {
    const session = await appel("POST", "/sessions", { chantier: carnet });
    document.getElementById("nouvelle-session").style.display = "none";
    document.getElementById("chantiers").style.display = "none";
    await chargerSessions();
    choisirSession(session.id);
  });
}

// --- les équipes enregistrées (Phase 8, US-6 à US-8) -----------------------
// Une équipe vit dans le coffre, un fichier par équipe. L'interface ne fait que
// la lire et la rappeler : elle ne la crée pas — une équipe se demande **par le
// fil** — et elle n'écrit jamais ce fichier. Pour corriger une équipe, on corrige
// le fichier, puis on la rappelle. La liste est relue à chaque ouverture : une
// équipe écrite à l'instant apparaît sans rien recharger.
// Les serveurs MCP que le coffre déclare (US-22, phase 13), **contrôlés** ici
// (phase 21, US-57) : ce que le coffre déclare, si la configuration existe, si
// le serveur répond. On ne les active plus ici — on les coche sur une version
// d'agent, au module Agents —, et le module le dit.
//
// Un serveur qui ne répond pas est **nommé** avec la raison constatée
// (« commande absente du PATH : npx », « ne répond pas sur … »), à sa place dans
// sa ligne : c'est un outil qui manque, pas une panne de l'interface (US-24).
function etatServeur(s) {
  if (!s.configurable) return ` · <span class="raison">configuration absente</span> <span class="muet">aucune entrée dans mcp.example.json</span>`;
  if (s.joignable === true) return " · configuré, répond";
  return ` · <span class="raison">ne répond pas</span> <span class="muet">${echapper(s.raison)}</span>`;
}

function chargerMcp() {
  return tenter(async () => {
    const { serveurs, note } = await appel("GET", "/mcp");
    const bloc = document.getElementById("mcp");
    if (!serveurs.length) {
      bloc.innerHTML = `
        <div class="panel-head">Serveurs MCP</div>
        <div class="etat-vide">
          Le coffre ne déclare aucun serveur MCP.<br>
          Une fiche s'écrit dans <strong>OBSIA/IA/MCP/</strong>, et son lancement
          dans <strong>mcp.example.json</strong> — jamais depuis l'interface.
        </div>`;
      return;
    }
    bloc.innerHTML = `
      <div class="panel-head">Serveurs MCP — dits par le coffre</div>
      <ul class="serveurs-mcp">${serveurs.map((s) => `
        <li>
          <div>
            <div class="nom">${echapper(s.nom)}</div>
            <div class="ou description" title="${attribut(s.description || "")}">${echapper(s.description || "sans description")}</div>
            <div class="ou">${echapper(s.transport || "transport non déclaré")}${
              s.permission === "elevated" ? " · droits élevés" : ""
            }${etatServeur(s)}</div>
          </div>
        </li>`).join("")}</ul>
      <div class="ou note-mcp" id="note-mcp">${echapper(note || "")}</div>`;
  });
}

// Les fichiers du coffre (US-37, phase 14).
//
// Lecture seule — et ce n'est pas une intention, c'est une absence : aucune
// route n'écrit, ne renomme ou ne supprime, et cette page n'en appelle aucune.
// Le panneau montre ce que le serveur a bien voulu rendre : il ne compose
// jamais un chemin, ne remonte jamais par « .. » (le parent vient de la
// réponse), et n'ouvre que ce qui vient d'être listé.
//
// La copie ne ment pas : `navigator.clipboard` n'existe qu'en contexte sûr, et
// l'interface est servie en HTTP sur le réseau local. Quand l'API manque, on
// affiche le chemin — sélectionnable — et on dit que la copie est à faire à la
// main. Jamais « copié » quand rien n'a été copié.
let coffreVue = { chemin: "", parent: null, entrees: [], ouvert: null, message: "" };

function octetsLisibles(n) {
  if (n === null || n === undefined) return "";
  if (n < 1024) return n + " o";
  if (n < 1024 * 1024) return Math.round(n / 1024) + " ko";
  return (n / (1024 * 1024)).toFixed(1) + " Mo";
}

// US-71 (phase 24, tranche E5) : quand un fichier est ouvert, la colonne du
// module Fichiers porte la classe `fichier-ouvert`, qui masque ses autres
// modules (voir la règle CSS). L'état se lit dans le DOM — la présence du
// `<pre class="coffre-texte">` — et non dans `coffreVue` : `appliquerDisposition`
// tourne au chargement initial, avant l'initialisation de cette variable
// (zone morte temporelle), et le contenu du module n'est pas re-rendu quand
// la disposition reconstruit les colonnes. Appelée à chaque rendu du coffre
// et après chaque reconstruction de la disposition. Sans colonne parente
// (petit écran, module au tiroir), rien.
function appliquerEtatFichierOuvert() {
  const fichiers = document.getElementById("fichiers");
  const colonne = fichiers ? fichiers.closest(".colonne") : null;
  if (colonne) colonne.classList.toggle("fichier-ouvert", !!fichiers.querySelector("pre.coffre-texte"));
}

function rendreCoffre() {
  const bloc = document.getElementById("fichiers");
  const vue = coffreVue;

  if (vue.ouvert) {
    const { chemin, texte, octets } = vue.ouvert;
    const nom = chemin.split("/").pop();
    bloc.innerHTML = `
      <div class="panel-head">${echapper(nom)} <span class="ou">— ${octetsLisibles(octets)}</span></div>
      <div class="chemin">${echapper(chemin)}</div>
      <div style="display:flex; gap: var(--space-2); flex-wrap:wrap; margin: var(--space-2) 0;">
        <button data-coffre="copier" data-chemin="${attribut(chemin)}">Copier le chemin</button>
        <button data-coffre="fermer">Revenir au dossier</button>
      </div>
      ${vue.message ? `<div class="ou">${echapper(vue.message)}</div>` : ""}
      <pre class="coffre-texte">${echapper(texte)}</pre>`;
    appliquerEtatFichierOuvert();
    return;
  }

  const monter = vue.parent === null ? "" : `
    <li><button data-coffre="monter" data-chemin="${attribut(vue.parent)}">
      <span>↰ ${vue.parent === "" ? "racine du coffre" : echapper(vue.parent)}</span>
    </button></li>`;
  const lignes = vue.entrees.map((e) => `
    <li><button data-coffre="${e.type === "dossier" ? "ouvrir" : "lire"}" data-chemin="${attribut(e.chemin)}">
      <span>${echapper(e.nom)}${e.type === "dossier" ? "/" : ""}</span>
      <span class="octets">${e.type === "dossier" ? "" : octetsLisibles(e.octets)}</span>
    </button></li>`).join("");

  bloc.innerHTML = `
    <div class="panel-head">Fichiers du coffre <span class="ou">— ${vue.chemin ? echapper(vue.chemin) + "/" : "racine"}</span></div>
    ${vue.message ? `<div class="ou">${echapper(vue.message)}</div>` : ""}
    ${monter || lignes ? `<ul class="entrees-coffre">${monter}${lignes}</ul>` : `<div class="etat-vide">Ce dossier est vide.</div>`}
    <div class="ou" style="margin-top: var(--space-2);">Lecture seule : rien ici ne modifie le coffre.</div>`;
  appliquerEtatFichierOuvert();
}

function ouvrirCoffre() {
  return tenter(async () => {
    const { chemin, parent, entrees } = await appel("GET", "/coffre");
    coffreVue = { chemin, parent, entrees, ouvert: null, message: "" };
    rendreCoffre();
  });
}

function chargerDossier(chemin) {
  return tenter(async () => {
    const donnees = await appel("GET", "/coffre?chemin=" + encodeURIComponent(chemin));
    coffreVue = {
      chemin: donnees.chemin,
      parent: donnees.parent,
      entrees: donnees.entrees,
      ouvert: null,
      message: "",
    };
    rendreCoffre();
  });
}

function ouvrirFichier(chemin) {
  return tenter(async () => {
    const donnees = await appel("GET", "/coffre/fichier?chemin=" + encodeURIComponent(chemin));
    coffreVue.ouvert = { chemin: donnees.chemin, texte: donnees.texte, octets: donnees.octets };
    coffreVue.message = "";
    rendreCoffre();
  });
}

function fermerFichier() {
  coffreVue.ouvert = null;
  coffreVue.message = "";
  rendreCoffre();
}

const MESSAGE_SANS_COPIE = "Copie automatique indisponible ici : sélectionnez le chemin ci-dessus et copiez-le (Ctrl+C).";

// Deux moyens, dans cet ordre : l'API de copie quand le navigateur la prête —
// elle exige un contexte sûr, donc `http://127.0.0.1` et pas l'adresse du
// réseau local par laquelle l'interface se sert vraiment —, sinon la sélection
// du chemin puis l'ordre de copie, qui fonctionne encore en HTTP. L'ordre de
// copie est déprécié : il est là pour le seul cas que l'API refuse, et s'il
// échoue à son tour, on le **dit** plutôt que d'annoncer une copie qui n'a pas
// eu lieu.
function copieParApi(chemin) {
  const api = typeof navigator !== "undefined" && navigator.clipboard
    && typeof navigator.clipboard.writeText === "function"
    ? navigator.clipboard
    : null;
  if (!api) return Promise.resolve(false);
  try {
    return api.writeText(chemin).then(() => true, () => false);
  } catch (erreur) {
    return Promise.resolve(false);
  }
}

function copieParOrdre() {
  // Le chemin est réclamé au document, pas gardé sous la main : c'est le nœud
  // affiché qui sera sélectionné. Un document sans `querySelector` ou sans
  // `execCommand` — le harnais simulé, par exemple — n'essaie même pas.
  if (typeof document.querySelector !== "function"
      || typeof document.execCommand !== "function") {
    return Promise.resolve(false);
  }
  const noeud = document.querySelector("#fichiers .chemin");
  if (!noeud) return Promise.resolve(false);
  try {
    const plage = document.createRange();
    plage.selectNodeContents(noeud);
    const selection = window.getSelection();
    selection.removeAllRanges();
    selection.addRange(plage);
    return Promise.resolve(document.execCommand("copy") === true);
  } catch (erreur) {
    return Promise.resolve(false);
  }
}

function copierChemin(chemin) {
  const annoncer = (texte) => {
    coffreVue.message = texte;
    rendreCoffre();
  };
  // L'API d'abord, l'ordre de copie ensuite — même quand l'API existe mais
  // refuse (permission retirée, par exemple) : un refus n'est pas une raison de
  // renoncer au second moyen. Si les deux échouent, on le dit.
  const essai = copieParApi(chemin).then(
    (reussi) => (reussi ? true : copieParOrdre()),
    () => copieParOrdre()
  );
  return essai.then(
    (reussi) => annoncer(reussi ? "Chemin copié : " + chemin : MESSAGE_SANS_COPIE),
    () => annoncer(MESSAGE_SANS_COPIE)
  );
}

// Un seul écouteur, sur le panneau : les lignes sont refaites à chaque
// rendu, et un écouteur posé sur une ligne meurt avec elle. Le harnais rejoue
// les gestes par `onclick` — un geste qu'il ne peut pas rejouer est un geste
// que personne ne vérifie.
function surCoffre(ev) {
  const el = ev.target.closest("[data-coffre]");
  if (!el) return;
  const quoi = el.dataset.coffre;
  if (quoi === "ouvrir" || quoi === "monter") return chargerDossier(el.dataset.chemin || "");
  if (quoi === "lire") return ouvrirFichier(el.dataset.chemin);
  if (quoi === "copier") return copierChemin(el.dataset.chemin);
  if (quoi === "fermer") return fermerFichier();
}

function chargerEquipes() {
  return tenter(async () => {
    const { equipes } = await appel("GET", "/equipes");
    const bloc = document.getElementById("equipes");
    if (!equipes.length) {
      bloc.innerHTML = `
        <div class="panel-head">Équipes enregistrées</div>
        <div class="etat-vide">
          Le coffre ne porte aucune équipe.<br>
          Une équipe s'écrit <strong>par le fil</strong> : demandez-la à un agent,
          il l'écrit dans le coffre — elle apparaîtra ici.
        </div>`;
      return;
    }
    bloc.innerHTML = `
      <div class="panel-head">Équipes enregistrées — dites par le coffre</div>
      <ul class="equipes">${equipes.map((e) => `
        <li>
          <div class="tete">
            <div>
              <div class="nom">${echapper(e.nom)}</div>
              <div class="ou">${e.agents.length} agent${e.agents.length > 1 ? "s" : ""} · chantier ${echapper(e.chantier || "non désigné")}</div>
            </div>
            <button class="accent" data-equipe="${attribut(e.nom)}">Rappeler</button>
          </div>
          <ol class="composition">${e.agents.map((a) => `
            <li>
              <div class="agent">${echapper(a.agent)}</div>
              <div class="sur">${echapper(a.fournisseur)} · ${echapper(a.modele)}${a.role ? ` · ${echapper(a.role)}` : ""}</div>
            </li>`).join("")}</ol>
        </li>`).join("")}
      </ul>`;
  });
}

// Rappeler une équipe d'un geste. L'interface ne transmet que le nom choisi dans
// la liste ci-dessus : la composition — agents, fournisseurs, modèles, ordre,
// chantier — vient du coffre, pas de la requête. C'est ce qui fait qu'une équipe
// se rappelle **telle qu'elle a été enregistrée**.
//
// Un rappel peut être **refusé**, et il faut le dire. Le coffre est vivant : une
// équipe peut nommer un agent qu'on a renommé ou supprimé depuis, et le serveur
// répond alors 400 avec la raison. Un refus muet serait pire qu'une erreur — on
// cliquerait sans rien comprendre, en croyant l'équipe rappelée.
//
// Le refus est annoncé par `tenter`, comme tous les autres, à un seul endroit de
// l'écran. Et **le panneau reste ouvert**, sans qu'aucune ligne de code n'ait à le
// prévoir : il se ferme après l'appel, donc un refus laisse la liste en place. Le
// rappel d'équipe a été le premier geste réparé (PR #31) ; il n'est plus un cas
// particulier, c'est ce qui fait la différence.
function rappelerEquipe(nom) {
  return tenter(async () => {
    const session = await appel("POST", "/sessions", { equipe: nom });
    document.getElementById("nouvelle-session").style.display = "none";
    document.getElementById("equipes").style.display = "none";
    await chargerSessions();
    choisirSession(session.id);
  });
}

// US-84 (phase 27) : l'heure d'un message, en monospace dans son en-tête.
function heureDe(horodatage) {
  if (!horodatage) return "";
  const d = new Date(horodatage * 1000);
  return `${String(d.getHours()).padStart(2, "0")}:${String(d.getMinutes()).padStart(2, "0")}`;
}

function rendreTour(tour, index, agentSession) {
  // US-84 (phase 27) : le fil est un dialogue — le message envoyé s'affiche
  // dans sa bulle, à gauche, avant celle de l'agent.
  const heure = heureDe(tour.horodatage);
  // Un tour délégué n'est pas votre message : sa consigne a été rédigée par
  // l'agent de la conversation, et elle est dite comme telle.
  const delegue = tour.agent && agentSession && tour.agent !== agentSession;
  // T2b : un tour de réveil n'est pas la parole de la personne non plus — c'est
  // le compte rendu d'un sous-agent qui revient. La bulle le dit, sinon on
  // croirait s'être parlé à soi-même.
  const reveil = tour.reveil && typeof tour.reveil === "object" ? tour.reveil : null;
  const quiReveil = reveil
    ? `Compte rendu d'un sous-agent${reveil.tache ? ` · ${echapper(String(reveil.tache))}` : ""}${heure ? ` · ${heure}` : ""}`
    : "";
  // M1b : un tour de la boucle d'équipe montre son `affichage` — la demande de
  // la personne, ou la relance du gestionnaire par la boucle —, jamais la
  // consigne complète envoyée au modèle.
  const affichage = tour.affichage && typeof tour.affichage === "object" ? tour.affichage : null;
  const vous = affichage
    ? (affichage.qui === "boucle"
      ? `<div class="demande-deleguee" role="group" aria-label="boucle d'équipe"><div class="qui">Boucle d'équipe${heure ? ` · ${heure}` : ""}</div>`
        + `<div class="bulle-texte">${echapper(String(affichage.texte || ""))}</div></div>`
      : `<div class="bulle-vous" role="group" aria-label="Vous"><div class="qui">Vous${heure ? ` · ${heure}` : ""}</div>`
        + `<div class="bulle-texte">${echapper(String(affichage.texte || ""))}</div></div>`)
    : reveil
    ? `<div class="bulle-reveil" role="group" aria-label="${attribut(`compte rendu d'un sous-agent${reveil.tache ? ` : ${reveil.tache}` : ""}`)}"><div class="qui">${quiReveil}</div>`
      + `<div class="bulle-texte">${echapper(tour.instruction || "")}</div></div>`
    : delegue
      ? `<div class="demande-deleguee" role="group" aria-label="${attribut(`${agentSession} a demandé à ${tour.agent}`)}"><div class="qui">${echapper(agentSession)} a demandé à ${echapper(tour.agent)}${heure ? ` · ${heure}` : ""}</div>`
        + `<div class="bulle-texte">${echapper(tour.instruction || "")}</div></div>`
      : `<div class="bulle-vous" role="group" aria-label="Vous"><div class="qui">Vous${heure ? ` · ${heure}` : ""}</div>`
        + `<div class="bulle-texte">${echapper(tour.instruction || "")}</div></div>`;
  // Un tour qui a échoué sans rien recevoir ne laisse pas de bulle d'agent
  // vide à l'écran : seule l'erreur se montre (phase 18, tranche MÉMOIRE).
  // Sauf s'il a une délégation non conduite à dire : cette note est du contenu,
  // pas un ornement de la réponse — un tour qui échoue après une délégation
  // native ne doit pas l'avaler (relecture adverse, PR #129, point 2).
  if (tour.erreur && !tour.reponse && !tour.raisonnement && !tour.permission && !tour.delegation && !tour.sous_agent
    && !(tour.delegations_non_conduites || []).length) {
    return vous + `<div class="erreur">${echapper(tour.erreur)}</div>`;
  }
  // un tour, complet — repris tel quel qu'il soit seul (Phase 1) ou l'un
  // de plusieurs (Phase 3, US-9) : rien ne change dans son propre rendu,
  // seul le nombre de fois qu'on l'appelle change. `agentSession` permet de
  // signaler un tour délégué (Phase 4, US-10) : son propre agent diffère de
  // celui de la session qui le contient.
  const quiAgent = tour.agent && tour.agent !== agentSession
    ? `${echapper(tour.agent)} · délégué`
    : echapper(tour.agent || agentSession || "agent");
  const entete = `${quiAgent}${heure ? ` · ${heure}` : ""}`;
  // Ce que l'interface dit du tour (changement de version, reprise…) passe
  // entre les bulles, en pastille centrée : ce n'est la parole de personne.
  let html = vous;
  for (const avis of tour.avis || []) {
    html += `<div class="avis-tour" role="note">${echapper(avis)}</div>`;
  }
  html += `<div class="panel bulle-agent" role="group" aria-label="${attribut(tour.agent || agentSession || "agent")}"><div class="panel-head">${entete}`;
  // « Écouter » n'existe que si la synthèse vocale est configurée, et seulement
  // sur un tour qui a quelque chose à lire : un bouton muet est un mensonge.
  if (tour.reponse && voixEtat.ecoute && voixEtat.ecoute.disponible) {
    html += `<button class="ecouter" type="button" data-ecouter="${index}">Écouter</button>`;
  }
  html += `</div>`;

  if (tour.raisonnement) {
    html += `<details class="reasoning-fold"${ouvertSi(`r${index}`)} data-pli="r${index}"><summary>Raisonnement</summary><div class="reasoning-body">${echapper(tour.raisonnement)}</div></details>`;
  } else if (tour.termine) {
    html += `<div class="reasoning-absente">Ce modèle ne fournit pas de raisonnement.</div>`;
  }

  html += `<div class="panel-body">${echapper(tour.reponse) || (tour.arrete ? "" : "…")}</div></div>`;
  // Phase 29 (US-86) : un tour arrêté n'est pas une erreur — ce qu'il a
  // produit reste au-dessus, et le fil dit pourquoi il s'est arrêté là.
  if (tour.arrete) {
    html += `<div class="avis-tour tour-arrete" role="note">Arrêté par l'utilisateur.</div>`;
  }

  if (tour.erreur) {
    html += `<div class="erreur">${echapper(tour.erreur)}</div>`;
  }

  if (tour.permission) {
    const p = tour.permission;
    if (p.statut === "en_attente") {
      const chemins = (p.chemins || []).map((c) => `<span class="path">${echapper(c)}</span>`).join(", ");
      html += `<div class="action-card">
        <div>L'agent demande à agir${p.genre ? ` (${echapper(p.genre)})` : ""} — <strong>${echapper(p.titre)}</strong>${chemins ? ` sur ${chemins}` : ""}</div>
        ${p.niveau ? `<div class="action-niveau">Demandée sous le niveau ${echapper(p.niveau)}${dernierEtat && dernierEtat.niveau && dernierEtat.niveau !== p.niveau ? ` — la conversation est maintenant en ${echapper(dernierEtat.niveau)}` : ""}.</div>` : ""}
        ${p.motif ? `<div class="action-motif">⚠ ${echapper(p.motif)}</div>` : ""}
        ${p.commande ? `<div>Commande :</div><pre class="action-apercu">${echapper(p.commande)}</pre>` : ""}
        ${p.apercu ? `<pre class="action-apercu">${echapper(p.apercu)}</pre>` : ""}
        <div>
          <button data-decision="refuser" data-permission="${attribut(p.id)}">Refuser</button>
          <button class="accent" data-decision="accepter" data-permission="${attribut(p.id)}">Accepter</button>
        </div>
      </div>`;
    } else if (p.statut === "hors_zone") {
      html += `<div class="action-hors-zone">Demande refusée d'office — ${echapper(p.raison || "elle sort des zones autorisées pour cet agent.")}</div>`;
    } else if (p.statut === "acceptee_auto") {
      const chemins = (p.chemins || []).map((c) => `<span class="path">${echapper(c)}</span>`).join(", ");
      html += `<div class="action-decidee">Accordée automatiquement (niveau ${echapper(p.niveau || "")}) — ${echapper(p.titre)}${chemins ? ` sur ${chemins}` : ""}${p.commande ? ` : <code>${echapper(p.commande)}</code>` : ""}</div>`;
    } else if (p.statut === "expiree") {
      html += `<div class="action-decidee">Demande expirée — personne n'a tranché, donc l'agent n'a pas eu le droit d'agir.</div>`;
    } else {
      html += `<div class="action-decidee">Demande ${p.statut === "acceptee" ? "acceptée" : "refusée"}.</div>`;
    }
  }

  if (tour.sous_agent) html += rendreSousAgent(tour.sous_agent);

  // T1 : une délégation que l'interface n'a pas conduite. Le harness a lancé
  // son sous-agent lui-même : pas de carte (rien n'est suivi ici), pas de
  // bouton (rien n'a été demandé — il n'y a donc rien à valider après coup),
  // et pas de place prise dans « un à la fois ». Une phrase, pour que « l'agent
  // a délégué » ne se lise pas comme « l'interface l'a fait ».
  for (const delegation of tour.delegations_non_conduites || []) {
    html += `<div class="delegation-non-conduite" role="note">Délégation que l'interface n'a pas conduite — l'agent a lancé lui-même son outil <code>${echapper(delegation.outil || "?")}</code>${delegation.titre ? ` (${echapper(delegation.titre)})` : ""}. Elle n'est pas décomptée et son déroulement n'est pas suivi ici.</div>`;
  }

  if (tour.delegation) {
    if (tour.delegation.statut === "acceptee") {
      html += `<div class="delegation-info">→ a délégué à <strong>${echapper(tour.delegation.agent)}</strong> (${echapper(tour.delegation.fournisseur)}/${echapper(tour.delegation.modele)})</div>`;
    } else {
      html += `<div class="delegation-refusee">Délégation refusée — l'agent « ${echapper(tour.delegation.agent)} » n'existe pas dans le coffre.</div>`;
    }
  }

  return html;
}

// Phase 28 : un pli ouvert le reste. Le fil se redessine à chaque événement
// d'un tour en cours ; sans mémoire, chaque rendu refermait le pli qu'on venait
// d'ouvrir. La clé porte la conversation : un index de tour n'a de sens que
// dans la sienne — celle **rendue** à l'écran, pas la courante, qui peut avoir
// changé pendant un appel. Le clic est traité par le routeur du fil, plus bas.
const plisOuverts = new Set();
let sessionRendue = "";
function clePli(cle) { return `${sessionRendue}:${cle}`; }
function ouvertSi(cle) { return plisOuverts.has(clePli(cle)) ? " open" : ""; }
// Le clic, pas l'événement « toggle » : celui-ci arrive après coup, et un rendu
// glissé entre les deux rouvrirait le pli qu'on vient de fermer.
function basculerPli(pli) {
  if (pli.open) plisOuverts.delete(clePli(pli.dataset.pli)); else plisOuverts.add(clePli(pli.dataset.pli));
}
// Une conversation réinitialisée repart du tour 0, une supprimée n'a plus de
// tours : leurs plis s'oublient, sans quoi un tour neuf naîtrait ouvert.
function oublierPlis(idSession) {
  for (const cle of [...plisOuverts]) if (cle.startsWith(`${idSession}:`)) plisOuverts.delete(cle);
}

// Phase 22, B1 : la carte d'un sous-agent. Le choix de version survit aux
// rendus (la page se redessine à chaque événement du fil).
const choixSousAgent = {};
// T3c : le droit d'écrire se choisit **sur la carte**, pas sur la version.
// `choixSousAgent` dit quelle version, `choixEcriture` dit si la personne a
// demandé l'écriture — absent veut dire lecture seule. `cartesSousAgent` garde
// la dernière carte rendue pour que le clic sache à quelle version il parle.
const choixEcriture = {};
const cartesSousAgent = {};
const ISSUES_SOUS_AGENT = {
  termine: "terminé", refusee: "refusé", arrete: "arrêté", expiree: "délai dépassé",
  erreur: "en échec", interrompu: "interrompu",
};

function versionChoisie(c) {
  const id = choixSousAgent[c.id] ?? c.version_id;
  return (c.versions || []).find((v) => v.id === id) || null;
}

// T3c : le choix effectif d'une carte. L'écriture n'est demandée que si la
// personne l'a cochée **et** si la version choisie a le droit d'écrire : c'est
// le plafond. Le serveur reborne de toute façon — ici, c'est ce que l'écran
// montre, et ce que le clic envoie.
function ecritureChoisie(c) {
  const v = versionChoisie(c);
  return Boolean(v && v.ecrire) && choixEcriture[c.id] === true;
}

// T3c : ce que la carte, une fois décidée, dit de son droit d'écrire. Le refus
// du plafond se dit : une écriture demandée qui ne passe pas doit se voir, pas
// se deviner.
function traceEcriture(c) {
  if (c.ecrire_refuse) {
    return "Écriture demandée, refusée : cette version n'a pas le droit d'écrire — le sous-agent tourne en lecture seule.";
  }
  if (c.ecrire) {
    return "Écriture validée : le sous-agent écrit dans les règles du coffre, shell toujours refusé.";
  }
  return "Lecture seule : write, edit et patch sont refusés au sous-agent.";
}

function mcpDeVersion(v) {
  if (!v) return "choisissez une version";
  return v.mcp && v.mcp.length ? v.mcp.join(", ") : "aucun";
}

// Tranche B2 : le texte « Droit d'écrire » de la carte, selon la version
// choisie. Cochée, le sous-agent charge le contrat du coffre et écrit dans ses
// règles ; sinon, la barrière mesurée en B0 s'applique et le doute sur les MCP
// et l'espace natif « execute » reste dit tel quel.
function droitDEcrire(v) {
  if (!v) return "choisissez une version pour voir son droit d'écrire.";
  if (v.ecrire) {
    return "Droit d'écrire : cette version peut écrire des fichiers (write, edit ; shell reste refusé) — le sous-agent charge le contrat du coffre (AGENTS.md) et écrit dans ses règles.";
  }
  return "Droit d'écrire : ses outils propres d'opencode (write, edit, shell) sont coupés — mais rien ne dit ici si un MCP coché (ci-dessus) écrit lui-même (à vérifier dans sa fiche), ni si l'espace natif « execute » d'opencode, resté exposé, peut ouvrir une session ou un worktree, donc écrire.";
}

// Tranche B2 : le suivi en direct d'un sous-agent en cours — fichiers lus,
// outils appelés, consommation du modèle. Un événement par ligne, le plus
// récent en dernier.
const STATUTS_OUTIL = { pending: "…", in_progress: "…", completed: "", failed: " — échoué" };

function rendreEvenements(evenements) {
  if (!evenements || !evenements.length) return "";
  const lignes = evenements.map((e) => {
    if (e.genre === "usage") {
      const conso = `${e.used ?? "?"} jetons` + (e.size ? ` sur ${Math.round(e.size / 1000)} k` : "");
      return `<li class="aide">${echapper(conso)}</li>`;
    }
    const statut = STATUTS_OUTIL[e.status] ?? "";
    const cible = e.chemin ? ` <span class="path">${echapper(e.chemin)}</span>` : "";
    return `<li>${echapper(e.title || e.kind || "outil")}${cible}${echapper(statut)}</li>`;
  });
  return `<ul class="suivi-sous-agent">${lignes.join("")}</ul>`;
}

// T3b : les écritures demandées par le sous-agent. Chacune montre son chemin,
// sa zone, son diff et sa réponse. Une demande **en attente** arrête le
// sous-agent : la carte le dit, pour qu'une attente se lise comme une attente et
// non comme une panne. Rien n'est appliqué avant le clic — le sous-agent est
// bloqué sur sa question.
const ISSUES_ECRITURE = {
  attente: "En attente de votre accord",
  accordee: "Écrite",
  constatee: "Écrite, et constatée sur le disque",
  non_constatee: "Accordée, mais rien n'a changé sur le disque",
  refusee: "Refusée",
  expiree: "Expirée — personne n'a répondu",
};

function rendreEcritures(c) {
  const entrees = c.ecritures || [];
  if (!entrees.length) return "";
  const blocs = entrees.map((e) => {
    const tete = `<div><code>${echapper(e.chemin || "")}</code>
      <span class="aide">zone ${echapper(e.zone || "")} · +${Number(e.plus || 0)} −${Number(e.moins || 0)}</span></div>`;
    const diff = e.diff
      ? `<details><summary>Voir l'aperçu</summary><pre class="diff" data-ecriture-diff="${attribut(e.id)}">${echapper(e.diff)}</pre></details>`
      : "";
    const attente = e.etat === "attente"
      ? `<div class="aide" data-ecriture-attente="${attribut(e.id)}">Le sous-agent attend votre accord : il ne peut pas continuer tant que vous n'avez pas répondu.</div>
        <div class="ecriture-actions">
          <button class="accent" data-ecriture-cle="${attribut(e.id)}" data-ecriture-carte="${attribut(c.id)}" data-ecriture-accord="1">Écrire</button>
          <button data-ecriture-cle="${attribut(e.id)}" data-ecriture-carte="${attribut(c.id)}" data-ecriture-accord="0">Refuser</button>
        </div>`
      : `<div class="aide" data-ecriture-issue="${attribut(e.id)}">${echapper(ISSUES_ECRITURE[e.etat] || e.etat || "")}${e.raison ? ` — ${echapper(e.raison)}` : ""}</div>`;
    return `<div class="ecriture" data-ecriture-etat="${attribut(e.etat)}">${tete}${diff}${attente}</div>`;
  }).join("");
  return `<div class="ecritures">${blocs}</div>`;
}

function rendreSousAgent(c) {
  cartesSousAgent[c.id] = c;
  const chemins = (c.chemins || []).map((p) => `<span class="path">${echapper(p)}</span>`).join(", ");
  const tete = `<div><strong>Sous-agent</strong> proposé par ${echapper(c.appelant || "l'agent")}</div>
    <div>Tâche : ${echapper(c.tache || "")}</div>
    ${chemins ? `<div>Chemins : ${chemins}</div>` : ""}`;
  const arreter = `<button data-sous-agent="${attribut(c.id)}" data-geste="arreter">Arrêter</button>`;
  if (c.statut === "en_file") {
    // T2 : la place est une file. Le rang dit où l'on est, pour qu'une attente
    // longue se lise comme une attente et non comme une panne.
    const rang = Number(c.rang || 0);
    const ou = rang > 1 ? `${rang}e dans la file` : "En file";
    return `<div class="action-card sous-agent">${tete}
      <div class="aide" data-sous-agent-rang="${attribut(c.id)}">${echapper(ou)} : un autre sous-agent travaille, celui-ci attend qu'il ait fini.</div>
      <div class="aide" data-sous-agent-ecriture-trace="${attribut(c.id)}">${echapper(traceEcriture(c))}</div>
      <div>${arreter}</div></div>`;
  }
  if (c.statut === "proposee") {
    const v = versionChoisie(c);
    const options = (c.versions || []).map((x) =>
      `<option value="${attribut(x.id)}"${v && v.id === x.id ? " selected" : ""}${x.lancable ? "" : " disabled"}>`
      + `${echapper(x.nom)}${x.lancable ? "" : ` — ${echapper(x.raison)}`}</option>`).join("");
    return `<div class="action-card sous-agent">${tete}
      <label>Version : <select data-sous-agent-version="${attribut(c.id)}">
        ${v ? "" : `<option value="" selected disabled>choisir…</option>`}${options}</select></label>
      <div>MCP : <span data-sous-agent-mcp="${attribut(c.id)}">${echapper(mcpDeVersion(v))}</span></div>
      <div data-sous-agent-droit="${attribut(c.id)}">${echapper(droitDEcrire(v))}</div>
      <div class="choix-ecriture" role="radiogroup" aria-label="Droit d'écrire du sous-agent">
        <label><input type="radio" data-sous-agent-ecriture="${attribut(c.id)}" value="lecture"${ecritureChoisie(c) ? "" : " checked"}> Lecture seule</label>
        <label><input type="radio" data-sous-agent-ecriture="${attribut(c.id)}" value="ecriture"${ecritureChoisie(c) ? " checked" : ""}${v && v.ecrire ? "" : " disabled"}> Écriture validée</label>
        ${v && v.ecrire ? "" : `<div class="aide" data-sous-agent-plafond="${attribut(c.id)}">Cette version n'a pas le droit d'écrire : créez-en une avec le droit d'écrire pour pouvoir demander l'écriture.</div>`}
      </div>
      <div>
        <button data-sous-agent="${attribut(c.id)}" data-geste="refuser">Refuser</button>
        <button class="accent" data-sous-agent="${attribut(c.id)}" data-geste="valider">Valider</button>
      </div></div>`;
  }
  if (c.statut === "en_cours") {
    const v = versionChoisie(c);
    return `<div class="action-card sous-agent">${tete}
      <div class="aide">En cours${v ? ` — ${echapper(v.nom)}` : ""}…</div>
      <div class="aide" data-sous-agent-ecriture-trace="${attribut(c.id)}">${echapper(traceEcriture(c))}</div>
      ${rendreEcritures(c)}
      ${rendreEvenements(c.evenements)}
      <div>${arreter}</div></div>`;
  }
  const issue = ISSUES_SOUS_AGENT[c.statut] || c.statut;
  // T2b : quand le compte rendu n'a pas pu revenir à l'agent, la carte le dit —
  // sinon la personne croit l'agent au courant alors qu'il n'a rien reçu.
  const nonRemis = c.reveil
    ? `<div class="aide" data-reveil-non-remis="${attribut(c.id)}">${echapper(String(c.reveil))}</div>`
    : "";
  // T3c : le droit d'écrire ne se lit que sur une carte qui a couru. Une carte
  // refusée n'en a pas — la lui prêter serait raconter un tour qui n'a pas eu lieu.
  const traceFin = c.statut === "refusee"
    ? ""
    : `<div class="aide" data-sous-agent-ecriture-trace="${attribut(c.id)}">${echapper(traceEcriture(c))}</div>`;
  return `<details class="sous-agent-fini"${ouvertSi(`s${c.id}`)} data-pli="s${attribut(c.id)}"><summary>Sous-agent — ${echapper(issue)}</summary>
    <div class="aide">Tâche : ${echapper(c.tache || "")}</div>
    ${traceFin}
    ${nonRemis}
    ${rendreEcritures(c)}
    <div class="panel-body">${echapper(c.compte_rendu || "")}</div></details>`;
}

// Où en est **un** agent de l'équipe (Phase 9, US-9). Trois sources, aucune
// inventée — et la première qui parle est celle qui a le dernier mot :
//
//   * la **présence** vient du serveur (`presence_agents`), qui relit le coffre à
//     chaque appel : un agent retiré depuis le rappel est **manquant**, et tant
//     qu'il l'est, rien ne lui sera confié — c'est la règle, pas une info ;
//   * l'**activité** vient des tours de la session, qui portent chacun leur
//     agent : un tour non terminé attribué à cet agent, c'est **lui** qui
//     travaille. Un tour délégué porte le nom de son délégué, donc c'est bien le
//     délégué qui s'allume, pas celui qui a délégué ;
//   * le **modèle** vient du fichier de l'équipe, et c'est celui-là que le tour
//     utilise : « travaille, sur son modèle » n'est pas une formule, c'est ce que
//     fait le serveur depuis la phase 3 (US-10).
//
// Un agent sans aucun tour est « au repos ». C'est ce qu'il est : l'habiller d'un
// « en attente » ou d'un « prêt » serait inventer une intention que personne n'a
// eue. Et l'ordre de lecture compte : un agent manquant n'est **pas** « au repos »
// — l'un ne demande rien, l'autre demande qu'on le remette dans le coffre.
function etatDeLAgent(nom, etat) {
  if ((etat.presence_agents || {})[nom] === "manquant") {
    return { cle: "manquant", dit: "manque au coffre" };
  }
  const siens = (etat.tours || []).filter((t) => t.agent === nom);
  if (siens.some((t) => !t.termine)) {
    return { cle: "travaille", dit: "travaille, sur son modèle" };
  }
  if (siens.some((t) => t.erreur)) return { cle: "echoue", dit: "a échoué" };
  if (siens.length) return { cle: "fini", dit: "a fini" };
  return { cle: "repos", dit: "au repos" };
}

// La composition d'une équipe rappelée (Phase 8), **avec l'état de chacun**
// (Phase 9) : ce qui a été rangé, dans l'ordre du fichier du coffre, et où en est
// chacun. C'est la preuve visible du rappel — les mêmes agents, sur les mêmes
// modèles, dans le même ordre, sur le même chantier — plus ce que l'écran doit
// dire et que le fichier ne peut pas savoir : qui travaille, et qui manque.
function rendreComposition(etat) {
  const equipe = etat.equipe;
  if (!equipe) return "";
  const agents = equipe.agents || [];
  const rangs = agents.map((a, i) => {
    const sien = etatDeLAgent(a.agent, etat);
    const nombre = (etat.tours || []).filter((t) => t.agent === a.agent).length;
    return `
    <li class="agent-equipe ${sien.cle}" data-agent="${attribut(a.agent)}">
      <div class="agent">${i + 1}. ${echapper(a.agent)}</div>
      <div class="etat-agent">${echapper(sien.dit)}${nombre ? ` — ${nombre} tour${nombre > 1 ? "s" : ""}` : ""}</div>
      <div class="sur">${echapper(a.fournisseur)} · ${echapper(a.modele)}${a.role ? ` · ${echapper(a.role)}` : ""}</div>
    </li>`;
  }).join("");
  // Un agent de l'équipe qui n'est plus dans le coffre est **nommé**, avec ce
  // qu'il reste à faire. Le dire seulement au moment où l'on essaie de s'en
  // servir serait trop tard : on aurait laissé croire l'équipe entière.
  const manquants = agents
    .filter((a) => (etat.presence_agents || {})[a.agent] === "manquant")
    .map((a) => a.agent);
  const alerte = manquants.length
    ? `<div class="equipe-incomplete">Un agent de cette équipe n'est plus dans le coffre : `
      + `<strong>${manquants.map(echapper).join(", ")}</strong>. Rien ne lui sera confié tant qu'il est absent — `
      + `remettez-le dans le coffre, ou corrigez le fichier de l'équipe, puis rappelez-la. `
      + `L'interface ne fait pas démarrer cette équipe tronquée en silence.</div>`
    : "";
  return `
    <div class="panel">
      <div class="panel-head">Équipe rappelée — ${echapper(equipe.nom)}</div>
      <ol class="equipe-rappel">${rangs}</ol>
      ${alerte}
      <div class="composition-chantier">chantier : ${echapper(etat.chantier || "non désigné")}</div>
    </div>`;
}

// --- la jauge et le seuil (US-25, US-26, US-34 ; critères 11 et 14) ---------
// Le **compte** vient du serveur (`usage_contexte`) : c'est lui qui sait ce que la
// session porte, et il le recalcule à chaque lecture plutôt que de le ranger. Le
// **seuil**, lui, ne quitte jamais cet appareil : c'est une décision de la personne
// devant l'écran, pas de la machine qui héberge la session.
const CLE_SEUIL = "obsia.seuil";
// Le mode simple est supprimé (phase 20, tranche A) : la clé qu'il rangeait sur
// l'appareil est effacée au chargement, pour qu'aucun reste ne survive.
try { localStorage.removeItem("obsia.mode"); } catch (_) { /* rien à effacer */ }
// Le fil qu'on rouvre : le dernier ouvert. Rangé sur l'appareil — c'est une
// commodité de cet appareil, pas une donnée du coffre (docs/DESIGN.md §10).
const CLE_SESSION = "obsia.session";
// À partir de quelle part du seuil on prévient. Prévenir *à* la limite serait
// prévenir trop tard : le critère 11 demande l'alerte **avant**.
const PART_DE_L_ALERTE = 0.8;

function sessionMemorisee() {
  try {
    return localStorage.getItem(CLE_SESSION);
  } catch (_) {
    return null;
  }
}

function memoriserSession(id) {
  try {
    if (id) localStorage.setItem(CLE_SESSION, id);
    else localStorage.removeItem(CLE_SESSION);
  } catch (_) { /* tant pis : on rouvrira le premier fil */ }
}


function seuilFixe() {
  try {
    const brut = localStorage.getItem(CLE_SEUIL);
    if (brut === null || brut === "") return null;
    const n = Number(brut);
    return Number.isFinite(n) && n > 0 ? Math.floor(n) : null;
  } catch (_) {
    return null; // un stockage refusé ne fait pas un seuil
  }
}

function rangerSeuil(valeur) {
  try {
    if (valeur === null) localStorage.removeItem(CLE_SEUIL);
    else localStorage.setItem(CLE_SEUIL, String(valeur));
  } catch (_) { /* tant pis pour la persistance : le reste de l'écran tient */ }
}

// « 12 340 » — l'espace fine insécable sépare les milliers sans couper la lecture.
function grouper(n) {
  return String(n).replace(/\B(?=(\d{3})+(?!\d))/g, "\u202f");
}

// Un compte inconnu (`null`) ne se remplace pas par un zéro : un zéro se lirait
// « contexte vide » et n'avertirait jamais. On dit qu'on ne sait pas.
function afficherJauge(usage) {
  const jauge = document.getElementById("jauge");
  if (!jauge) return;
  if (!usage || usage.caracteres === null || usage.caracteres === undefined) {
    jauge.innerHTML = `<span class="aide">contexte</span> <span class="part">—</span>`;
    return;
  }
  const seuil = seuilFixe();
  if (seuil === null) {
    // « elle existe sans que l'utilisateur ait fixé de seuil, et n'avertit de rien »
    // (critère 14) : le nombre, pas de pourcentage qu'on ne saurait pas calculer.
    jauge.innerHTML = `<span class="aide">contexte</span> <span class="part">${grouper(usage.caracteres)}</span>`;
    return;
  }
  const part = usage.caracteres / seuil;
  const pleines = Math.min(5, Math.round(part * 5));
  const barre = "▓".repeat(pleines) + "░".repeat(5 - pleines);
  jauge.innerHTML = `<span class="aide">contexte</span> `
    + `<span class="barre" aria-hidden="true">${barre}</span> `
    + `<span class="part">${Math.round(part * 100)} %</span>`;
}

// L'alerte vit **dans le fil** : c'est un fait de la session, pas un ornement du
// cadre. Sans seuil fixé elle n'existe pas — et ce n'est pas un oubli, c'est le
// cadrage : « tant qu'aucun seuil n'est fixé, aucune alerte n'a lieu ».
// Elle ne promet rien : elle constate un compte, elle ne commande pas de geste.
function alerteDeContexte(usage) {
  const seuil = seuilFixe();
  if (seuil === null) return "";
  if (!usage || usage.caracteres === null || usage.caracteres === undefined) return "";
  if (usage.caracteres < seuil * PART_DE_L_ALERTE) return "";
  const depasse = usage.caracteres >= seuil;
  const tete = depasse
    ? "Le contexte a atteint le seuil fixé."
    : "Le contexte approche du seuil fixé.";
  return `<div class="alerte-contexte" id="alerte-contexte" role="status">`
    + `<p>${tete}</p>`
    + `<p class="compte">${grouper(usage.caracteres)} caractères sur un seuil de ${grouper(seuil)}.</p>`
    + `</div>`;
}

// Le seuil se fixe à la main, ou s'efface à la main. Aucun seuil par défaut : une
// valeur inventée alerterait pour une limite que personne n'a choisie.
document.getElementById("bouton-seuil").addEventListener("click", () => {
  const champ = document.getElementById("seuil");
  const brut = (champ.value || "").trim();
  if (brut === "") {
    rangerSeuil(null);
  } else {
    const n = Number(brut);
    if (Number.isFinite(n) && n > 0) rangerSeuil(Math.floor(n));
  }
  const seuil = seuilFixe();
  champ.value = seuil === null ? "" : String(seuil);
  if (dernierEtat) rendreTache(dernierEtat);
});

// Réinitialiser le contexte (phase 12, US-27, critère 11) : le fil s'efface, la
// session reste — même identifiant, même agent, même chantier, mêmes droits ; seul
// le contexte repart de zéro. Depuis la phase 19 (retour n°11), une question est
// posée avant : le bouton est devenu une petite icône, et un appui malencontreux
// effaçait le fil. Un refus du serveur — un tour tourne encore — n'est pas avalé :
// `appel` lève, et la zone de refus le dit.
document.getElementById("bouton-reinitialiser").onclick = () => {
  if (!idSessionCourante) return;
  if (!confirm("Êtes-vous sûr de vouloir réinitialiser le contexte ?")) return;
  return tenter(async () => {
    // M1b-4 : une boucle ouverte ou un bilan en attente — le bilan se montre
    // avant la remise à zéro, et ne s'écrit au carnet que si on l'accepte.
    const boucle = dernierEtat && dernierEtat.boucle;
    const ouverte = boucle && ["plan", "revue", "en_cours"].includes(boucle.phase);
    let corps;
    if (dernierEtat && (dernierEtat.bilan_en_attente || ouverte)) {
      const apercu = await apercuDuBilan();
      if (apercu) {
        const accord = confirm(`Avant de réinitialiser : écrire le bilan de la boucle au carnet ?\n\n${apercu.diff}\n\n(Annuler : réinitialiser sans écrire de trace.)`);
        corps = { accord, empreinte: apercu.empreinte, empreinte_texte: apercu.empreinte_texte };
      }
    }
    const rendu = await appel("POST", `/sessions/${idSessionCourante}/reinitialisation`, corps);
    oublierPlis(idSessionCourante);
    await rafraichir();
    // Après la relecture, qui lève les refus : la perte de la trace se dit.
    // `refusAnnonce` : sinon la fin de `tenter` lève la zone avant tout affichage.
    if (rendu && rendu.bilan === "refuse") {
      refusAnnonce = true;
      annoncerRefus("Contexte réinitialisé : le bilan de la boucle n'est pas écrit au carnet (le journal garde la ligne de clôture).");
    }
  });
};

// Le seuil rangé se relit dans le champ : ce qui est affiché est ce qui s'applique.
const seuilRanger = seuilFixe();
if (seuilRanger !== null) document.getElementById("seuil").value = String(seuilRanger);

// `aucuneSession` distingue deux situations que la même phrase servait à tort :
// il n'y a **aucune** session (US-6, l'état vide prévu), ou il y a une session
// ouverte qui n'a simplement pas encore de tour. Dans le second cas, dire
// « Aucune session en cours » est faux — et c'est exactement ce qu'on lisait après
// un envoi refusé, quand rien n'avait été créé.
// US-77 : l'étiquette du projet dans la barre du haut. Une conversation d'avant
// la phase 27 n'a pas de `projet` rangé : le dossier de son carnet le dit.
function afficherProjet(etat) {
  const etiquette = document.getElementById("projet-courant");
  const projet = etat && (etat.projet || (etat.chantier ? dossierDeCarnet(etat.chantier).split("/").pop() : ""));
  // US-85 : l'étiquette est le seul repère de la conversation ouverte dans la
  // barre — le projet, suivi du nom de la conversation s'il en diffère ; sans
  // projet, le nom seul.
  const listee = etat && derniereListeSessions.find((s) => s.id === etat.id);
  const nom = (listee && listee.nom) || (etat && etat.nom) || "";
  // Le nom n'est ajouté que s'il dit quelque chose de plus que le projet : ni
  // le projet lui-même, ni le nom automatique « agent — jj/mm hh:mm ».
  const automatique = etat && nom.startsWith(`${etat.agent} — `);
  const parle = nom && nom !== projet && !automatique;
  // Sans projet, seul un nom choisi s'affiche (relecture PR #103, FAIBLE 2).
  const texte = projet ? (parle ? `${projet} · ${nom}` : projet) : (parle ? nom : "");
  etiquette.hidden = !texte;
  etiquette.textContent = texte;
  const dit = projet ? `Projet : ${projet}${parle ? ` — conversation : ${nom}` : ""}` : (texte ? `Conversation : ${nom}` : "");
  if (dit) etiquette.setAttribute("aria-label", dit); else etiquette.removeAttribute("aria-label");
  etiquette.title = dit;
}

function rendreTache(etat, aucuneSession = false) {
  suivreArret(aucuneSession ? null : etat);
  sessionRendue = (etat && etat.id) || "";
  const zone = document.getElementById("tache");
  // Ce que le fil rendu contient, pour que « Écouter » retrouve le texte du
  // tour par son index sans le recopier dans le HTML.
  dernierFil = etat;
  afficherProjet(aucuneSession ? null : etat);
  const composition = rendreComposition(etat);
  // La jauge est rafraîchie à chaque rendu, et recalculée depuis ce que le serveur
  // vient de dire : elle ne peut pas afficher un compte plus vieux que l'écran.
  afficherJauge(etat.usage_contexte);
  // L'alerte du seuil, elle, entre dans le fil.
  const alerteContexte = alerteDeContexte(etat.usage_contexte);
  if (!etat.tours || etat.tours.length === 0) {
    const vide = aucuneSession
      ? "Aucune session en cours. Démarrez-en une pour voir son état ici."
      : `Session ouverte — aucun tour pour l'instant. Écrivez ce que vous voulez `
        + `confier à <strong>${echapper(etat.agent)}</strong> : ça s'affichera ici.`
        // US-81 : sans version, la conversation part sur le modèle annoncé par
        // le serveur — on dit comment en choisir un.
        + (!etat.version_id && !etat.equipe
          ? `<br>Aucune version de <strong>${echapper(etat.agent)}</strong> n'est disponible : créez-en une au panneau Agents (Configuration) pour choisir son outil et son modèle.`
          : "");
    zone.innerHTML = alerteContexte + composition + `<div class="panel"><div class="etat-vide">${vide}</div></div>`;
    return;
  }
  // tous les tours, dans l'ordre (US-9) — une session à un seul tour
  // produit exactement le même rendu qu'avant (une seule itération)
  zone.innerHTML = alerteContexte + composition + etat.tours.map((tour, index) => rendreTour(tour, index, etat.agent)).join("");
}

// délégation d'évènements : les boutons Accepter/Refuser se recréent à
// chaque rendu (potentiellement plusieurs par écran, un par tour), donc
// un seul écouteur ici plutôt que d'en reposer un par bouton à chaque fois.
// La décision part avec l'IDENTIFIANT de la demande, pas un index de tour :
// avec plusieurs tours en parallèle, un index désignerait le mauvais.
document.getElementById("tache").addEventListener("change", (e) => {
  // T3c : le choix « lecture seule » / « écriture validée ». Il ne décide rien
  // à lui seul : la version reste un plafond, et `ecritureChoisie` le dit.
  const droit = e.target.closest("[data-sous-agent-ecriture]");
  if (droit && droit.dataset.sousAgentEcriture) {
    choixEcriture[droit.dataset.sousAgentEcriture] = droit.value === "ecriture";
    if (dernierEtat) rendreTache(dernierEtat);
    return;
  }
  const choix = e.target.closest("[data-sous-agent-version]");
  if (!choix || !choix.dataset.sousAgentVersion) return;
  const id = choix.dataset.sousAgentVersion;
  choixSousAgent[id] = choix.value;
  if (dernierEtat) rendreTache(dernierEtat);
});

document.getElementById("tache").addEventListener("click", (e) => {
  // Le résumé d'un pli, et seulement le sien : un clic dans le corps ne
  // bascule rien.
  const pli = e.target.closest("details[data-pli]");
  const resume = e.target.closest("summary");
  if (pli && resume && resume.parentElement === pli) return basculerPli(pli);
  // T3b : la personne tranche une écriture proposée. Ce bouton-là ne porte pas
  // `data-sous-agent` : il ne décide pas de la délégation, il répond à une
  // question du sous-agent — deux gestes, deux routes.
  const ecriture = e.target.closest("[data-ecriture-cle]");
  if (ecriture && ecriture.dataset.ecritureCle) {
    const carte = ecriture.dataset.ecritureCarte;
    const cle = ecriture.dataset.ecritureCle;
    const accorde = ecriture.dataset.ecritureAccord === "1";
    tenter(async () => {
      await appel("POST", `/sessions/${idSessionCourante}/sous-agent/${carte}/ecritures/${cle}`, { accorde });
      await rafraichir();
    });
    return;
  }
  const sous = e.target.closest("[data-sous-agent]");
  if (sous && sous.dataset.sousAgent) {
    const id = sous.dataset.sousAgent;
    const geste = sous.dataset.geste;
    tenter(async () => {
      if (geste === "arreter") {
        await appel("POST", `/sessions/${idSessionCourante}/sous-agent/${id}/arret`, {});
      } else {
        const corps = { decision: geste };
        if (choixSousAgent[id]) corps.version = choixSousAgent[id];
        // T3c : le choix d'écriture part **avec** la décision, toujours
        // explicitement — le serveur ne devine rien, et la carte sait ensuite
        // ce qui a été accordé. La carte garde le plafond de la version.
        const carte = cartesSousAgent[id];
        corps.ecrire = carte ? ecritureChoisie(carte) : false;
        await appel("POST", `/sessions/${idSessionCourante}/sous-agent/${id}`, corps);
      }
      await rafraichir();
    });
    return;
  }
  const bouton = e.target.closest("[data-decision]");
  if (bouton) {
    tenter(async () => {
      await appel("POST", `/sessions/${idSessionCourante}/permission`, {
        id: bouton.dataset.permission,
        accepte: bouton.dataset.decision === "accepter",
      });
      await rafraichir();
    });
    return;
  }
  // « Écouter » (phase 16) passe par **ce** routeur, pas par un second
  // écouteur : la liste des tours est reconstruite à chaque rendu, et deux
  // écouteurs sur la même zone finiraient par se contredire.
  const ecoute = e.target.closest("[data-ecouter]");
  if (ecoute) ecouter(Number(ecoute.dataset.ecouter));
});

// --- Rattraper une coupure du flux (chantier 2026-11-03) --------------------
//
// Un flux SSE ne rejoue **pas** ce qu'il a manqué : quand il se coupe au milieu
// d'un tour, les événements du trou sont perdus avec lui. Symptôme observé : trois
// tours terminés côté serveur, l'écran figé sur l'état d'avant la coupure, et
// l'impression d'un agent muet. Trois rattrapages, du plus précis au plus sûr :
//
//   1. `onopen` de la source : le navigateur vient de rouvrir seul après une
//      coupure — c'est le seul instant où l'on peut relire l'état complet ;
//   2. retour de visibilité : l'onglet a pu rester caché pendant la coupure, donc
//      rater aussi la réouverture ;
//   3. un filet périodique, **seulement pendant qu'un tour est en cours**, pour le
//      cas où `onopen` ne vient pas (connexion acceptée qui ne rend plus rien).
//
// Une page au repos ne relit pas la conversation : le filet est rangé dès que le
// tour se termine.
const INTERVALLE_TOUR_MS = 15000;
let minuterieTour = null;

function tourEnCours() {
  return Boolean(dernierEtat && (dernierEtat.tours || []).some((tour) => !tour.termine));
}

function surveillerLeTour() {
  if (tourEnCours() && minuterieTour === null) {
    minuterieTour = setInterval(() => rafraichir(), INTERVALLE_TOUR_MS);
  } else if (!tourEnCours() && minuterieTour !== null) {
    clearInterval(minuterieTour);
    minuterieTour = null;
  }
}

function rangerLeFilet() {
  if (minuterieTour !== null) clearInterval(minuterieTour);
  minuterieTour = null;
}

// Chaque relecture prend un numéro : une plus récente rend la précédente inutile,
// **même si elle revient après elle** — le réseau ne garantit pas l'ordre des
// réponses. Même garde que `relireListes` : c'est ce qui manquait pour que le GET
// lent du filet ou du `onopen` ne réaffiche pas « en cours » et ne réarme pas le
// filet juste après la fin d'un tour (relecture du Contradicteur, PR #128).
let rafraichirSeq = 0;

function rafraichir() {
  return tenter(async () => {
    if (!idSessionCourante) return;
    const demandee = idSessionCourante;
    const seq = ++rafraichirSeq;
    const etat = await appel("GET", `/sessions/${demandee}`);
    // On a changé de conversation pendant l'appel : cet état n'est plus le bon.
    if (demandee !== idSessionCourante) return;
    // Une relecture plus récente est partie depuis : la sienne est plus juste que
    // la mienne, quel que soit l'ordre d'arrivée. On se tait — sinon le plus
    // ancien écrase le plus récent, et le filet se réarme sur un tour fini.
    if (seq !== rafraichirSeq) return;
    dernierEtat = etat;
    const choixNiveau = document.getElementById("choix-niveau");
    if (document.activeElement !== choixNiveau) choixNiveau.value = etat.niveau || "prudent";
    const bandeau = document.getElementById("bandeau-dangereux");
    bandeau.hidden = etat.niveau !== "dangereux";
    bandeau.textContent = etat.niveau === "dangereux"
      ? "Niveau Dangereux — lecture, écriture hors du coffre et commandes accordées d'office, y compris une commande qui lirait un secret. Seule la lecture d'un fichier secret nommé reste refusée. Il retombe en Prudent au redémarrage de l'interface."
      : "";
    rendreTache(etat);
    rendreBoucle(etat);
    // Le choix de version sous « Envoyer » suit l'état qui vient d'être relu.
    afficherChoixVersionCourante();
    // Tranche D (US-53) : la disposition affichée est celle de la session
    // courante — sa copie propre si elle existe, le défaut global sinon.
    // `chargerDispositionPourSession` ne recharge que quand la cible change.
    await chargerDispositionPourSession();
    // Une relecture plus récente a pu partir pendant ce chargement : c'est elle
    // qui armera ou rangera le filet, sur un état plus récent que le nôtre.
    if (seq !== rafraichirSeq) return;
    // Le filet suit l'état qu'on vient de lire : armé pendant un tour, rangé après.
    surveillerLeTour();
  });
}

// un seul écouteur pour toute la liste des chantiers, comme pour les décisions
document.getElementById("chantiers").addEventListener("click", (e) => {
  const bouton = e.target.closest("[data-chantier]");
  if (bouton) ouvrirChantier(bouton.dataset.chantier);
});

document.getElementById("bouton-chantiers").onclick = () => basculerModule("chantiers");

// un seul écouteur pour toute la liste des équipes, comme pour les chantiers
document.getElementById("equipes").addEventListener("click", (e) => {
  const bouton = e.target.closest("[data-equipe]");
  if (bouton) rappelerEquipe(bouton.dataset.equipe);
});


// Les serveurs MCP : même geste que les équipes — un bouton qui ouvre, un bouton
// qui referme, et un seul écouteur pour toutes les lignes de la liste. `onclick`
// et non `addEventListener`, comme les autres gestes de cette page : le harnais
// (`tests/harnais_page.mjs`) rejoue les gestes déclarés en `on…`, et un écouteur
// qu'il ne voit pas serait un geste que personne ne vérifie.


document.getElementById("fichiers").onclick = surCoffre;
// On rouvre toujours à la racine — son chargeur, `ouvrirCoffre` : une position
// mémorisée mais invisible change le sens du premier clic.
// US-79 (phase 27) : « Fichiers » est une entrée de Configuration, née du registre.

// --- le terminal (Phase 15, US-16) -----------------------------------------
//
// Le terminal de **l'utilisateur**, sur la machine où tourne cette interface.
// Ce n'est pas celui d'un agent : l'interface n'annonce aucune capacité de
// terminal (US-16) — elle en ouvre un à la personne qui la regarde, et c'est
// tout.
//
// Le flux reste à sens unique, comme pour les sessions : la sortie descend par
// SSE, les frappes montent par un POST. C'est ce qui évite un WebSocket, donc
// une dépendance, pour un besoin que le flux existant couvre déjà.
//
// Le rendu est **partiel, et il le dit à l'écran** : couleurs, retour chariot,
// effacement de ligne, oui ; écrans plein écran (`vim`, `htop`), non. Un rendu
// muet sur ses limites ferait croire que l'interface a cassé le shell.
//
// Fermer le panneau ne ferme **pas** le shell : il est à l'utilisateur, pas à
// l'onglet qui l'a ouvert. Seul le bouton « Fermer » le tue.

let sourceTerminal = null;

// >>> moteur d'écran — pur, sans DOM ni réseau -------------------------------
// tests/ecran_terminal.mjs lit ce bloc entre les deux bornes et l'éprouve sous
// node, sans navigateur : c'est un émulateur partiel, et un émulateur qu'on ne
// peut pas éprouver est un émulateur dont chaque retouche est aveugle. Rien de
// ce qui suit ne touche au document, sinon le bloc ne serait plus éprouvable.
const ECRAN_TERMINAL = {
  lignes: [[]], ligne: 0, colonne: 0, style: "", reste: "", decodeur: new TextDecoder(),
  // Les attributs se composent : `1;31` veut dire gras **et** rouge, et un fond
  // ne remplace pas la couleur du texte. Un seul champ de style les écrasait
  // l'un par l'autre — vu dans Chromium en éprouvant `01;34` et `31;41`.
  gras: false, couleur: "", fond: "",
};

function terminalRaz() {
  ECRAN_TERMINAL.lignes = [[]];
  ECRAN_TERMINAL.ligne = 0;
  ECRAN_TERMINAL.colonne = 0;
  ECRAN_TERMINAL.style = "";
  ECRAN_TERMINAL.reste = "";
  ECRAN_TERMINAL.gras = false;
  ECRAN_TERMINAL.couleur = "";
  ECRAN_TERMINAL.fond = "";
}

function terminalLigne() {
  while (ECRAN_TERMINAL.lignes.length <= ECRAN_TERMINAL.ligne) ECRAN_TERMINAL.lignes.push([]);
  return ECRAN_TERMINAL.lignes[ECRAN_TERMINAL.ligne];
}

function terminalPoser(caractere) {
  const ligne = terminalLigne();
  while (ligne.length < ECRAN_TERMINAL.colonne) ligne.push({ c: " ", s: "" });
  const cellule = { c: caractere, s: ECRAN_TERMINAL.style };
  if (ECRAN_TERMINAL.colonne < ligne.length) ligne[ECRAN_TERMINAL.colonne] = cellule;
  else ligne.push(cellule);
  ECRAN_TERMINAL.colonne += 1;
}

function terminalNouvelleLigne() {
  ECRAN_TERMINAL.ligne += 1;
  ECRAN_TERMINAL.colonne = 0;
  terminalLigne();
  // L'écran de la page ne garde pas un historique infini : au-delà de 400
  // lignes, le plus ancien cède. L'historique, lui, est côté serveur — et il
  // est borné aussi, ce que `perdu` dit quand on arrive trop tard.
  if (ECRAN_TERMINAL.lignes.length > 400) {
    ECRAN_TERMINAL.lignes.splice(0, ECRAN_TERMINAL.lignes.length - 400);
    ECRAN_TERMINAL.ligne = ECRAN_TERMINAL.lignes.length - 1;
  }
}

function terminalSgr(parametres) {
  const codes = parametres === "" ? [0] : parametres.split(";").map((p) => parseInt(p, 10) || 0);
  for (const code of codes) {
    if (code === 0) { ECRAN_TERMINAL.gras = false; ECRAN_TERMINAL.couleur = ""; ECRAN_TERMINAL.fond = ""; }
    else if (code === 1) ECRAN_TERMINAL.gras = true;
    else if (code === 22) ECRAN_TERMINAL.gras = false;
    else if (code === 39) ECRAN_TERMINAL.couleur = "";
    else if (code === 49) ECRAN_TERMINAL.fond = "";
    else if ((code >= 30 && code <= 37) || (code >= 90 && code <= 97)) ECRAN_TERMINAL.couleur = "s-" + code;
    else if (code >= 40 && code <= 47) ECRAN_TERMINAL.fond = "s-" + code;
    // Ce qui n'est pas rendu — `2` atténué, `3` italique, `4` souligné, `7`
    // inversé, les fonds vifs `100`–`107` — est ignoré franchement plutôt que
    // peint de travers : un fond pris pour une couleur de texte mentirait sur
    // ce que la sortie disait.
  }
  ECRAN_TERMINAL.style = [ECRAN_TERMINAL.gras ? "s-gras" : "", ECRAN_TERMINAL.couleur, ECRAN_TERMINAL.fond]
    .filter(Boolean).join(" ");
}

function terminalCsi(parametres, final) {
  const nombres = parametres.replace(/^[?]/, "").split(";").map((p) => parseInt(p, 10));
  if (final === "m") return terminalSgr(parametres);
  if (final === "K") {
    const ligne = terminalLigne();
    if (ligne.length > ECRAN_TERMINAL.colonne) ligne.length = ECRAN_TERMINAL.colonne;
    return undefined;
  }
  if (final === "J") {
    if (nombres[0] === 2) {
      terminalRaz();
    } else {
      const ligne = terminalLigne();
      if (ligne.length > ECRAN_TERMINAL.colonne) ligne.length = ECRAN_TERMINAL.colonne;
    }
    return undefined;
  }
  if (final === "H" || final === "f") {
    ECRAN_TERMINAL.ligne = Math.max(0, (nombres[0] || 1) - 1);
    ECRAN_TERMINAL.colonne = Math.max(0, (nombres[1] || 1) - 1);
    return undefined;
  }
  if (final === "G") { ECRAN_TERMINAL.colonne = Math.max(0, (nombres[0] || 1) - 1); return undefined; }
  if (final === "A") { ECRAN_TERMINAL.ligne = Math.max(0, ECRAN_TERMINAL.ligne - (nombres[0] || 1)); return undefined; }
  if (final === "B") { ECRAN_TERMINAL.ligne += nombres[0] || 1; terminalLigne(); return undefined; }
  if (final === "C") { ECRAN_TERMINAL.colonne += nombres[0] || 1; return undefined; }
  if (final === "D") { ECRAN_TERMINAL.colonne = Math.max(0, ECRAN_TERMINAL.colonne - (nombres[0] || 1)); return undefined; }
  return undefined;
}

function terminalEcrire(texte) {
  const flux = ECRAN_TERMINAL.reste + texte;
  ECRAN_TERMINAL.reste = "";
  for (let i = 0; i < flux.length; i += 1) {
    const caractere = flux[i];
    if (caractere === "\u001b") {
      const suite = flux[i + 1];
      if (suite === "[") {
        let j = i + 2;
        while (j < flux.length && !(flux[j] >= "@" && flux[j] <= "~")) j += 1;
        if (j >= flux.length) { ECRAN_TERMINAL.reste = flux.slice(i); return; }
        terminalCsi(flux.slice(i + 2, j), flux[j]);
        i = j;
        continue;
      }
      if (suite === "]") {
        let j = i + 2;
        while (j < flux.length && flux[j] !== "\u0007" && flux[j] !== "\u001b") j += 1;
        if (j >= flux.length) { ECRAN_TERMINAL.reste = flux.slice(i); return; }
        if (flux[j] === "\u001b" && flux[j + 1] === "\\") j += 1;
        i = j;
        continue;
      }
      // Un ESC tombé seul en fin de flux n'est pas un ESC mort : la séquence
      // se termine dans le morceau suivant. Le consommer ici afficherait
      // « [31m » en clair et perdrait la couleur.
      if (suite === undefined) { ECRAN_TERMINAL.reste = "\u001b"; return; }
      i += 1;
      continue;
    }
    if (caractere === "\n") { terminalNouvelleLigne(); continue; }
    if (caractere === "\r") { ECRAN_TERMINAL.colonne = 0; continue; }
    if (caractere === "\b") { ECRAN_TERMINAL.colonne = Math.max(0, ECRAN_TERMINAL.colonne - 1); continue; }
    if (caractere === "\t") { ECRAN_TERMINAL.colonne += 8 - (ECRAN_TERMINAL.colonne % 8); continue; }
    if (caractere < " ") continue;
    terminalPoser(caractere);
  }
}

// Les touches qui ne sont pas un caractère : ce qu'un terminal en attend. Les
// flèches et consorts partent en séquences d'échappement, pas en Unicode.
const TOUCHES_TERMINAL = {
  Enter: "\r", Backspace: "\u007f", Tab: "\t", Escape: "\u001b",
  ArrowUp: "\u001b[A", ArrowDown: "\u001b[B", ArrowRight: "\u001b[C", ArrowLeft: "\u001b[D",
  Home: "\u001b[H", End: "\u001b[F", Delete: "\u001b[3~", PageUp: "\u001b[5~", PageDown: "\u001b[6~",
};

function frappeDeTouche(touche) {
  const t = touche || {};
  if (t.ctrlKey && typeof t.key === "string" && t.key.length === 1) {
    // Ctrl+A vaut 1, Ctrl+C vaut 3 : c'est la convention du terminal, et c'est
    // aussi ce qui permet d'interrompre une commande qui tourne.
    const code = t.key.toUpperCase().charCodeAt(0) - 64;
    return code > 0 && code < 32 ? String.fromCharCode(code) : "";
  }
  if (Object.prototype.hasOwnProperty.call(TOUCHES_TERMINAL, t.key)) return TOUCHES_TERMINAL[t.key];
  if (typeof t.key === "string" && t.key.length === 1) return t.key;
  return "";
}
// <<< moteur d'écran ---------------------------------------------------------

function terminalMorceau(texte, style) {
  if (!texte) return "";
  const propre = echapper(texte);
  return style ? `<span class="${style}">${propre}</span>` : propre;
}

function terminalRedessiner() {
  const cible = document.getElementById("terminal-ecran");
  if (!cible) return;
  cible.innerHTML = ECRAN_TERMINAL.lignes.map((ligne) => {
    let html = "";
    let style = "";
    let morceau = "";
    for (const cellule of ligne) {
      if (cellule.s !== style) {
        html += terminalMorceau(morceau, style);
        morceau = "";
        style = cellule.s;
      }
      morceau += cellule.c;
    }
    return html + terminalMorceau(morceau, style);
  }).join("\n");
  cible.scrollTop = cible.scrollHeight;
}

function enBase64(texte) {
  const octets = new TextEncoder().encode(texte);
  let binaire = "";
  for (const octet of octets) binaire += String.fromCharCode(octet);
  return btoa(binaire);
}

function depuisBase64(texte) {
  const binaire = atob(texte);
  const octets = new Uint8Array(binaire.length);
  for (let i = 0; i < binaire.length; i += 1) octets[i] = binaire.charCodeAt(i);
  // `stream: true` : un caractère accentué peut tomber à cheval sur deux
  // morceaux du flux, et le couper au milieu en ferait un losange.
  return ECRAN_TERMINAL.decodeur.decode(octets, { stream: true });
}

function terminalRecevoir(message) {
  let evenement = null;
  try {
    evenement = JSON.parse(message.data);
  } catch (e) {
    return;
  }
  if (evenement.perdu) {
    terminalEcrire("\n[la sortie est trop ancienne : le début n'est plus dans le tampon du serveur]\n");
  }
  if (evenement.octets) terminalEcrire(depuisBase64(evenement.octets));
  if (evenement.fin) {
    terminalEcrire(`\n[le shell s'est terminé — code ${evenement.code}]\n`);
    if (sourceTerminal) {
      sourceTerminal.close();
      sourceTerminal = null;
    }
  }
  terminalRedessiner();
}

// Se ranger coupe le flux de l'écran ; le shell, lui, continue (phase 15).
function terminalCouperFlux() {
  if (sourceTerminal) {
    sourceTerminal.close();
    sourceTerminal = null;
  }
}

// Le chargeur du module terminal : le shell est lancé (ou retrouvé), l'écran
// repart vide et se rejoue depuis le début du tampon.
function terminalOuvrir() {
  const panneau = document.getElementById("terminal");
  return tenter(async () => {
    await appel("POST", "/terminal", {});
    if (sourceTerminal) sourceTerminal.close();
    // On repart du début du tampon : la page qui se rouvre doit montrer ce qui
    // s'est dit pendant qu'elle n'était pas là, pas seulement la suite. Comme on
    // rejoue **tout**, l'écran doit repartir vide — sinon un fermer/rouvrir
    // afficherait deux fois chaque ligne.
    terminalRaz();
    terminalRedessiner();
    sourceTerminal = new EventSource(`/terminal/sortie?depuis=0&token=${encodeURIComponent(jeton)}`);
    sourceTerminal.onmessage = terminalRecevoir;
    const saisie = document.getElementById("terminal-saisie");
    if (saisie && saisie.focus) saisie.focus();
    return undefined;
  });
}

function terminalTouche(evenement) {
  const touche = evenement || {};
  const frappe = frappeDeTouche(touche);
  if (!frappe) return undefined;
  if (touche.preventDefault) touche.preventDefault();
  return tenter(async () => {
    await appel("POST", "/terminal/frappe", { octets: enBase64(frappe) });
  });
}

function terminalFermer() {
  return tenter(async () => {
    await appel("POST", "/terminal/fermeture", {});
    if (sourceTerminal) {
      sourceTerminal.close();
      sourceTerminal = null;
    }
    rangerModule(moduleDe("terminal"));
    terminalRaz();
    terminalRedessiner();
  });
}

document.getElementById("terminal-fermer").onclick = terminalFermer;
document.getElementById("terminal-saisie").onkeydown = terminalTouche;

function choisirSession(id) {
  // US-83 : une question de reprise posée pour une autre conversation se ferme
  // (relecture PR #101, FAIBLE 3).
  if (versionDemandee) fermerReprise(false);
  idSessionCourante = id;
  // Vider l'état de la conversation précédente : tant que `GET /sessions/<id>`
  // n'est pas revenu, `cibleCourante()` ne doit pas rendre le chantier de
  // l'ancienne session (relecture #85, F7).
  dernierEtat = null;
  derniereCibleDisposition = null;
  rendreConversations();
  // US-68 (relecture PR #89, MOYEN 3) : le repère aria-current de la section
  // « Chantiers en cours » doit suivre la session choisie — la ligne de la
  // session ouverte est marquée, celle de l'ancienne ne l'est plus.
  rendreChantiersEnCours();
  // Le fil qu'on ouvre est celui qu'on rouvrira (US-36). On le range ici, au seul
  // endroit où une session devient la session courante.
  memoriserSession(id);
  document.getElementById("chantiers").style.display = "none";
  document.getElementById("equipes").style.display = "none";
  document.getElementById("instruction").disabled = false;
  document.getElementById("bouton-lancer").disabled = false;
  document.getElementById("choix-niveau").disabled = false;
  if (source) source.close();
  rangerLeFilet();
  source = new EventSource(`/sessions/${id}/events?token=${encodeURIComponent(jeton)}`);
  source.onmessage = (e) => {
    rafraichir();
    // Fin d'un tour : un agent a pu ouvrir, clore ou toucher un carnet.
    let type = "";
    try { type = JSON.parse(e.data).type; } catch { /* événement sans corps */ }
    // `niveau_regle` (un autre appareil a changé le niveau) passe, comme les
    // autres événements, par `rafraichir()` ci-dessus : un filtre par type
    // ajouté ici doit le garder.
    if (type === "tour_termine") relireListesEnFond();
  };
  // Le flux s'est coupé : le navigateur rouvre seul et rejoue `open`, sans rejouer
  // les événements manqués. C'est donc ici qu'on relit l'état complet — la première
  // ouverture, elle, est déjà suivie du `rafraichir()` de la fin de fonction.
  let ouverteUneFois = false;
  source.onopen = () => {
    if (ouverteUneFois) rafraichir();
    ouverteUneFois = true;
  };
  rafraichir();
}

// Relit conversations et chantiers et redessine le panneau — sans rien ouvrir
// ni choisir : c'est ce que les rafraîchissements de fond appellent.
// Deux garanties (relecture PR #108) : la relecture **partie la dernière**
// gagne, quel que soit l'ordre d'arrivée des réponses (une liste d'avant un
// renommage ou une suppression n'écrase pas celle d'après) ; et une relecture
// de fond qui ne trouve rien de neuf ne redessine rien (focus, clic en cours
// et menu de versions ouvert sont préservés).
let relireSeq = 0;
let derniereSignatureListes = "";
async function relireListes({ deFond = false } = {}) {
  const seq = ++relireSeq;
  // US-73 (phase 25, tranche F1) : « Chantiers en cours » liste les chantiers
  // du coffre — la liste des chantiers est relue en même temps que celle des
  // sessions (jamais mise en cache côté serveur : un carnet passé à « clos »
  // quitte la liste de lui-même, US-2).
  const [{ sessions }, { chantiers }] = await Promise.all([
    appel("GET", "/sessions"),
    appel("GET", "/chantiers"),
  ]);
  if (seq !== relireSeq) return sessions;  // une relecture plus récente est partie
  const signature = JSON.stringify([sessions, chantiers || []]);
  if (deFond && signature === derniereSignatureListes) return sessions;
  derniereSignatureListes = signature;
  // US-85 (phase 27) : plus de menu déroulant des conversations — on les
  // choisit au panneau Conversations ; l'étiquette dit laquelle est ouverte.
  derniereListeSessions = sessions;
  derniereListeChantiers = chantiers || [];
  rendreConversations();
  // US-68/US-73 : la section « Chantiers en cours » se déduit des sessions
  // et des chantiers — la rafraîchir en même temps que la liste.
  rendreChantiersEnCours();
  // Le nom de la conversation ouverte a pu changer (renommée ailleurs).
  if (dernierEtat && dernierEtat.id === idSessionCourante) afficherProjet(dernierEtat);
  return sessions;
}

// Le panneau se met à jour seul (question d'usage du 2026-10-30) : à la fin
// d'un tour — un agent vient souvent de toucher un carnet —, au retour sur
// l'onglet, et toutes les 60 s tant que la page est visible. Un échec de fond
// ne s'affiche pas : la liste d'avant reste, et le prochain geste dira l'erreur.
const INTERVALLE_LISTES_MS = 60000;
let relectureEnCours = false;
// Lus par l'épreuve de page : les demandes (une par déclencheur, pas plus) et
// les relectures réellement parties (aucune quand la page est cachée).
let demandesDeRelecture = 0;
let relecturesDeFond = 0;
function relireListesEnFond() {
  demandesDeRelecture += 1;
  if (relectureEnCours || document.hidden) return Promise.resolve();
  relectureEnCours = true;
  relecturesDeFond += 1;
  return relireListes({ deFond: true }).catch(() => {}).finally(() => { relectureEnCours = false; });
}
document.addEventListener("visibilitychange", () => {
  if (document.hidden) return;
  relireListesEnFond();
  // La conversation ouverte se relit aussi : l'onglet a pu rester caché pendant une
  // coupure du flux, et rater du même coup sa réouverture — les listes seules ne
  // ramèneraient jamais le tour terminé pendant ce temps.
  if (idSessionCourante) rafraichir();
});
setInterval(relireListesEnFond, INTERVALLE_LISTES_MS);

function chargerSessions() {
  return tenter(async () => {
    const sessions = await relireListes();
    // Réouverture (US-36) : on rend **le fil où l'on était**, pas le premier de
    // la liste. Un identifiant mémorisé qui n'existe plus — session effacée,
    // autre profil — ne condamne rien : on retombe sur le premier disponible.
    const voulue = sessions.find(s => s.id === sessionMemorisee());
    if (sessions.length && !idSessionCourante) {
      choisirSession((voulue || sessions[0]).id);
    } else if (!sessions.length) {
      // Le dernier état connu est effacé en même temps : sans quoi changer le seuil
      // redessinerait la session qu'on vient de quitter.
      dernierEtat = { tours: [] };
      rendreTache(dernierEtat, true);  // US-6 : aucune session du tout, pas seulement « pas de tour »
      // Aucune session : au lieu d'un espace vide, les chantiers en cours du coffre
      // (Phase 7, US-1 et US-2). Ce n'est pas une décision à prendre, c'est la
      // réponse à « où en étais-je ? » — le carnet touché en dernier est en tête.
      await ouvrirModule(moduleDe("chantiers"));
      // Tranche D (US-53) : sans session ouverte, la disposition affichée
      // redevient le défaut global.
      await chargerDispositionPourSession();
    }
  });
}


// Renommer (US-40) : le dialogue natif, qui a un vrai champ sur téléphone.
// Annuler ne fait rien ; un refus du serveur (nom vide, trop long) s'affiche.
// Le nom affiché d'une conversation, d'après la dernière liste reçue.
function nomDeSession(id) {
  const s = derniereListeSessions.find((x) => x.id === id);
  return s ? (s.nom || `${s.agent} · ${s.modele}`) : "cette conversation";
}

function renommerSession(id) {
  return tenter(async () => {
    if (!id) return;
    const nom = prompt("Nouveau nom de la conversation", nomDeSession(id));
    if (nom === null) return;
    await appel("POST", `/sessions/${id}/nom`, { nom });
    await chargerSessions();
  });
}

// Le renommage ne se fait plus que par le crayon d'une ligne du panneau des
// conversations (`data-renommer-session`) : le bouton de la barre du haut
// doublait ce crayon et est parti le 2026-11-05 (tranche UX).
// Le niveau ne vaut que pour la session ouverte ; un refus du serveur remet
// le choix affiché sur le niveau réel, au lieu de laisser croire qu'il a pris.
document.getElementById("choix-niveau").onchange = (e) => {
  const id = idSessionCourante;
  if (!id) return;
  tenter(async () => {
    try {
      const corps = { niveau: e.target.value };
      if (e.target.value === "dangereux") {
        // Une confirmation écrite, pas un clic : le niveau accorde d'office
        // ce qui sort du coffre.
        const mot = prompt("Le niveau Dangereux accorde d'office la lecture et l'écriture HORS du coffre, et toutes les commandes — y compris une commande qui lirait un secret (cat ~/.ssh/…). Seules les demandes de lecture d'un fichier secret nommé restent refusées.\n\nÉcrivez « dangereux » pour confirmer :");
        if (mot === null) return;
        corps.confirmation = mot.trim().toLowerCase();
      }
      await appel("POST", `/sessions/${id}/niveau`, corps);
    } finally {
      e.target.blur();
      await rafraichir();
    }
  });
};

// Supprimer (US-41) : après confirmation seulement. Seul le fil de
// l'interface disparaît — le coffre n'est pas touché, et l'écran le dit. Si
// c'était la conversation ouverte, on bascule sur une autre, ou sur l'état vide
// quand il n'en reste aucune (US-17).
function supprimerSession(id) {
  return tenter(async () => {
    if (!id) return;
    if (!confirm(`Supprimer « ${nomDeSession(id)} » ?\nSon fil est effacé de l'interface ; aucune note du coffre n'est touchée.`)) return;
    await appel("POST", `/sessions/${id}/suppression`, {});
    oublierPlis(id);
    if (id === idSessionCourante) {
      if (source) { source.close(); source = null; }
      // La conversation disparaît : son filet n'a plus rien à relire.
      rangerLeFilet();
      idSessionCourante = null;
      document.getElementById("instruction").disabled = true;
      document.getElementById("bouton-lancer").disabled = true;
      document.getElementById("choix-niveau").disabled = true;
    }
    await chargerSessions();
  });
}

// Les agents en ligne de commande de la machine (Phase 5, US-32). Relus à
// chaque ouverture du panneau : un agent installé — ou retiré — pendant que la
// page est ouverte se voit sans rien recharger. Quatre cas, pas deux, parce
// qu'un agent installé dont le pont ACP manque n'est pas un agent manquant :
// l'un s'installe, l'autre se complète — et quand le pont manque mais que son
// interpréteur est là, il se prend **à la demande**, sans rien installer sur la
// machine : rien dans le PATH, rien de déclaré, rien qui survive à un cache
// vidé — `npx` en garde une copie en cache, et docs/ACP.md le dit (la route
// d'aioncore). Seuls les pilotables garnissent la liste du champ « modele ».
function chargerAgentsCli() {
  return tenter(async () => {
    const { agents } = await appel("GET", "/agents-cli");
    document.getElementById("agents-cli-liste").innerHTML = agents
      .filter(a => a.pilotable)
      .map(a => `<option value="${echapper(a.nom)}"></option>`).join("");
    document.getElementById("agents-cli").innerHTML = agents
      .map(a => {
        const classe = a.pilotable ? "pilotable" : (a.present ? "sans-pont" : "");
        const dit = a.mode_pont === "à la demande"
            ? `pilotable, pont « ${echapper(a.commande_pont[0])} » pris à la demande`
            : a.mode_pont === "installé" ? "pilotable"
            : (a.present ? `installé, pont « ${echapper(a.commande_pont[0])} » absent`
                         + (a.obtention ? ` — ${echapper(a.obtention)}` : "")
              : "manquant");
        // l'argv exact en survol : ce qui serait lancé, sans avoir à le deviner
        const titre = a.commande_lancee ? echapper(a.commande_lancee.join(" ")) : "";
        return `<span class="${classe}" title="${titre}">${echapper(a.nom)} · ${dit}</span>`;
      }).join("");
  });
}

document.getElementById("bouton-nouvelle").onclick = () => {
  const bloc = document.getElementById("nouvelle-session");
  bloc.style.display = bloc.style.display === "none" ? "block" : "none";
  if (bloc.style.display !== "block") return;
  return tenter(async () => {
    const { agents } = await appel("GET", "/agents");
    document.getElementById("nouveau-agent").innerHTML =
      agents.map(a => `<option value="${a.nom}">${echapper(a.nom)}</option>`).join("");
    await chargerAgentsCli();
    // Les fournisseurs enregistrés s'ajoutent aux trois d'origine (tranche D).
    const { fournisseurs } = await appel("GET", "/fournisseurs");
    const choix = document.getElementById("nouveau-fournisseur");
    [...choix.querySelectorAll("option[data-enregistre]")].forEach((o) => o.remove());
    for (const f of fournisseurs) {
      const option = document.createElement("option");
      option.value = `enregistre:${f.id}`;
      option.dataset.enregistre = "1";
      option.textContent = `${f.nom}${f.cle.presente ? "" : " (sans clé)"}`;
      choix.appendChild(option);
    }
    // Les versions d'agents (tranche E). Une orpheline reste visible, mais ne
    // se choisit pas : son agent a quitté le coffre.
    const { versions, defaut } = await appel("GET", "/versions");
    document.getElementById("nouveau-version").innerHTML = `<option value="">— sans version, sans MCP —</option>`
      + versions.map((v) => `<option value="${attribut(v.id)}"${v.orpheline ? " disabled" : ""}>${echapper(v.nom)}${v.orpheline ? " (orpheline)" : ""}</option>`).join("");
    // Le formulaire part de la version par défaut (US-59), qu'on peut changer.
    document.getElementById("nouveau-version").value = defaut || "";
  });
};

// Créer une session en désignant l'agent : le panneau ne se ferme qu'une fois la
// session réellement ouverte. Un agent refusé (inconnu du coffre, hors de la zone
// permise) laisse le panneau ouvert, avec la raison — on corrige et on réessaie.
document.getElementById("bouton-creer").onclick = () => {
  return tenter(async () => {
    const version = document.getElementById("nouveau-version").value;
    const agent = document.getElementById("nouveau-agent").value;
    const fournisseur = document.getElementById("nouveau-fournisseur").value;
    const modele = document.getElementById("nouveau-modele").value || "";
    const session = await appel("POST", "/sessions", version ? { version } : { agent, fournisseur, modele });
    document.getElementById("nouvelle-session").style.display = "none";
    await chargerSessions();
    choisirSession(session.id);
  });
};

// L'envoi d'une tâche. Le champ ne se vide **qu'ici**, après un envoi accepté :
// c'est la ligne qui a coûté un tour de travail, quand elle s'exécutait après un
// refus — on perdait ce qu'on venait d'écrire, sans un mot d'explication.
// M1b : la boucle d'équipe. Le serveur tient l'état (`etat.boucle`) ; la page
// ne fait que le montrer et poser les trois décisions de la revue du plan.
const PHASES_BOUCLE = {
  plan: "Boucle d'équipe : le gestionnaire rédige le plan…",
  revue: "Boucle d'équipe : le plan attend ton accord. Rien ne part vers l'équipe avant.",
  en_cours: "Boucle d'équipe en cours — tu peux seulement l'arrêter.",
  finie: "Boucle d'équipe finie : la demande est satisfaite.",
  arretee: "Boucle d'équipe arrêtée",
  abandonnee: "Boucle d'équipe abandonnée",
  suspendue: "Boucle d'équipe suspendue — l'interface a redémarré ; le carnet garde où elle en était",
};

function rendreBoucle(etat) {
  const boucle = etat && etat.boucle;
  // Même règle que le serveur : au moins un membre autre que l'agent de la session.
  const equipe = !!(etat && etat.equipe && (etat.equipe.agents || []).some((a) => a.agent && a.agent !== etat.agent));
  const phase = boucle ? boucle.phase : "";
  const ouverte = ["plan", "revue", "en_cours", "suspendue"].includes(phase);
  const bilan = etat && etat.bilan_en_attente;
  document.getElementById("boucle").hidden = !equipe && !boucle && !bilan;
  // M1b-4 : le bilan attend la personne — montré, puis écrit ou refusé.
  for (const id of ["bilan-attente", "bilan-ecrire", "bilan-refuser"]) document.getElementById(id).hidden = !bilan;
  const texteBilan = document.getElementById("bilan-texte");
  texteBilan.hidden = !bilan;
  texteBilan.textContent = bilan || "";
  let texte = boucle ? (PHASES_BOUCLE[phase] || phase) : "Conversation d'équipe : tu peux confier la demande écrite ci-dessous à l'équipe (plan, accord, puis tours).";
  if (boucle && boucle.cause) texte += ` — ${boucle.cause}`;
  // M2-2 : un plan refait après un blocage le dit, avec sa cause.
  if (boucle && boucle.remises && ["plan", "revue"].includes(phase)) {
    texte += ` Remise à zéro n°${boucle.remises} : ${boucle.blocage || "blocage"} ; les membres repartent d'un contexte vierge.`;
  }
  if (boucle && (phase === "en_cours" || phase === "finie" || phase === "arretee")) {
    texte += ` (tours de membres : ${boucle.tours || 0})`;
  }
  document.getElementById("boucle-etat").textContent = texte;
  const plan = document.getElementById("boucle-plan");
  plan.hidden = !(boucle && boucle.plan);
  plan.textContent = boucle ? boucle.plan || "" : "";
  const enRevue = phase === "revue";
  for (const id of ["boucle-remarques", "boucle-approuver", "boucle-reviser", "boucle-abandonner"]) {
    document.getElementById(id).hidden = !enRevue;
  }
  document.getElementById("boucle-ouvrir").hidden = !equipe || ouverte;
  for (const id of ["boucle-reprendre", "boucle-laisser"]) document.getElementById(id).hidden = phase !== "suspendue";
  // Boucle ouverte : on n'envoie rien d'autre dans le fil (arrêter seulement).
  // Recalculé à chaque rendu, pour se rouvrir dès que la boucle se ferme.
  document.getElementById("bouton-lancer").disabled = ouverte;
}

function deciderPlan(decision) {
  return tenter(async () => {
    if (!idSessionCourante) return;
    const remarques = document.getElementById("boucle-remarques");
    await appel("POST", `/sessions/${idSessionCourante}/revue`, { decision, remarques: remarques.value });
    remarques.value = "";
    await rafraichir();
  });
}

// Le bilan ne s'écrit qu'après lecture de son preview : l'aperçu rend le diff
// et l'empreinte du carnet, que l'écriture rend au serveur.
async function apercuDuBilan() {
  try {
    return await appel("POST", `/sessions/${idSessionCourante}/bilan`, { decision: "apercu" });
  } catch (e) {
    if (e instanceof Refus && e.code === "sans_bilan") return null; // rien n'attend
    throw e;
  }
}

document.getElementById("bilan-ecrire").onclick = () => {
  return tenter(async () => {
    if (!idSessionCourante) return;
    const apercu = await apercuDuBilan();
    if (!apercu) { await rafraichir(); return; }
    if (!confirm(`Écrire ce bilan à la fin du carnet ?\n\n${apercu.diff}`)) return;
    await appel("POST", `/sessions/${idSessionCourante}/bilan`,
      { decision: "ecrire", empreinte: apercu.empreinte, empreinte_texte: apercu.empreinte_texte });
    await rafraichir();
  });
};

document.getElementById("bilan-refuser").onclick = () => {
  return tenter(async () => {
    if (!idSessionCourante) return;
    await appel("POST", `/sessions/${idSessionCourante}/bilan`, { decision: "refuser" });
    await rafraichir();
  });
};

function trancherSuspendue(decision) {
  return tenter(async () => {
    if (!idSessionCourante) return;
    await appel("POST", `/sessions/${idSessionCourante}/reprise`, { decision });
    await rafraichir();
  });
}

document.getElementById("boucle-reprendre").onclick = () => trancherSuspendue("reprendre");
document.getElementById("boucle-laisser").onclick = () => trancherSuspendue("abandonner");

document.getElementById("boucle-approuver").onclick = () => deciderPlan("approuver");
document.getElementById("boucle-reviser").onclick = () => deciderPlan("reviser");
document.getElementById("boucle-abandonner").onclick = () => deciderPlan("abandonner");
document.getElementById("boucle-ouvrir").onclick = () => {
  return tenter(async () => {
    if (!idSessionCourante) return;
    const saisie = document.getElementById("instruction");
    await appel("POST", `/sessions/${idSessionCourante}/boucle`, { demande: saisie.value });
    saisie.value = "";
    await rafraichir();
  });
};

// Phase 29 (US-86) : « Arrêter » ne vit que pendant un tour — il suit le fil.
function suivreArret(etat) {
  const bouton = document.getElementById("bouton-arreter");
  bouton.disabled = !(etat && (etat.tours || []).some((t) => !t.termine));
}

document.getElementById("bouton-arreter").onclick = () => {
  return tenter(async () => {
    if (!idSessionCourante) return;
    await appel("POST", `/sessions/${idSessionCourante}/arret`, {});
    await rafraichir();
  });
};

document.getElementById("bouton-lancer").onclick = () => {
  return tenter(async () => {
    const champ = document.getElementById("instruction");
    if (!champ.value.trim()) return;
    await appel("POST", `/sessions/${idSessionCourante}/tours`, { instruction: champ.value });
    champ.value = "";
  });
};

// ---- Le câblage de la voix (phase 16) -----------------------------------
// `onclick` posé ici et non dans le HTML : la page n'a qu'un point d'entrée, et
// c'est déjà le choix tenu par les autres boutons du même bloc.
// `return` : la promesse de `dicter` doit remonter jusqu'au routeur de gestes,
// qui l'attend. Sans ça, un refus du micro rejetterait hors de tout `catch`.
document.getElementById("bouton-dicter").onclick = () => dicter();
// Un seul écouteur pour tous les boutons « Écouter » : ils naissent à chaque
// rendu du fil, et en poser un par bouton les abandonnerait au rendu suivant.

chargerVoix();

function chargerAppairage() {
  const bloc = document.getElementById("appairage");
  return tenter(async () => {
    const { url, qr_data_uri } = await appel("GET", "/appairage");
    bloc.innerHTML = `<img src="${qr_data_uri}" alt="QR d'appairage"><code>${echapper(url)}</code>`;
  });
}

// Le fil descend seul au dernier message (US-39) — tant qu'on ne l'a pas
// remonté pour relire : on ne l'arrache pas à la lecture. Le seuil est court
// (8 px) pour qu'on puisse remonter d'une ligne pendant qu'une réponse arrive.
// On observe toute la zone, refus compris : un refus qui apparaît au-dessus du
// fil le pousse vers le bas, et il doit y être ramené.
(() => {
  const zone = document.getElementById("zone-fil");
  let colle = true;
  zone.addEventListener("scroll", () => {
    colle = zone.scrollHeight - zone.scrollTop - zone.clientHeight < 8;
  });
  new MutationObserver(() => {
    if (colle) zone.scrollTop = zone.scrollHeight;
  }).observe(zone, { childList: true, subtree: true, characterData: true, attributes: true, attributeFilter: ["style"] });
})();

// Le tiroir s'affiche si l'un de ses panneaux est affiché — quelle que soit la
// façon dont il l'a été (relecture de la PR #54, constat n°3). Son en-tête dit
// le module ouvert, le fond se fige sur téléphone, et le focus entre avec le
// tiroir puis revient d'où il venait (tranche UX du 2026-11-05).
(() => {
  const tiroirs = document.getElementById("tiroirs");
  const fil = document.getElementById("module-fil");
  const titre = document.getElementById("tiroir-titre");
  // Les panneaux du tiroir, sans son en-tête ni son ✕.
  const panneaux = () =>
    [...tiroirs.children].filter(
      (p) => !(p.classList && (p.classList.contains("poignee") || p.classList.contains("tiroir-tete"))),
    );
  let ouvertAvant = false;
  let visiblesAvant = [];
  let origine = null;
  // Ce que le tiroir recouvre en plein écran — sauf lui-même : il vit dans
  // `#module-fil`.
  const recouvertes = () => [
    document.getElementById("barre-haut"),
    document.getElementById("panneau-gauche"),
    document.getElementById("zone-fil"),
    document.getElementById("zone-saisie"),
    document.getElementById("barre-etat"),
  ].filter(Boolean);
  // `matchMedia` n'existe pas dans tous les rendus (le harnais de page s'en
  // passe, et n'a même pas de `window`) : son absence veut dire « pas de plein
  // écran », pas une exception.
  const enTelephone = () => {
    if (typeof window === "undefined" || typeof window.matchMedia !== "function") return false;
    const mq = window.matchMedia("(max-width: 899px)");
    return !!(mq && mq.matches);
  };
  // Sur téléphone le tiroir est un calque : ce qu'il recouvre sort du parcours
  // clavier (`inert`). Sans ça, Tab entre dans la barre d'état, la barre du
  // haut et la zone de saisie — invisibles — et Entrée agit dessus (envoi d'un
  // message, bascule d'un panneau). Au-delà de 900 px c'est une colonne : rien
  // n'est recouvert, rien n'est inerte.
  const accorderLeClavier = (ouvert) => {
    const calque = ouvert && enTelephone();
    for (const zone of recouvertes()) {
      if (calque) zone.setAttribute("inert", "");
      else zone.removeAttribute("inert");
    }
  };
  const accorder = () => {
    const ouverts = panneaux().filter((p) => getComputedStyle(p).display !== "none");
    const ouvert = ouverts.length > 0;
    // Le titre dit le module que l'on vient d'ouvrir ; à défaut, le dernier
    // ouvert. `#chantiers` peut être affiché d'emblée (page d'arrivée sans
    // session) : il ne doit pas voler le titre au module qu'on vient d'ouvrir.
    const nouveaux = ouverts.filter((p) => !visiblesAvant.includes(p));
    const choisi = nouveaux[0] || (ouverts.length ? ouverts[ouverts.length - 1] : null);
    visiblesAvant = ouverts;
    tiroirs.classList.toggle("ouvert", ouvert);
    fil.classList.toggle("tiroir-ouvert", ouvert);
    document.body.classList.toggle("tiroir-ouvert", ouvert);
    // Le focus se lit **avant** `inert` : poser `inert` sur la zone qui le
    // porte le renvoie sur `body`, et l'on ne saurait plus d'où l'on vient.
    const actif = ouvert && ouvert !== ouvertAvant ? document.activeElement : null;
    accorderLeClavier(ouvert);
    const module = choisi ? MODULES.find((m) => m.element === choisi.id) : null;
    // N'écrire que si le titre change : l'observateur regarde aussi le contenu
    // du tiroir, et réécrire à l'identique en boucle figerait la page.
    const voulu = module ? module.titre : "";
    if (titre.textContent !== voulu) titre.textContent = voulu;
    if (ouvert === ouvertAvant) return;
    ouvertAvant = ouvert;
    if (ouvert) {
      // Le premier élément du tiroir prend le focus ; on retient d'où l'on vient.
      // Sauf si personne ne l'a demandé : au chargement sans conversation,
      // « Chantiers » s'affiche de lui-même et le focus est resté sur `body` —
      // le prendre alors serait voler l'attention sans geste.
      if (!actif || actif === document.body) {
        origine = null;
        return;
      }
      origine = actif;
      document.getElementById("fermer-tiroir").focus();
      return;
    }
    // Retour au bouton d'origine s'il est encore là et visible, sinon à
    // « Configuration », par lequel on rouvre.
    const revenir = origine && origine.isConnected && origine.offsetParent !== null
      ? origine
      : document.getElementById("bouton-configuration");
    if (revenir) revenir.focus();
    origine = null;
  };
  new MutationObserver(accorder).observe(tiroirs, { childList: true, subtree: true, attributes: true, attributeFilter: ["style", "class", "hidden"] });
  // Passer de 900 px à 899 px change la nature du tiroir (colonne ↔ calque)
  // sans qu'aucune mutation ne le signale : il faut rejouer l'accord.
  if (typeof window !== "undefined" && typeof window.matchMedia === "function") {
    const telephone = window.matchMedia("(max-width: 899px)");
    if (telephone.addEventListener) telephone.addEventListener("change", accorder);
  }
  accorder();
})();

// Le terminal est éteint par défaut côté serveur (US-47) : sa route répond
// alors 404, et la page retire le bouton et le tiroir — un bouton qui n'ouvre
// rien serait une porte peinte sur un mur.
fetch("/terminal", { headers: { "Authorization": "Bearer " + jeton } })
  .then((rep) => {
    if (rep.status === 404) {
      document.getElementById("bouton-terminal")?.remove();
      document.getElementById("terminal")?.remove();
      const i = MODULES.findIndex((m) => m.id === "terminal");
      if (i >= 0) MODULES.splice(i, 1);
    }
  })
  .catch(() => {});

// Le sous-menu « Configuration » (phase 18, US-45). Bouton + liste : Entrée ou
// clic l'ouvrent sur la première entrée, ↑ ↓ circulent, Échap ferme et rend le
// focus au bouton, un clic ailleurs ferme. Choisir une entrée ouvre son panneau
// — le même qu'avant — et ferme le menu.
(() => {
  const bouton = document.getElementById("bouton-configuration");
  const menu = document.getElementById("menu-configuration");
  // Les entrées et leurs panneaux viennent du registre des modules (phase 20) :
  // relu à chaque ouverture, pour qu'un module déclaré plus tard y soit aussi.
  const panneauDe = () => Object.fromEntries(MODULES.filter((m) => m.entree).map((m) => [m.bouton || `bouton-${m.id}`, m.element]));
  const entrees = () => [...menu.querySelectorAll("button")].filter((e) => getComputedStyle(e).display !== "none");
  const fermer = (rendreFocus) => {
    menu.hidden = true;
    bouton.setAttribute("aria-expanded", "false");
    if (rendreFocus) bouton.focus();
  };
  const ouvrir = () => {
    const panneaux = panneauDe();
    for (const e of menu.querySelectorAll("button")) {
      const panneau = document.getElementById(panneaux[e.id]);
      // Un module placé n'est ni ouvert ni fermé : il est placé, et l'entrée
      // ne prétend pas le contraire (constat 3 de la relecture #72).
      if (panneau && panneau.parentElement && panneau.parentElement.classList.contains("colonne")) {
        e.removeAttribute("aria-pressed");
        e.dataset.etat = "place";
        e.textContent = `${e.dataset.titre} · placé`;
        continue;
      }
      delete e.dataset.etat;
      if (e.dataset.titre) e.textContent = e.dataset.titre;
      e.setAttribute("aria-pressed", panneau && getComputedStyle(panneau).display !== "none" ? "true" : "false");
    }
    menu.hidden = false;
    bouton.setAttribute("aria-expanded", "true");
    const premiere = entrees()[0];
    if (premiere) premiere.focus();
  };
  bouton.addEventListener("click", (e) => { e.stopPropagation(); menu.hidden ? ouvrir() : fermer(true); });
  menu.addEventListener("click", (e) => { if (e.target.closest("button")) fermer(false); });
  menu.addEventListener("keydown", (e) => {
    const liste = entrees();
    const i = liste.indexOf(document.activeElement);
    if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); fermer(true); }
    else if (!liste.length) return;
    else if (e.key === "ArrowDown") { e.preventDefault(); liste[(i + 1) % liste.length].focus(); }
    else if (e.key === "ArrowUp") { e.preventDefault(); liste[(i - 1 + liste.length) % liste.length].focus(); }
  });
  bouton.addEventListener("keydown", (e) => { if (e.key === "Escape" && !menu.hidden) { e.stopPropagation(); fermer(true); } });
  document.addEventListener("click", (e) => { if (!menu.hidden && !e.target.closest(".menu-config")) fermer(false); });
  // Le focus qui quitte le bouton et la liste — Tab, Maj+Tab — referme la liste :
  // elle ne reste pas flottante au-dessus d'une barre qu'on parcourt ailleurs.
  const zone = document.getElementById("zone-configuration");
  zone.addEventListener("focusout", (e) => {
    if (!menu.hidden && e.relatedTarget && !zone.contains(e.relatedTarget)) fermer(false);
  });
})();

// Le panneau Fournisseurs (phase 18, tranche D). La liste ne montre jamais une
// clé : seulement d'où elle vient et une empreinte — huit caractères hexadécimaux
// d'un sha256, qui ne disent rien de la clé mais permettent de reconnaître
// laquelle est posée (contrat §4 : une clé ne se recopie pas, même en partie).
function decrireCle(cle) {
  if (cle.source === "fichier") return `clé enregistrée · empreinte ${echapper(cle.empreinte)}`;
  // Restée en clair dans l'ancien registre : le service n'a pas pu la reprendre
  // (témoin absent ou d'un autre service, sops absent). La ressaisir ici la range
  // dans le fichier chiffré.
  if (cle.source === "clair-a-migrer") return `clé encore en clair dans l'ancien registre · empreinte ${echapper(cle.empreinte)} · à ressaisir ici pour la ranger dans le fichier chiffré`;
  if (cle.source === "environnement") return `clé de l'environnement · empreinte ${echapper(cle.empreinte)}`;
  return "aucune clé";
}

function chargerFournisseurs() {
  return tenter(async () => {
    const { fournisseurs, avertissement } = await appel("GET", "/fournisseurs");
    const alerte = document.getElementById("fournisseurs-avertissement");
    alerte.hidden = !avertissement;
    alerte.textContent = avertissement || "";
    document.getElementById("liste-fournisseurs").innerHTML = fournisseurs.length
      ? fournisseurs.map((f) => `
        <li>
          <div>
            <div class="nom">${echapper(f.nom)}</div>
            <div class="ou description" title="${attribut(f.adresse)}">${echapper(f.adresse)}</div>
            <div class="ou">${decrireCle(f.cle)}</div>
            <div class="ou" data-epreuve="${attribut(f.id)}"></div>
          </div>
          <div style="display:flex; gap: var(--space-2); flex-wrap: wrap;">
            <button type="button" data-fournisseur="${attribut(f.id)}" data-geste="epreuve">Éprouver</button>
            <button type="button" data-fournisseur="${attribut(f.id)}" data-geste="effacement-cle"${f.cle.source === "fichier" ? "" : " disabled"}>Effacer la clé</button>
            <button type="button" data-fournisseur="${attribut(f.id)}" data-geste="suppression">Supprimer</button>
          </div>
        </li>`).join("")
      : `<li><div class="ou">Aucun fournisseur enregistré.</div></li>`;
  });
}


document.getElementById("bouton-enregistrer-fournisseur").onclick = () => tenter(async () => {
  const champCle = document.getElementById("fournisseur-cle");
  const corps = {
    nom: document.getElementById("fournisseur-nom").value,
    adresse: document.getElementById("fournisseur-adresse").value,
    cle: champCle.value,
  };
  // Le champ se vide avant même la réponse : la clé ne reste pas dans la page.
  champCle.value = "";
  await appel("POST", "/fournisseurs", corps);
  document.getElementById("fournisseur-nom").value = "";
  document.getElementById("fournisseur-adresse").value = "";
  await chargerFournisseurs();
});

document.getElementById("fournisseurs").addEventListener("click", (e) => {
  const bouton = e.target.closest("[data-fournisseur]");
  if (!bouton) return undefined;
  const id = bouton.dataset.fournisseur;
  const geste = bouton.dataset.geste;
  if (geste === "suppression" && !confirm("Supprimer ce fournisseur et sa clé ?")) return undefined;
  return tenter(async () => {
    const rep = await appel("POST", `/fournisseurs/${id}/${geste}`, {});
    if (geste === "epreuve") {
      const cible = document.querySelector(`[data-epreuve="${id}"]`);
      if (cible) cible.textContent = rep.repond ? `répond — ${rep.modeles.length} modèle(s) annoncé(s)` : rep.erreur;
      return;
    }
    await chargerFournisseurs();
  });
});

// Le panneau Agents (phase 18, tranche E, US-43). Les agents de base et les
// outils viennent du serveur — le coffre et la machine —, et la liste des
// modèles de l'outil choisi, sondée à chaque changement d'outil.
// Les MCP d'une version (phase 21, US-56) : une case par MCP **que son agent
// déclare**, aucune cochée au départ. Sur un fournisseur direct, rien à cocher :
// la raison s'affiche à la place. Ce qui est tombé (fiche, gabarit, déclaration)
// se dit ici, une fois, jusqu'à ce qu'on recoche.
function blocMcpVersion(v) {
  if (v.mcp_grise) return `<div class="ou mcp-version" data-mcp-de="${attribut(v.id)}">MCP : <span class="muet">${echapper(v.mcp_grise)}</span></div>`;
  const cases = v.mcp_proposes.length
    ? v.mcp_proposes.map((m) => `
        <label class="case-mcp"${m.configurable ? "" : ` title="${attribut(m.raison)}"`}>
          <input type="checkbox" data-version-mcp="${attribut(v.id)}" value="${attribut(m.nom)}"${v.mcp.includes(m.nom) ? " checked" : ""}${m.configurable ? "" : " disabled"}>
          ${echapper(m.nom)}${m.configurable ? "" : ` <span class="muet">(${echapper(m.raison)})</span>`}
        </label>`).join("")
    : `<span class="muet">l'agent « ${echapper(v.agent)} » ne déclare aucun MCP</span>`;
  const disparus = v.mcp_disparus.length
    ? `<div class="ou"><span class="raison">MCP retirés</span> ${v.mcp_disparus.map((d) => `${echapper(d.nom)} <span class="muet">(${echapper(d.raison)})</span>`).join(", ")} — décochés ; recochez-les quand ils seront revenus.</div>`
    : "";
  const avertissement = v.mcp_avertissement ? `<div class="ou muet">${echapper(v.mcp_avertissement)}</div>` : "";
  return `<div class="ou mcp-version" data-mcp-de="${attribut(v.id)}">MCP : ${cases}</div>${disparus}${avertissement}`;
}

// L'effort de réflexion d'une version (phase 21, tranche B, US-58) : quatre
// niveaux lisibles, « aucun » coupant la réflexion. Un niveau impossible reste visible, inactif, et dit pourquoi
// en survol ; un niveau qui ne change rien le dit aussi, dans son libellé.
const LIBELLES_EFFORT = { aucun: "aucun", faible: "faible", normal: "normal", eleve: "élevé" };

// Une seule copie de la raison d'orphelinat, rendue par les deux chemins
// (ouverture de l'édition et re-rendu pendant l'édition) — relecture #91,
// 4e passe, FAIBLE T1 : une phrase écrite deux fois n'est gardée qu'une fois.
// L'outil d'une version a disparu (Ollama retiré en phase 27, pont
// désinstallé) : le sélecteur ne peut pas le montrer, la page le dit.
function texteRaisonOutil(v) {
  return `L'outil « ${v.outil} » n'est plus disponible : choisissez-en un autre pour enregistrer cette version, ou supprimez-la.`;
}

function texteRaisonOrpheline(v) {
  return `L'agent « ${v.agent} » n'est plus déclaré par le coffre : choisissez un agent déclaré pour enregistrer cette version.`;
}

// US-66/67 (phase 24, tranche E2) : le panneau Agents restructuré. Le
// formulaire de création se déplie depuis le bouton du haut ; la liste montre
// les noms seuls, un clic sur un nom ouvre l'édition (le même formulaire,
// pré-rempli, avec les réglages effort et MCP) ; la version par défaut se
// choisit dans un sous-menu déroulant (motif du menu Apparence).
let dernieresVersions = [];
let versionEnEdition = null;

function chargerVersions() {
  return tenter(async () => {
    const { versions, agents, outils, defaut } = await appel("GET", "/versions");
    // Cadrage 2026-11-06 : deux catalogues. Seules les versions « agent » ouvrent
    // une conversation (choix de la conversation, version par défaut, liste du
    // panneau Agents) ; les « sous-agent » vivent dans leur propre page.
    const toutes = Array.isArray(versions) ? versions : [];
    const versionsAgent = toutes.filter((v) => (v.catalogue || "agent") !== "sous-agent");
    // US-78 : le choix de version de la conversation suit le panneau Agents.
    versionsConnues = versionsAgent;
    afficherChoixVersionCourante();
    dernieresVersions = toutes;
    document.getElementById("menu-version-defaut").innerHTML =
      `<button type="button" data-version-defaut="" aria-pressed="${!defaut}">— aucune —</button>`
      // La version par défaut reste listée même devenue orpheline : la coche
      // doit rester lisible (relecture #91, FAIBLE 4). Une version de sous-agent
      // n'y figure pas : elle n'ouvre pas de conversation.
      + versionsAgent.filter((v) => !v.orpheline || v.id === defaut).map((v) =>
        `<button type="button" data-version-defaut="${attribut(v.id)}" aria-pressed="${v.id === defaut}">${echapper(v.nom)}${v.orpheline ? ` <span class="statut-orpheline">orpheline</span>` : ""}</button>`).join("");
    // Sous-menu par agent (cadrage 2026-11-06) : les versions d'agent sont
    // groupées sous leur agent, dépliable au clic (même motif que les menus).
    const groupes = [];
    for (const v of versionsAgent) {
      let g = groupes.find((x) => x.agent === v.agent);
      if (!g) { g = { agent: v.agent, versions: [] }; groupes.push(g); }
      g.versions.push(v);
    }
    document.getElementById("liste-versions").innerHTML = versionsAgent.length
      ? groupes.map((g) => `
        <li>
          <button type="button" class="nom-version" data-groupe-agent="${attribut(g.agent)}" aria-expanded="false">${echapper(g.agent)} ▾</button>
          <ul class="sous-menu-agent" hidden>
            ${g.versions.map((v) => `
        <li>
          <button type="button" class="nom-version" data-ouvrir-version="${attribut(v.id)}">${echapper(v.nom)}${v.orpheline ? ` <span class="statut-orpheline" title="${attribut(texteRaisonOrpheline(v))}">orpheline</span>` : ""}${v.outil_disparu ? ` <span class="statut-orpheline" title="${attribut(texteRaisonOutil(v))}">outil disparu</span>` : ""}${v.niveau && v.niveau !== "prudent" ? ` <span class="niveau-version" title="Les conversations ouvertes sur cette version partent à ce niveau d'autorisation">${echapper(v.niveau)}</span>` : ""}</button>
        </li>`).join("")}
          </ul>
        </li>`).join("")
      // Un module dont la fonction manque le dit dans son cadre (critère de la
      // tranche B) : sans agent déclaré par le coffre, aucune version ne peut
      // naître — c'est l'absence d'agents qui se dit, pas un appel à créer.
      : agents.length
        ? `<li><div class="ou">Aucune version — créez-en une avec le bouton du haut.</div></li>`
        : `<li><div class="ou">Le coffre ne déclare aucun agent — une version reprend le rôle d'un agent du coffre.</div></li>`;
    if (versionEnEdition && !versions.some((v) => v.id === versionEnEdition)) fermerFormulaireVersion();
    // Sans agent, aucune version ne peut naître : le bouton est inactif et le
    // dit, plutôt qu'un refus après coup (remarque R4). Posé avant les branches :
    // la reconstruction des sélecteurs peut attendre le réseau (chargerModelesDeLOutil),
    // et l'inactivité ne doit pas dépendre de cette attente.
    document.getElementById("bouton-creer-version-deplier").disabled = !agents.length;
    document.getElementById("version-raison").hidden = !!agents.length;
    if (versionEnEdition) {
      // Un refus (MCP, effort) recharge la liste : le formulaire d'édition
      // ouvert re-rend ses blocs MCP et effort depuis l'état enregistré —
      // une case forcée revient à ce qui est vraiment enregistré. Les champs
      // de saisie (nom, agent, outil, modèle) ne sont pas touchés : les
      // sélecteurs ne sont pas reconstruits pendant une édition (relecture
      // #91, FAIBLE 6 — reconstruire « version-agent » d'une version orpheline
      // la réaffecterait au premier agent déclaré).
      const enEdition = versions.find((v) => v.id === versionEnEdition);
      const blocMcp = document.getElementById("bloc-version-mcp");
      blocMcp.innerHTML = enEdition.orpheline ? "" : blocMcpVersion(enEdition);
      blocMcp.hidden = enEdition.orpheline;
      document.getElementById("version-effort").value = enEdition.effort;
      const raisonOrpheline = document.getElementById("version-raison-orpheline");
      raisonOrpheline.hidden = !enEdition.orpheline;
      if (enEdition.orpheline) raisonOrpheline.textContent = texteRaisonOrpheline(enEdition);
    } else {
      const choixAgent = document.getElementById("version-agent");
      const agentAvant = choixAgent.value;
      choixAgent.innerHTML = agents.map((a) => `<option value="${attribut(a)}">${echapper(a)}</option>`).join("");
      if (agents.includes(agentAvant)) choixAgent.value = agentAvant;
      const choixOutil = document.getElementById("version-outil");
      const outilAvant = choixOutil.value;
      choixOutil.innerHTML = outils.map((o) => `<option value="${attribut(o.id)}">${echapper(o.nom)}</option>`).join("");
      if (outils.some((o) => o.id === outilAvant)) choixOutil.value = outilAvant;
      else await chargerModelesDeLOutil();
    }
  });
}

function chargerModelesDeLOutil() {
  const outil = document.getElementById("version-outil").value;
  const choix = document.getElementById("version-modele-choix");
  const libre = document.getElementById("version-modele-libre");
  const etat = document.getElementById("version-modeles-etat");
  choix.hidden = true;
  libre.hidden = true;
  if (!outil) { etat.textContent = ""; return undefined; }
  etat.textContent = "Interrogation de l'outil…";
  return tenter(async () => {
    const rep = await appel("GET", `/outils/modeles?outil=${encodeURIComponent(outil)}`);
    // Une réponse arrivée après un autre changement d'outil ne s'affiche pas.
    if (document.getElementById("version-outil").value !== outil) return;
    if (rep.expose) {
      choix.innerHTML = `<option value="">défaut de l'outil (${echapper(rep.defaut || "?")})</option>`
        + rep.modeles.map((m) => `<option value="${attribut(m)}">${echapper(m)}</option>`).join("");
      choix.hidden = false;
      etat.textContent = `${rep.modeles.length} modèle(s) proposé(s) par l'outil.`;
    } else {
      // Aucun choix décoratif : l'outil n'en expose pas, on le dit, et la
      // saisie reste libre.
      libre.hidden = false;
      etat.textContent = rep.repond === false ? rep.erreur : rep.message;
    }
  });
}

// Cadrage 2026-11-06 : la page « Sous-agents » liste les versions du catalogue
// « sous-agent », avec la raison quand `lancable` les refuse (même juge que
// l'enum de proposer_sous_agent, exposé par GET /versions).
function chargerSousAgents() {
  return tenter(async () => {
    const { versions } = await appel("GET", "/versions");
    const sous = (Array.isArray(versions) ? versions : [])
      .filter((v) => (v.catalogue || "agent") === "sous-agent");
    document.getElementById("liste-sous-agents").innerHTML = sous.length
      ? sous.map((v) => `
        <li>
          <button type="button" class="nom-version" data-ouvrir-version="${attribut(v.id)}">${echapper(v.nom)}${v.lancable === false ? ` <span class="statut-orpheline" title="${attribut(v.lancable_raison || "")}">non lançable</span>` : ""}${v.lancable === true ? ` <span class="niveau-version" title="Proposée par proposer_sous_agent">lançable</span>` : ""}</button>
        </li>`).join("")
      : `<li><div class="ou">Aucune version de sous-agent — créez-en une avec le bouton du haut.</div></li>`;
  });
}

// Le formulaire partagé vit dans le panneau d'où part le geste : créer/éditer
// depuis la page « Sous-agents » ne bascule pas sur l'écran Agents (bug UX
// remonté par Kev : il recréait des agents en croyant créer des sous-agents).
function placerFormulaireVersion(dansSousAgents) {
  const formulaire = document.getElementById("formulaire-version");
  // Par l'identifiant du panneau, puis dans le panneau : le même élément, et le
  // harnais de page (qui n'a pas `document.querySelector`) peut le suivre.
  const panneau = document.getElementById(dansSousAgents ? "sous-agents" : "agents");
  const destination = panneau ? panneau.querySelectorAll(".panel-body")[0] : null;
  if (destination && formulaire.parentElement !== destination) {
    destination.appendChild(formulaire);
  }
}

function fermerFormulaireVersion() {
  versionEnEdition = null;
  const formulaire = document.getElementById("formulaire-version");
  formulaire.hidden = true;
  // Le marqueur de fin d'édition ne survit pas à la fermeture (relecture #91,
  // FAIBLE 2) : rouvrir le formulaire montre une création, pas l'édition d'une
  // version encore marquée.
  delete formulaire.dataset.versionEdition;
  document.getElementById("bouton-creer-version-deplier").setAttribute("aria-expanded", "false");
  document.getElementById("formulaire-version-titre").textContent = "Créer une version";
  document.getElementById("bouton-creer-version").textContent = "Créer la version";
  document.getElementById("bouton-supprimer-version").hidden = true;
  document.getElementById("bloc-version-effort").hidden = true;
  document.getElementById("bloc-version-mcp").hidden = true;
  document.getElementById("version-raison-orpheline").hidden = true;
  document.getElementById("version-raison-outil").hidden = true;
  document.getElementById("version-nom").value = "";
  document.getElementById("version-modele-libre").value = "";
  document.getElementById("version-ecrire").checked = false;
  document.getElementById("version-niveau").value = "prudent";
  document.getElementById("version-catalogue").value = "agent";
}

function basculerFormulaireVersion() {
  placerFormulaireVersion(false);
  const formulaire = document.getElementById("formulaire-version");
  if (formulaire.hidden) {
    fermerFormulaireVersion();
    formulaire.hidden = false;
    document.getElementById("bouton-creer-version-deplier").setAttribute("aria-expanded", "true");
  } else {
    fermerFormulaireVersion();
  }
}

async function ouvrirEditionVersion(id, depuisSousAgents = false) {
  const v = dernieresVersions.find((x) => x.id === id);
  if (!v) return;
  placerFormulaireVersion(depuisSousAgents);
  versionEnEdition = id;
  document.getElementById("formulaire-version-titre").textContent =
    depuisSousAgents ? `Modifier le sous-agent « ${v.nom} »` : `Modifier « ${v.nom} »`;
  document.getElementById("bouton-creer-version").textContent = "Enregistrer";
  document.getElementById("bouton-supprimer-version").hidden = false;
  document.getElementById("version-nom").value = v.nom;
  document.getElementById("version-agent").value = v.agent;
  document.getElementById("version-outil").value = v.outil;
  const raisonOutil = document.getElementById("version-raison-outil");
  raisonOutil.textContent = v.outil_disparu ? texteRaisonOutil(v) : "";
  raisonOutil.hidden = !v.outil_disparu;
  await chargerModelesDeLOutil();
  const choix = document.getElementById("version-modele-choix");
  if (!choix.hidden) {
    if (![...choix.options].some((o) => o.value === v.modele)) {
      const opt = document.createElement("option");
      opt.value = v.modele;
      opt.textContent = v.modele || "défaut de l'outil";
      choix.appendChild(opt);
    }
    choix.value = v.modele;
  } else {
    document.getElementById("version-modele-libre").value = v.modele;
  }
  document.getElementById("version-ecrire").checked = !!v.ecrire;
  document.getElementById("version-catalogue").value = v.catalogue === "sous-agent" ? "sous-agent" : "agent";
  // Un niveau sans option (écrit à la main) retombe sur Prudent plutôt que
  // sur un choix vide que l'enregistrement refuserait.
  const choixNiveauVersion = document.getElementById("version-niveau");
  choixNiveauVersion.value = v.niveau || "prudent";
  if (!choixNiveauVersion.value) choixNiveauVersion.value = "prudent";
  const selectEffort = document.getElementById("version-effort");
  selectEffort.innerHTML = ["aucun", "faible", "normal", "eleve"].map((n) => {
    const niveau = (v.effort_niveaux || {})[n] || { possible: true, raison: "" };
    const note = niveau.possible && niveau.raison ? ` (${niveau.raison})` : "";
    return `<option value="${n}"${n === v.effort ? " selected" : ""}${niveau.possible ? "" : " disabled"}${niveau.raison ? ` title="${attribut(niveau.raison)}"` : ""}>${LIBELLES_EFFORT[n]}${echapper(note)}</option>`;
  }).join("");
  document.getElementById("bloc-version-effort").hidden = false;
  const blocMcp = document.getElementById("bloc-version-mcp");
  blocMcp.innerHTML = v.orpheline ? "" : blocMcpVersion(v);
  blocMcp.hidden = v.orpheline;
  // Une version orpheline le dit dans le formulaire aussi : le diagnostic ne
  // vivait pas que dans la liste (relecture #91, FAIBLE 7).
  const raisonOrpheline = document.getElementById("version-raison-orpheline");
  raisonOrpheline.hidden = !v.orpheline;
  if (v.orpheline) raisonOrpheline.textContent = texteRaisonOrpheline(v);
  document.getElementById("formulaire-version").hidden = false;
  // Marqueur de fin : le formulaire est entièrement pré-rempli (le select
  // d'effort compris, posé après la sonde des modèles) — les scénarios
  // l'attendent plutôt qu'un délai.
  document.getElementById("formulaire-version").dataset.versionEdition = id;
  document.getElementById("bouton-creer-version-deplier").setAttribute("aria-expanded", "true");
}

document.getElementById("version-outil").addEventListener("change", () => chargerModelesDeLOutil());

document.getElementById("bouton-creer-version-deplier").onclick = () => basculerFormulaireVersion();
document.getElementById("bouton-annuler-version").onclick = () => fermerFormulaireVersion();
document.getElementById("bouton-supprimer-version").onclick = () => {
  if (!versionEnEdition) return undefined;
  if (!confirm("Supprimer cette version ? L'agent du coffre n'est pas touché.")) return undefined;
  return tenter(async () => {
    await appel("POST", `/versions/${versionEnEdition}/suppression`, {});
    await chargerVersions();
    fermerFormulaireVersion();
  });
};
document.getElementById("bouton-creer-version").onclick = () => tenter(async () => {
  const choix = document.getElementById("version-modele-choix");
  const modele = choix.hidden ? document.getElementById("version-modele-libre").value : choix.value;
  const corps = {
    nom: document.getElementById("version-nom").value,
    agent: document.getElementById("version-agent").value,
    outil: document.getElementById("version-outil").value,
    modele,
    ecrire: document.getElementById("version-ecrire").checked,
    niveau: document.getElementById("version-niveau").value,
    catalogue: document.getElementById("version-catalogue").value,
  };
  if (versionEnEdition) await appel("POST", `/versions/${versionEnEdition}/edition`, corps);
  else await appel("POST", "/versions", corps);
  await chargerVersions();
  fermerFormulaireVersion();
});

// Cocher, décocher : la liste entière de la version part, et le serveur refuse
// ici — à la coche — un MCP qui ne peut pas partir. Un refus recharge la liste :
// la case revient à ce qui est vraiment enregistré. L'effort ne se règle plus
// que dans le formulaire d'édition (US-66) : le select porte l'id
// « version-effort » et n'est servi que quand une version est ouverte.
// Délégué au document filtré par le formulaire lui-même : le formulaire peut
// vivre sous #agents comme sous #sous-agents (il se déplace avec le geste).
// Posé sur les deux panneaux où le formulaire peut vivre, et non sur `document` :
// un écouteur d'élément est un geste que le harnais de page relève et éprouve.
function surChangementVersion(e) {
  const cible = e.target;
  if (!cible.closest || !cible.closest("#formulaire-version")) return undefined;
  if (cible.id === "version-effort" && versionEnEdition) {
    return tenter(async () => {
      try { await appel("POST", `/versions/${versionEnEdition}/effort`, { effort: cible.value }); }
      finally { await chargerVersions(); }
    });
  }
  if (!cible.dataset || !cible.dataset.versionMcp) return undefined;
  const id = cible.dataset.versionMcp;
  // Les cases de **cette** version : on les lit dans son bloc, pas dans la page.
  const bloc = cible.closest ? cible.closest("[data-mcp-de]") : null;
  const coches = bloc ? [...bloc.querySelectorAll("input[type=checkbox]:checked")].map((c) => c.value) : [];
  return tenter(async () => {
    try { await appel("POST", `/versions/${id}/mcp`, { mcp: coches }); }
    finally { await chargerVersions(); }
  });
}
for (const id of ["agents", "sous-agents"]) {
  const panneau = document.getElementById(id);
  if (panneau) panneau.addEventListener("change", surChangementVersion);
}

// Un clic sur un nom de la liste ouvre l'édition de cette version (US-66).
document.getElementById("agents").addEventListener("click", (e) => {
  const groupe = e.target.closest ? e.target.closest("[data-groupe-agent]") : null;
  if (groupe) {
    const sous = groupe.parentElement.querySelector(".sous-menu-agent");
    if (sous) {
      sous.hidden = !sous.hidden;
      groupe.setAttribute("aria-expanded", sous.hidden ? "false" : "true");
    }
    return undefined;
  }
  const ouvrir = e.target.closest ? e.target.closest("[data-ouvrir-version]") : null;
  if (!ouvrir) return undefined;
  return ouvrirEditionVersion(ouvrir.dataset.ouvrirVersion);
});

// Cadrage 2026-11-06 : la page « Sous-agents » porte sa propre création et son
// édition — le formulaire partagé vit dans le panneau Agents, ouvert ici avec
// le catalogue pré-rempli.
async function ouvrirFormulaireDepuisSousAgents(id) {
  // Rester sur la page « Sous-agents » : le formulaire s'y affiche, l'écran de
  // navigation ne bascule pas sur Agents. Les versions sont chargées par le
  // chargeur du module (chargerSousAgents -> GET /versions) ; à défaut, relire.
  if (!dernieresVersions || !dernieresVersions.length) await chargerVersions();
  placerFormulaireVersion(true);
  if (id) {
    await ouvrirEditionVersion(id, true);
    return undefined;
  }
  const formulaire = document.getElementById("formulaire-version");
  // Toujours réinitialiser : un formulaire encore ouvert en édition gardait
  // l'id en édition, et « créer » devenait une édition déguisée (conversion
  // silencieuse d'un agent en sous-agent).
  fermerFormulaireVersion();
  formulaire.hidden = false;
  document.getElementById("formulaire-version-titre").textContent = "Créer un sous-agent";
  document.getElementById("bouton-creer-version").textContent = "Créer le sous-agent";
  document.getElementById("version-catalogue").value = "sous-agent";
  return undefined;
}
document.getElementById("sous-agents").addEventListener("click", (e) => {
  if (e.target.closest && e.target.closest("#bouton-creer-sous-agent")) {
    return ouvrirFormulaireDepuisSousAgents(null);
  }
  const ouvrir = e.target.closest ? e.target.closest("[data-ouvrir-version]") : null;
  if (!ouvrir) return undefined;
  return ouvrirFormulaireDepuisSousAgents(ouvrir.dataset.ouvrirVersion);
});

// Sous-menu « Version par défaut ▾ » (US-67) : le motif du menu Apparence —
// dépliage au clic, fermeture au choix, à Échap, ou au clic dehors ; les
// flèches déplacent le focus entre les entrées.
(() => {
  const bouton = document.getElementById("bouton-version-defaut");
  const menu = document.getElementById("menu-version-defaut");
  const fermer = (rendreFocus) => {
    menu.hidden = true;
    bouton.setAttribute("aria-expanded", "false");
    // Le harnais exerce ce geste sur un élément sans `focus`.
    if (rendreFocus && typeof bouton.focus === "function") bouton.focus();
  };
  bouton.onclick = (e) => {
    // Le harnais exerce ce geste avec un événement sans `stopPropagation`.
    if (e && e.stopPropagation) e.stopPropagation();
    if (menu.hidden) { menu.hidden = false; bouton.setAttribute("aria-expanded", "true"); }
    else fermer(true);
  };
  menu.addEventListener("click", (e) => {
    const cible = e.target.closest ? e.target.closest("[data-version-defaut]") : null;
    if (!cible) return;
    e.stopPropagation();
    const version = cible.dataset.versionDefaut;
    tenter(async () => { await appel("POST", "/versions/defaut", { version }); await chargerVersions(); });
    fermer(false);
  });
  menu.addEventListener("keydown", (e) => {
    const liste = [...menu.querySelectorAll("button")];
    const i = liste.indexOf(document.activeElement);
    if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); fermer(true); }
    else if (!liste.length) return;
    else if (e.key === "ArrowDown") { e.preventDefault(); liste[(i + 1) % liste.length].focus(); }
    else if (e.key === "ArrowUp") { e.preventDefault(); liste[(i - 1 + liste.length) % liste.length].focus(); }
  });
  bouton.addEventListener("keydown", (e) => { if (e.key === "Escape" && !menu.hidden) { e.stopPropagation(); fermer(true); } });
  document.addEventListener("click", (e) => { if (!menu.hidden && !e.target.closest("#menu-version-defaut") && !e.target.closest("#bouton-version-defaut")) fermer(false); });
})();

// --- La coque grand écran (phase 18, tranche F, US-48) ---------------------
// Le panneau de gauche : les sessions et les chantiers en cours, ensemble.
// La version du fil courant (US-59) : on sait sur quoi l'on travaille — et donc
// ce que l'on paie en outils. Elle se lit dans l'invite de la zone de message,
// pas sous le fil, qui ne garde que le contexte et ↻ (US-50).
function afficherVersionCourante() {
  const zone = document.getElementById("instruction");
  const s = derniereListeSessions.find((x) => x.id === idSessionCourante);
  zone.placeholder = !s ? "Lancer une tâche…"
    : s.version ? `Lancer une tâche — version ${s.version}…`
    : `Lancer une tâche — ${s.agent}, sans version, aucun MCP…`;
}

// Le choix de version de la conversation courante (sous « Envoyer », à côté
// du niveau d'autorisation) suit l'état de la session : `dernierEtat` — relu
// à chaque événement SSE par `rafraichir` — est prioritaire, la liste des
// sessions est le repli (relecture PR #88, MOYEN 3).
function afficherChoixVersionCourante() {
  const s = (dernierEtat && dernierEtat.id === idSessionCourante)
    ? dernierEtat
    : derniereListeSessions.find((x) => x.id === idSessionCourante);
  afficherChoixVersion(s);
}

// US-78, US-82 (phase 27) : les versions où la conversation peut passer —
// toutes celles de son agent, quel que soit l'outil (le serveur exige le même
// agent). Les versions dont l'outil a disparu ne sont pas proposées.
async function afficherChoixVersion(s) {
  const choix = document.getElementById("choix-version");
  if (!choix) return;
  if (!s || s.equipe) { choix.hidden = true; return; }
  if (versionsConnues === null) {
    // Une lecture en échec laisse le cache vide (null) : elle sera retentée au
    // rendu suivant, au lieu de figer « aucune version » (relecture PR #99).
    try { const r = await appel("GET", "/versions"); versionsConnues = (Array.isArray(r && r.versions) ? r.versions : []).filter((v) => (v.catalogue || "agent") !== "sous-agent"); } catch (e) { choix.hidden = true; return; }
    // Une réponse arrivée après un changement de conversation ne s'affiche pas.
    if (s.id !== idSessionCourante) return;
  }
  const compatibles = (versionsConnues || []).filter((v) => v.agent === s.agent && !v.outil_disparu && !v.orpheline);
  const actuelle = compatibles.some((v) => v.id === s.version_id) ? s.version_id : "";
  if (!compatibles.length || (compatibles.length === 1 && actuelle)) { choix.hidden = true; return; }
  choix.innerHTML = (actuelle ? "" : `<option value="" selected disabled>version : ${echapper(s.version || "aucune")}</option>`)
    + compatibles.map((v) => `<option value="${echapper(v.id)}"${v.id === actuelle ? " selected" : ""}>version : ${echapper(v.nom)}</option>`).join("");
  choix.hidden = false;
}
// US-83 : le changement attend la réponse à « continuer ou repartir à vide »
// quand le fil a déjà des échanges ; sur un fil vide, il part tout de suite.
// La conversation visée est figée au moment du choix : un changement de
// conversation pendant la question ne la déplace pas (relecture PR #101).
function fermerReprise(rendreFocus) {
  document.getElementById("reprise-version").hidden = true;
  versionDemandee = null;
  sessionDemandee = null;
  if (rendreFocus) document.getElementById("choix-version").focus();
}
function changerVersion(reprise) {
  const id = sessionDemandee || idSessionCourante;
  const version = versionDemandee;
  fermerReprise(true);
  return tenter(async () => {
    if (!id || !version) return;
    try {
      await appel("POST", `/sessions/${id}/version`, { version, reprise });
    } finally {
      // Les versions ont pu changer au panneau Agents : relues au prochain rendu.
      versionsConnues = null;
      rafraichir();
    }
  });
}
document.getElementById("choix-version").onchange = (e) => tenter(async () => {
  if (!idSessionCourante || !e.target.value) return;
  versionDemandee = e.target.value;
  sessionDemandee = idSessionCourante;
  const nom = e.target.selectedOptions[0] ? e.target.selectedOptions[0].textContent.replace(/^version : /, "") : "";
  // Un fil inconnu n'est pas un fil vide : on le relit avant de décider de ne
  // rien demander (relecture PR #101, FAIBLE 3).
  let fil = dernierFil && dernierFil.id === sessionDemandee ? dernierFil.tours : null;
  if (!Array.isArray(fil)) {
    const vise = sessionDemandee;
    fil = (await appel("GET", `/sessions/${vise}`)).tours || [];
    // Une lecture revenue après un changement de conversation ne pose rien.
    if (vise !== idSessionCourante || sessionDemandee !== vise) return;
  }
  if (!fil.length) { await changerVersion("vierge"); return; }
  document.getElementById("reprise-version-question").textContent =
    `Passer à « ${nom} » : la nouvelle version reprend-elle la conversation ? Continuer lui transmet la transcription des derniers échanges (sans le raisonnement).`;
  document.getElementById("reprise-version").hidden = false;
  document.getElementById("reprise-continuer").focus();
});
document.getElementById("reprise-continuer").onclick = () => changerVersion("continuer");
document.getElementById("reprise-vierge").onclick = () => changerVersion("vierge");
function annulerReprise() {
  fermerReprise(true);
  versionsConnues = null;
  afficherChoixVersionCourante();
}
document.getElementById("reprise-annuler").onclick = annulerReprise;
// Échap referme la question comme « Annuler » (relecture PR #101, FAIBLE 7).
document.getElementById("reprise-version").onkeydown = (e) => {
  if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); annulerReprise(); }
};

// US-69 (phase 24, tranche E4) : le module Conversations est rétractable.
// Le bouton ▾ dans l'en-tête cache/rappelle le contenu ; le bouton « + » suit
// le module et disparaît avec lui. La rétraction est un état local (pas
// enregistré au serveur) : le module reste dans la disposition, seul son
// contenu est caché. Quand le module est rétracté et que sa colonne ne
// contient que lui, le fil prend la première colonne — sauf si d'autres
// modules y sont placés. Le drapeau `conversationsRetractees` est déclaré
// plus haut (avec `dispositionCourante`) pour être dans la portée de
// `appliquerDisposition`, appelée au chargement.
function basculerConversations() {
  conversationsRetractees = !conversationsRetractees;
  const panneau = document.getElementById("panneau-gauche");
  const bouton = document.getElementById("bouton-retracter-conversations");
  if (conversationsRetractees) {
    panneau.classList.add("retracte");
    bouton.setAttribute("aria-expanded", "false");
    bouton.setAttribute("aria-label", "Déplier les conversations");
    bouton.title = "Déplier les conversations";
  } else {
    panneau.classList.remove("retracte");
    bouton.setAttribute("aria-expanded", "true");
    bouton.setAttribute("aria-label", "Rétracter les conversations");
    bouton.title = "Rétracter / déplier les conversations";
  }
  // Réapplique la disposition courante : appliquerDisposition réduit la
  // colonne de « conversations » à 48 px quand il est rétracté (si elle ne
  // contient que lui), libérant visuellement la première colonne pour le fil.
  appliquerDisposition(dispositionCourante);
}

// Le dossier d'un carnet relatif : « 0-PROJETS/x/carnets/y.md » →
// « 0-PROJETS/x » — le chantier, tel que `GET /chantiers` le rend. Partagé
// par « Chantiers en cours » (indexer les sessions par dossier) et
// « Sessions » (détecter les sessions dont le chantier n'est plus en cours).
function dossierDeCarnet(carnet) {
  const parties = (carnet || "").split("/");
  return parties.length >= 3 ? parties.slice(0, -2).join("/") : "";
}

// US-68 (phase 24, tranche E3) : la section « Sessions » liste les sessions
// **sans chantier**, plus — depuis la correction de la relecture PR #93 —
// les sessions dont le chantier n'est **plus en cours** (carnet passé à
// `clos`, dossier renommé) : elles ne sont dans aucune des deux sections
// sinon, et une session ouverte ne doit pas disparaître du panneau.
// Les sessions sous chantier en cours sont regroupées dans
// « Chantiers en cours » — une ligne par chantier, la dernière session ouverte.
function rendreConversations() {
  afficherVersionCourante();
  afficherChoixVersionCourante();
  const liste = document.getElementById("liste-sessions");
  const dossiersEnCours = new Set(derniereListeChantiers.map((c) => c.dossier));
  const sansChantier = derniereListeSessions.filter((s) => {
    if (!s.chantier) return true;
    return !dossiersEnCours.has(dossierDeCarnet(s.chantier));
  });
  const avecChantier = derniereListeSessions.some((s) => s.chantier);
  liste.innerHTML = sansChantier.length
    ? sansChantier.map((s) => `
      <li>
        <button type="button" class="nom-conv" data-ouvrir-session="${attribut(s.id)}"${s.id === idSessionCourante ? ' aria-current="true"' : ""}>${echapper(s.nom || `${s.agent} · ${s.modele}`)}</button>
        <button type="button" class="geste" data-renommer-session="${attribut(s.id)}" aria-label="Renommer « ${attribut(s.nom || s.agent)} »" title="Renommer"><svg class="icone-svg" viewBox="0 0 16 16" width="14" height="14" aria-hidden="true" focusable="false"><path d="M11.5 1.5l3 3L5 14H2v-3z" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linejoin="round"/></svg></button>
        <button type="button" class="geste" data-supprimer-session="${attribut(s.id)}" aria-label="Supprimer « ${attribut(s.nom || s.agent)} »" title="Supprimer"><svg class="icone-svg" viewBox="0 0 16 16" width="14" height="14" aria-hidden="true" focusable="false"><path d="M2.5 4h11M6 4V2.5h4V4M4 4l.8 9.5h6.4L12 4" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linejoin="round"/></svg></button>
      </li>`).join("")
    // US-68 (relecture PR #89, FAIBLE 1) : quand toutes les sessions sont sous
    // chantier, « Sessions » est vide mais « Chantiers en cours » ne l'est pas —
    // le message ne doit pas dire « aucune session » (ce serait contradictoire).
    : `<li><span class="aide">${avecChantier ? "Aucune session simple — les sessions de chantier sont en dessous." : "Aucune session — « + » pour en ouvrir une."}</span></li>`;
}

// US-73 (phase 25, tranche F1, amende US-68) : « Chantiers en cours » liste
// les **chantiers du coffre** — le nom du chantier en premier, la date et
// l'heure de la dernière session en dessous — même quand le chantier n'a
// aucune session ouverte. Un clic rouvre la dernière session du chantier si
// elle existe, ouvre une session neuve sur ce chantier sinon. Les gestes
// renommer/supprimer ne s'appliquent qu'aux sessions : présents sur une ligne
// avec session (ils visent la dernière), absents sans session.
// Tri : le chantier avec la session la plus récente en premier ; les chantiers
// sans session à la fin, triés par `modifie_le` du carnet (le plus récent
// d'abord — c'est aussi l'ordre de `GET /chantiers`).
// Le chantier est le **dossier** : une session porte le carnet de sa naissance,
// mais `GET /chantiers` rend une entrée par dossier (le carnet le plus récent
// le représente). La dernière session se cherche donc par **dossier** — un
// chantier peut avoir plusieurs carnets, la session est sur l'un d'eux.
function rendreChantiersEnCours() {
  const liste = document.getElementById("liste-chantiers-gauche");
  // Dernière session par chantier (dossier) : pour chaque session avec un
  // chantier, celle dont `cree` est le plus grand.
  const dernieres = new Map();
  for (const s of derniereListeSessions) {
    if (!s.chantier) continue;
    const dossier = dossierDeCarnet(s.chantier);
    if (!dossier) continue;
    const courant = dernieres.get(dossier);
    if (!courant || (s.cree || 0) > (courant.cree || 0)) dernieres.set(dossier, s);
  }
  const lignes = [...derniereListeChantiers].sort((a, b) => {
    const sa = dernieres.get(a.dossier), sb = dernieres.get(b.dossier);
    // Un chantier avec session passe devant un chantier sans session ; entre
    // deux chantiers avec session, la session la plus récente gagne ; entre
    // deux sans session, `modifie_le` départage (le carnet touché en dernier
    // en premier — `GET /chantiers` les rend déjà dans cet ordre).
    if (sa && !sb) return -1;
    if (!sa && sb) return 1;
    if (sa && sb) return (sb.cree || 0) - (sa.cree || 0);
    return (b.modifie_le || 0) - (a.modifie_le || 0);
  });
  // La date et l'heure, au format local « jj/mm/aaaa hh:mm » — formaté à la
  // main, pour ne pas dépendre des réglages régionaux du navigateur.
  const formaterDate = (instant) => {
    const d = new Date(instant * 1000);
    const p = (n) => String(n).padStart(2, "0");
    return `${p(d.getDate())}/${p(d.getMonth() + 1)}/${d.getFullYear()} ${p(d.getHours())}:${p(d.getMinutes())}`;
  };
  liste.innerHTML = lignes.length
    ? lignes.map((c) => {
      const s = dernieres.get(c.dossier);
      // Le bouton porte toujours `data-chantier` (le carnet, l'identité que le
      // serveur attend pour ouvrir) ; avec une session, il porte aussi
      // `data-ouvrir-session` — l'écouteur du panneau teste `ouvrirSession`
      // en premier, le clic rouvre alors la dernière session au lieu d'en
      // créer une neuve.
      const courant = s && s.id === idSessionCourante;
      // US-85 : un projet qui a plusieurs conversations les montre dépliées
      // sous lui, la plus récente en tête ; chacune s'ouvre d'un clic.
      const siennes = derniereListeSessions.filter((x) => x.chantier && dossierDeCarnet(x.chantier) === c.dossier)
        .sort((a, b) => (b.cree || 0) - (a.cree || 0));
      const depliees = siennes.length > 1 ? `
        <ul class="sous-conversations" aria-label="Conversations de ${attribut(c.nom)}">${siennes.map((x) => `
          <li><button type="button" class="nom-conv" data-ouvrir-session="${attribut(x.id)}"${x.id === idSessionCourante ? ' aria-current="true"' : ""}>${echapper(x.nom || x.agent)}</button>
          <span class="sous">${formaterDate(x.cree || 0)}</span>
          <button type="button" class="geste" data-renommer-session="${attribut(x.id)}" aria-label="Renommer « ${attribut(x.nom || x.agent)} »" title="Renommer"><svg class="icone-svg" viewBox="0 0 16 16" width="14" height="14" aria-hidden="true" focusable="false"><path d="M11.5 1.5l3 3L5 14H2v-3z" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linejoin="round"/></svg></button>
          <button type="button" class="geste" data-supprimer-session="${attribut(x.id)}" aria-label="Supprimer « ${attribut(x.nom || x.agent)} »" title="Supprimer"><svg class="icone-svg" viewBox="0 0 16 16" width="14" height="14" aria-hidden="true" focusable="false"><path d="M2.5 4h11M6 4V2.5h4V4M4 4l.8 9.5h6.4L12 4" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linejoin="round"/></svg></button></li>`).join("")}
        </ul>` : "";
      return `
      <li>
        <div class="bloc-nom">
          <button type="button" class="nom-conv" data-chantier="${attribut(c.carnet)}"${s ? ` data-ouvrir-session="${attribut(s.id)}"` : ""}${courant ? ' aria-current="true"' : ""} title="${attribut(c.dossier)}">${echapper(c.nom)}</button>
          <span class="sous">${s ? formaterDate(s.cree || 0) : "aucune session"}</span>
        </div>
        ${s ? `
        <button type="button" class="geste" data-renommer-session="${attribut(s.id)}" aria-label="Renommer « ${attribut(s.nom || s.agent)} »" title="Renommer"><svg class="icone-svg" viewBox="0 0 16 16" width="14" height="14" aria-hidden="true" focusable="false"><path d="M11.5 1.5l3 3L5 14H2v-3z" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linejoin="round"/></svg></button>
        <button type="button" class="geste" data-supprimer-session="${attribut(s.id)}" aria-label="Supprimer « ${attribut(s.nom || s.agent)} »" title="Supprimer"><svg class="icone-svg" viewBox="0 0 16 16" width="14" height="14" aria-hidden="true" focusable="false"><path d="M2.5 4h11M6 4V2.5h4V4M4 4l.8 9.5h6.4L12 4" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linejoin="round"/></svg></button>` : ""}${depliees}
      </li>`;
    }).join("")
    : `<li><span class="aide">Aucun chantier en cours.</span></li>`;
}

function chargerChantiersGauche() {
  // US-73 : la liste des chantiers est relue par chargerSessions() (qui met à
  // jour `derniereListeChantiers`) — le rendu se fait à partir de ce cache.
  return Promise.resolve(rendreChantiersEnCours());
}

// Le tiroir temporaire (phase 20, US-55) se ferme d'un geste — son bouton ✕ ou
// Échap — sans toucher la disposition : chacun de ses modules ouverts est
// refermé, et le tiroir disparaît avec le dernier. Le terminal se range comme
// les autres — par `rangerModule`, comme depuis son entrée : son flux est
// coupé, son shell reste vivant et l'écran se rejouera ; son propre « Fermer »
// tue le shell, lui (phase 15).
function fermerTiroir() {
  const tiroirs = document.getElementById("tiroirs");
  let ferme = false;
  for (const p of [...tiroirs.children]) {
    if (p.classList.contains("poignee") || p.classList.contains("tiroir-tete") || p.style.display === "none") continue;
    const module = MODULES.find((m) => m.element === p.id);
    if (module) rangerModule(module);
    else p.style.display = "none";
    ferme = true;
  }
  return ferme;
}
document.getElementById("fermer-tiroir").onclick = () => fermerTiroir();
document.addEventListener("keydown", (e) => {
  if (e.key !== "Escape") return;
  // Le menu Configuration et le tiroir des conversations gèrent leur propre Échap.
  if (!document.getElementById("menu-configuration").hidden) return;
  if (document.getElementById("panneau-gauche").classList.contains("ouvert-mobile")) return;
  // Échap tapé dans le terminal appartient au shell — y annuler une commande :
  // le tiroir ne se referme pas sous les mains de qui tape.
  if (e.target && e.target.closest && e.target.closest("#terminal")) return;
  if (fermerTiroir()) e.preventDefault();
});

// Sur téléphone : le tiroir des conversations, ouvert par ☰, fermé par Échap
// ou un clic à côté.
function tiroirConversations(ouvrir) {
  document.getElementById("panneau-gauche").classList.toggle("ouvert-mobile", ouvrir);
  document.getElementById("bouton-conversations").setAttribute("aria-expanded", ouvrir ? "true" : "false");
}
document.getElementById("bouton-conversations").onclick = (e) => {
  if (e && e.stopPropagation) e.stopPropagation();
  tiroirConversations(!document.getElementById("panneau-gauche").classList.contains("ouvert-mobile"));
};
document.addEventListener("keydown", (e) => {
  if (e.key === "Escape" && document.getElementById("panneau-gauche").classList.contains("ouvert-mobile")) {
    tiroirConversations(false);
    // Fermé au clavier, le focus revient au bouton qui l'avait ouvert.
    document.getElementById("bouton-conversations").focus();
  }
});
document.addEventListener("click", (e) => {
  const gauche = document.getElementById("panneau-gauche");
  if (gauche.classList.contains("ouvert-mobile") && e.target && e.target.closest && !e.target.closest("#panneau-gauche")) tiroirConversations(false);
});

document.getElementById("bouton-plus-session").onclick = () => {
  const bloc = document.getElementById("nouvelle-session");
  tiroirConversations(false);
  if (bloc.style.display !== "block") return document.getElementById("bouton-nouvelle").onclick();
  return undefined;
};

// US-69 (phase 24, tranche E4) : le bouton de rétraction du module Conversations.
document.getElementById("bouton-retracter-conversations").onclick = () => basculerConversations();

document.getElementById("panneau-gauche").addEventListener("click", (e) => {
  // US-73 : les gestes renommer/supprimer sont des boutons — traités en
  // premier, ils ne doivent pas déclencher l'ouverture du chantier.
  const geste = e.target.closest ? e.target.closest("button[data-renommer-session], button[data-supprimer-session]") : null;
  if (geste) {
    if (geste.dataset.renommerSession) return renommerSession(geste.dataset.renommerSession);
    return supprimerSession(geste.dataset.supprimerSession);
  }
  // US-73 : tout le bloc-nom est cliquable (titre, date, zone à droite) —
  // le clic est transmis au bouton principal du chantier.
  const bloc = e.target.closest ? e.target.closest(".bloc-nom") : null;
  if (bloc) {
    const b = bloc.querySelector("button[data-chantier]");
    if (b) {
      if (b.dataset.ouvrirSession) { tiroirConversations(false); return choisirSession(b.dataset.ouvrirSession); }
      tiroirConversations(false); return ouvrirChantier(b.dataset.chantier);
    }
    return undefined;
  }
  // Le reste : les autres boutons du panneau (sessions sans chantier, etc.).
  const cible = e.target.closest ? e.target.closest("button") : null;
  if (!cible || !cible.dataset) return undefined;
  if (cible.dataset.ouvrirSession) { tiroirConversations(false); return choisirSession(cible.dataset.ouvrirSession); }
  if (cible.dataset.renommerSession) return renommerSession(cible.dataset.renommerSession);
  if (cible.dataset.supprimerSession) return supprimerSession(cible.dataset.supprimerSession);
  if (cible.dataset.chantier) { tiroirConversations(false); return ouvrirChantier(cible.dataset.chantier); }
  return undefined;
});

chargerChantiersGauche();

chargerSessions();
