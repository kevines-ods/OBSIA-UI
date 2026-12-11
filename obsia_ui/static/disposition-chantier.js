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
  // La garde de séquence : ce chargement-ci rend caduque toute réponse encore
  // en vol (le global du script, un changement de conversation pressé) — et
  // réciproquement, sa propre réponse se jette si un chargement plus récent
  // est parti avant qu'elle revienne.
  const seq = ++chargementSeq;
  try {
    const rep = await appel("GET", "/disposition?cible=" + encodeURIComponent(cible));
    if (seq !== chargementSeq) return;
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
      if (seq !== chargementSeq) return;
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
    if (seq !== chargementSeq) return;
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

// Le menu Apparence dans Configuration : le thème, les cinq dispositions, et
// pour chaque panneau « Où l'afficher » — Masqué ou une colonne nommée par sa
// place (2026-12-10). ↑ ↓ circulent, Échap ferme (relecture #84, M2 : avant,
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
  // Au téléphone, Apparence est un écran plein des Réglages (2026-12-10) :
  // comme les autres, il porte en tête ‹ (retour à la liste) et son nom.
  // Avant, il s'ouvrait en bas, par-dessus le fil, et l'onglet Fil s'allumait.
  const tete = document.createElement("div");
  tete.className = "tete-apparence";
  const retour = document.createElement("button");
  retour.type = "button";
  retour.id = "retour-apparence";
  retour.className = "poignee geste";
  retour.setAttribute("aria-label", "Retour aux réglages");
  retour.title = "Retour aux réglages";
  retour.textContent = "‹";
  const nom = document.createElement("p");
  nom.className = "titre-apparence";
  nom.textContent = "Apparence";
  tete.appendChild(retour);
  tete.appendChild(nom);
  menu.appendChild(tete);
  // Trois parties titrées, chacune avec sa phrase d'aide (2026-12-10) : un
  // utilisateur qui découvre l'interface lit ce que chaque partie règle.
  const partie = (id, titre, aide, classe) => {
    const bloc = document.createElement("div");
    bloc.id = id;
    bloc.className = "partie-apparence" + (classe ? " " + classe : "");
    bloc.setAttribute("role", "group");
    const t = document.createElement("p");
    t.className = "titre-partie";
    t.id = id + "-titre";
    t.textContent = titre;
    bloc.setAttribute("aria-labelledby", t.id);
    bloc.appendChild(t);
    if (aide) {
      const a = document.createElement("p");
      a.className = "aide-partie";
      a.id = id + "-aide";
      a.textContent = aide;
      bloc.setAttribute("aria-describedby", a.id);
      bloc.appendChild(a);
    }
    menu.appendChild(bloc);
    return bloc;
  };
  // Le thème (DESIGN §3, 2026-12-09) : Auto, Sombre, Clair, en tête du menu.
  const themes = partie("choix-theme", "Thème", "Auto suit le réglage clair ou sombre de l'appareil.", "choix-theme");
  const rangee = document.createElement("div");
  rangee.className = "rangee-theme";
  themes.appendChild(rangee);
  for (const [valeur, libelle] of [["auto", "Auto"], ["sombre", "Sombre"], ["clair", "Clair"]]) {
    const b = document.createElement("button");
    b.type = "button";
    b.dataset.theme = valeur;
    b.textContent = libelle;
    if (valeur === "auto") b.title = "Suit le réglage clair ou sombre de l'appareil";
    b.onclick = () => { appliquerTheme(valeur); rafraichirMenuApparence(); };
    rangee.appendChild(b);
  }
  // La couleur (2026-12-10) : la teinte, à côté du clair ou du sombre.
  const couleurs = partie("choix-couleur", "Couleur", "La teinte des boutons et des liens, en clair comme en sombre.", "choix-theme");
  const rangeeCouleur = document.createElement("div");
  rangeeCouleur.className = "rangee-theme";
  couleurs.appendChild(rangeeCouleur);
  for (const [valeur, libelle] of [["bleu", "Bleu"], ["obsia", "OBSIA"], ["violet", "Violet"], ["noir", "Noir"], ["orange", "Orange"], ["rouge", "Rouge"]]) {
    const b = document.createElement("button");
    b.type = "button";
    b.dataset.couleur = valeur;
    const pastille = document.createElement("span");
    pastille.className = "pastille-couleur";
    pastille.dataset.pastille = valeur;
    pastille.setAttribute("aria-hidden", "true");
    b.appendChild(pastille);
    const mot = document.createElement("span");
    mot.textContent = libelle;
    b.appendChild(mot);
    if (valeur === "obsia") b.title = "Le vert du logo d'OBSIA";
    if (valeur === "noir") b.title = "Un fond noir pur, qui économise la batterie d'un écran OLED";
    b.onclick = () => { appliquerCouleur(valeur); rafraichirMenuApparence(); };
    rangeeCouleur.appendChild(b);
  }
  // Au téléphone, l'écran s'organise en onglets : colonnes et panneaux ne s'y
  // appliquent pas (DESIGN §1 bis). La page le dit au lieu de les montrer.
  const telephone = document.createElement("p");
  telephone.id = "apparence-telephone";
  telephone.className = "aide-partie apparence-telephone";
  telephone.textContent = "Au téléphone, l'écran s'organise en onglets. Les colonnes et les panneaux se règlent depuis un ordinateur.";
  menu.appendChild(telephone);
  // La portée vaut pour les colonnes comme pour les panneaux : elle se lit
  // avant les deux, sans défiler (relecture 2026-12-10).
  const zonePortee = document.createElement("div");
  zonePortee.id = "zone-portee";
  zonePortee.className = "partie-apparence apparence-bureau";
  menu.appendChild(zonePortee);
  // La portée, écrite (2026-12-10) : ce que touche un changement ici — le
  // réglage par défaut, ou cette seule conversation (tranche D, US-53).
  const portee = document.createElement("p");
  portee.id = "portee-disposition";
  portee.className = "aide-partie";
  zonePortee.appendChild(portee);
  // « Revenir à la disposition par défaut » (tranche D, US-53) : efface la
  // copie propre de la conversation courante. Visible seulement quand une
  // copie propre existe — sans copie, il n'y a rien à effacer.
  const defaut = document.createElement("button");
  defaut.id = "bouton-defaut-disposition";
  defaut.type = "button";
  defaut.textContent = "Revenir à la disposition par défaut";
  defaut.onclick = () => { tenter(() => revenirAuDefaut()).then(rafraichirMenuApparence); };
  zonePortee.appendChild(defaut);
  // Les cinq dispositions, dans l'ordre, chacune avec un schéma de ses colonnes.
  const colonnesEcran = partie("choix-colonnes", "Colonnes de l'écran",
    "Comment l'écran de l'ordinateur se partage.", "apparence-bureau");
  for (const preset of Object.keys(DISPOSITIONS_TOUTES_FAITES)) {
    const b = document.createElement("button");
    b.type = "button";
    b.dataset.preset = preset;
    const schema = document.createElement("span");
    schema.className = "schema-colonnes";
    schema.setAttribute("aria-hidden", "true");
    // La largeur relative de chaque colonne se lit dans « minmax(0, Nfr) ».
    for (const largeur of DISPOSITIONS_TOUTES_FAITES[preset]) {
      const c = document.createElement("span");
      const m = /(\d+(?:\.\d+)?)fr/.exec(largeur);
      c.style.flexGrow = m ? m[1] : "1";
      schema.appendChild(c);
    }
    b.appendChild(schema);
    const nom = document.createElement("span");
    nom.textContent = TITRES_PRESETS[preset] || preset;
    b.appendChild(nom);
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
    colonnesEcran.appendChild(b);
  }
  // Chaque panneau et où il s'affiche (tranche 2).
  const panneaux = partie("choix-panneaux", "Panneaux affichés",
    "Où chaque panneau s'affiche. Masqué, il reste ouvrable depuis Configuration.",
    "apparence-bureau");
  const liste = document.createElement("div");
  liste.id = "liste-placement";
  liste.setAttribute("role", "group");
  liste.setAttribute("aria-label", "Où afficher chaque panneau");
  panneaux.appendChild(liste);
  // Un seul écouteur pour tous les choix « Où l'afficher » (tranche 2) : la
  // liste se reconstruit à chaque geste, l'écouteur reste.
  liste.addEventListener("change", (e) => {
    const choix = e.target;
    const id = choix && choix.dataset ? choix.dataset.placement : null;
    if (!id) return;
    const valeur = choix.value;
    tenter(() => valeur === "masque" ? retirerModule(id) : placerModule(id, Number(valeur)))
      .then(rafraichirMenuApparence);
  });

  const enTelephone = () => typeof window.matchMedia === "function" && window.matchMedia("(max-width: 899px)").matches;
  const fermer = (rendreFocus) => {
    menu.hidden = true;
    entree.setAttribute("aria-expanded", "false");
    // Au téléphone, l'entrée vit dans la liste des Réglages, refermée à
    // l'ouverture : on y revient avant de lui rendre le focus.
    if (rendreFocus && enTelephone()) {
      const menuConfig = document.getElementById("menu-configuration");
      if (menuConfig && menuConfig.hidden) {
        menuConfig.hidden = false;
        document.getElementById("bouton-configuration").setAttribute("aria-expanded", "true");
      }
    }
    if (rendreFocus) entree.focus();
  };
  retour.onclick = () => fermer(true);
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
    // Seuls les boutons rendus : au téléphone, les parties du bureau sont
    // cachées par leur conteneur, pas par le bouton lui-même.
    // Les choix « Où l'afficher » en font partie : sur l'un d'eux, les flèches
    // passent au suivant, Espace ou Entrée ouvre la liste (tranche 2).
    const listeBoutons = [...menu.querySelectorAll("button, select")].filter((b) => b.getClientRects().length > 0);
    const i = listeBoutons.indexOf(document.activeElement);
    if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); fermer(true); }
    // Alt+↓ ouvre une liste native : le menu ne le prend pas (relecture 2026-12-10).
    else if (e.altKey || e.metaKey) return;
    else if (!listeBoutons.length) return;
    else if (e.key === "ArrowDown") { e.preventDefault(); listeBoutons[(i + 1) % listeBoutons.length].focus(); }
    else if (e.key === "ArrowUp") { e.preventDefault(); listeBoutons[(i - 1 + listeBoutons.length) % listeBoutons.length].focus(); }
  });
  entree.addEventListener("keydown", (e) => { if (e.key === "Escape" && !menu.hidden) { e.stopPropagation(); fermer(true); } });
  document.addEventListener("click", (e) => { if (!menu.hidden && !e.target.closest("#menu-apparence") && !e.target.closest("#bouton-apparence")) fermer(false); });
  // Apparence se règle une fois : sous « Réglés une fois » (DESIGN §1 bis, étape 3).
  (document.getElementById("groupe-reglages") || document.getElementById("menu-configuration")).appendChild(entree);
  document.getElementById("zone-configuration").appendChild(menu);
}

