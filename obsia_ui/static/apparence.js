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
  // Le mot de l'utilisateur, plus « tiroir » (menu Apparence lisible,
  // 2026-12-10) : un panneau sorti de l'écran est « masqué ».
  const etre = auTiroir.length > 1 ? "sont masqués" : "est masqué";
  if (preset === "une-colonne-fil-seul") {
    annoncerRefus("La disposition « " + (TITRES_PRESETS[preset] || preset)
      + " » ne garde que le fil et les conversations : " + titres + " " + etre
      + (auTiroir.length > 1 ? " (ouvrables" : " (ouvrable") + " depuis Configuration).");
  } else {
    annoncerRefus("La disposition « " + (TITRES_PRESETS[preset] || preset)
      + " » n'a pas assez de colonnes : " + titres + " " + etre + "."
      + (auTiroir.length > 1 ? " Réaffichez-les" : " Réaffichez-le") + " depuis Apparence, « Panneaux affichés ».");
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
    const rep = await appel("POST", "/disposition", corps);
    // Enregistrée pour une conversation, la disposition en est désormais la
    // copie propre : le menu le dit, et propose d'y renoncer (2026-12-10).
    // Seulement si la conversation n'a pas changé pendant l'envoi (relecture
    // 2026-12-10) : sinon on marquerait celle qu'on vient d'ouvrir.
    if (cible && cible === cibleCourante()) dispositionPropre = true;
    return rep;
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
// La garde de séquence des chargements de disposition (tranche 1bis du
// 2026-11-12) : au rechargement, le chargement du défaut global (celui du
// script) et celui de la conversation ouverte peuvent se croiser, et le
// marquage du menu suit `dispositionCourante` — le dernier revenu gagnait,
// même périmé. Un chargement plus récent rend donc caduque toute réponse
// encore en vol : la sienne porte un état plus ancien que celui déjà affiché,
// elle ne s'applique ni ne marque. Même garde que `rafraichirSeq` (PR #128) :
// le dernier parti gagne, le revenu en retard se tait.
let chargementSeq = 0;

async function chargerDisposition() {
  const seq = ++chargementSeq;
  try {
    const rep = await appel("GET", "/disposition");
    // Une réponse périmée ne s'applique ni ne se marque (et son refus non
    // plus) : un chargement plus récent a parlé depuis.
    if (seq !== chargementSeq) return;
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
    if (seq !== chargementSeq) return;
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