// Rafraîchit l'état du menu Apparence : coche le thème et le preset courants,
// écrit la portée, et reconstruit la liste « Où l'afficher ». La liste est
// reconstruite à chaque geste : le focus est mémorisé avant (le panneau) et
// reposé après, pour
// que le clavier ne perde pas sa place (relecture #84, 2e passe, N1-bis :
// avant, chaque geste jetait le focus hors du panneau, et les flèches mouraient).
function rafraichirMenuApparence() {
  const menu = document.getElementById("menu-apparence");
  if (!menu) return;
  // Coche le thème choisi.
  for (const b of menu.querySelectorAll("[data-couleur]")) {
    b.setAttribute("aria-pressed", String(b.dataset.couleur === couleurChoisie()));
  }
  for (const b of menu.querySelectorAll("[data-theme]")) {
    b.setAttribute("aria-pressed", String(b.dataset.theme === themeChoisi()));
  }
  // Coche le preset courant.
  for (const b of menu.querySelectorAll("[data-preset]")) {
    b.setAttribute("aria-pressed", String(b.dataset.preset === dispositionCourante.preset));
  }
  // « Revenir au défaut » n'a de sens qu'avec une copie propre (tranche D).
  const defaut = document.getElementById("bouton-defaut-disposition");
  if (defaut) defaut.style.display = dispositionPropre ? "" : "none";
  const portee = document.getElementById("portee-disposition");
  if (portee) {
    const cible = cibleCourante();
    portee.textContent = !cible
      ? "Ces réglages valent par défaut, pour les conversations qui n'ont pas leur propre disposition."
      : dispositionPropre
        ? (cible.startsWith("chantier:") ? "Ce chantier a sa propre disposition." : "Cette conversation a sa propre disposition.")
        : (cible.startsWith("chantier:") ? "Un changement ici ne vaudra que pour ce chantier." : "Un changement ici ne vaudra que pour cette conversation.");
  }
  // Reconstruit la liste des modules placés, par colonne.
  const liste = document.getElementById("liste-placement");
  if (!liste) return;
  // Mémorise le focus : le choix du panneau actif, identifié par son module.
  const actif = document.activeElement;
  const focusAReposer = actif && actif.dataset && actif.dataset.placement && liste.contains(actif)
    ? actif.dataset.placement : null;
  liste.textContent = "";
  // Menu Apparence lisible, tranche 2 (2026-12-10) : une ligne par panneau,
  // son nom et « Où l'afficher » — Masqué, ou une colonne nommée par sa place
  // (À gauche, Au centre, À droite) plutôt que par un numéro. Remplace les
  // jetons « Colonne N », « → N », « ◀ ▶ ✕ » et « Au tiroir », qu'il fallait
  // décoder. Le fil et Conversations ne se masquent pas (US-70).
  const colonnes = dispositionCourante.colonnes || [];
  const noms = nomsDesColonnes(colonnes.length);
  const ou = (id) => colonnes.findIndex((c) => c.includes(id));
  // Les panneaux affichés d'abord, dans l'ordre de l'écran (colonne, puis
  // place dans la colonne) ; les masqués ensuite (relecture 2026-12-10).
  const rang = (id) => { const c = ou(id); return c < 0 ? 1e6 : c * 1000 + colonnes[c].indexOf(id); };
  const tries = [...MODULES].sort((x, y) => rang(x.id) - rang(y.id));
  for (const m of tries) {
    const ligne = document.createElement("div");
    ligne.className = "ligne-placement";
    ligne.dataset.module = m.id;
    const etiquette = document.createElement("label");
    etiquette.className = "nom-panneau";
    etiquette.textContent = m.titre;
    const choix = document.createElement("select");
    choix.id = "placement-" + m.id;
    choix.dataset.placement = m.id;
    etiquette.htmlFor = choix.id;
    choix.title = `Où afficher « ${m.titre} »`;
    const obligatoire = m.id === "fil" || m.id === "conversations";
    if (!obligatoire) {
      const masque = document.createElement("option");
      masque.value = "masque";
      masque.textContent = "Masqué";
      choix.appendChild(masque);
    }
    noms.forEach((nom, i) => {
      const o = document.createElement("option");
      o.value = String(i);
      o.textContent = nom;
      choix.appendChild(o);
    });
    const colonne = ou(m.id);
    if (colonne < 0 && obligatoire) {
      // Un panneau obligatoire hors de l'écran (copie abîmée) : la liste le
      // dit au lieu de rester vide (relecture 2026-12-10).
      const hors = document.createElement("option");
      hors.value = "";
      hors.textContent = "Hors de l'écran";
      hors.disabled = true;
      choix.insertBefore(hors, choix.firstChild);
      choix.value = "";
    } else {
      choix.value = colonne < 0 ? "masque" : String(colonne);
    }
    ligne.appendChild(etiquette);
    ligne.appendChild(choix);
    liste.appendChild(ligne);
  }
  // Repose le focus sur le choix du même panneau : la liste se reconstruit à
  // chaque geste, le clavier ne doit pas perdre sa place (relecture #84, N1-bis).
  if (focusAReposer) {
    const choix = document.getElementById("placement-" + focusAReposer);
    if (choix) choix.focus();
  }
}

// Le nom d'une colonne par sa place, pour une disposition de `n` colonnes.
function nomsDesColonnes(n) {
  if (n === 1) return ["À l'écran"];
  if (n === 2) return ["À gauche", "À droite"];
  if (n === 3) return ["À gauche", "Au centre", "À droite"];
  if (n === 4) return ["Tout à gauche", "Au centre, à gauche", "Au centre, à droite", "Tout à droite"];
  return Array.from({ length: n }, (_, i) => `Colonne ${i + 1}`);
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
// appliquerDisposition(DISPOSITION_PAR_DEFAUT) se fait dans coque.js, qui l'appelle une fois équipes.js chargé.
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
// 2026-11-19 (retour de Kev) : une page ouverte avant un déploiement garde son
// ancien code en mémoire, et rien ne le disait. Le serveur signe chaque
// réponse de la version qu'il sert ; la première reçue est celle de la page,
// et dès qu'une autre arrive, un bandeau propose de recharger.
let versionDeLaPage = null;
let bandeauVersionMontre = false;
function noterVersionServie(version) {
  if (!version) return;
  if (versionDeLaPage === null) { versionDeLaPage = version; return; }
  if (version === versionDeLaPage || bandeauVersionMontre) return;
  bandeauVersionMontre = true;
  const bandeau = document.createElement("div");
  bandeau.id = "bandeau-version";
  bandeau.setAttribute("role", "status");
  bandeau.textContent = "Une nouvelle version de l'interface est en service. ";
  const bouton = document.createElement("button");
  bouton.type = "button";
  bouton.className = "accent";
  bouton.id = "recharger-la-page";
  bouton.textContent = "Recharger la page";
  bouton.onclick = () => location.reload();
  bandeau.appendChild(bouton);
  document.body.appendChild(bandeau);
}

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
  noterVersionServie(rep.headers && rep.headers.get ? rep.headers.get("X-Obsia-Version") : null);
  const donnees = await rep.json().catch(() => null);
  if (!rep.ok) {
    throw new Refus(rep.status, donnees && donnees.erreur
      ? donnees.erreur
      : `Le serveur a refusé (${rep.status}) sans dire pourquoi.`, (donnees && donnees.code) || "");
  }
  return donnees;
}

