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
  demandeDeFluxTerminal += 1;  // un flux qui attendait son cookie ne s'ouvrira pas
  if (sourceTerminal) {
    sourceTerminal.close();
    sourceTerminal = null;
  }
}

// 2026-11-19 : le flux du terminal a le même angle mort que celui du fil — mort
// sans se fermer, il laissait l'écran figé. Même remède : le serveur pousse un
// battement nommé `ping`, et la veille rouvre le flux au troisième passage de
// 20 s sans nouvelle. On rouvre depuis le début du tampon, écran vidé — comme
// à l'ouverture : aucune ligne ne s'affiche deux fois.
const VEILLE_TERMINAL_MS = 20000;
let passagesMuetsTerminal = 0;
let veilleTerminal = null;
function nouvelleDuTerminal() { passagesMuetsTerminal = 0; }
// 2026-12-16 : `EventSource` ne sait pas envoyer d'en-tête, et le jeton passait
// dans l'URL des flux, que le proxy recopie dans son journal à chaque flux
// coupé. La page demande d'abord, jeton en en-tête, un cookie qui n'ouvre que
// les flux ; le serveur refuse désormais le jeton dans leur URL. Un échec
// laisse le flux s'ouvrir quand même : refusé, la veille le rouvrira, et la
// demande du cookie avec lui.
let cookieDeFluxObtenu = false;
let cookieDeFluxEnCours = null;
function demanderCookieDeFlux() {
  if (!cookieDeFluxEnCours) {
    cookieDeFluxEnCours = fetch("/flux/cookie", {
      method: "POST",
      headers: { "Authorization": "Bearer " + jeton, "Content-Type": "application/json" },
      body: "{}",
    })
      .then((rep) => { cookieDeFluxObtenu = rep.ok; })
      .catch(() => {})
      .finally(() => { cookieDeFluxEnCours = null; });
  }
  return cookieDeFluxEnCours;
}

let demandeDeFluxTerminal = 0;
function ouvrirFluxTerminal() {
  const n = ++demandeDeFluxTerminal;
  if (cookieDeFluxObtenu) { ouvrirFluxTerminalMaintenant(); return; }
  demanderCookieDeFlux().then(() => { if (n === demandeDeFluxTerminal) ouvrirFluxTerminalMaintenant(); });
}

function ouvrirFluxTerminalMaintenant() {
  terminalRaz();
  terminalRedessiner();
  sourceTerminal = new EventSource("/terminal/sortie?depuis=0");
  sourceTerminal.onmessage = (e) => { nouvelleDuTerminal(); return terminalRecevoir(e); };
  sourceTerminal.addEventListener("ping", nouvelleDuTerminal);
  passagesMuetsTerminal = 0;
  if (veilleTerminal !== null) clearInterval(veilleTerminal);
  veilleTerminal = setInterval(() => {
    // Terminal fermé ou rangé : la veille s'arrête avec lui.
    if (!sourceTerminal) { clearInterval(veilleTerminal); veilleTerminal = null; return; }
    if (document.hidden) return;
    passagesMuetsTerminal += 1;
    if (passagesMuetsTerminal < 3) return;
    sourceTerminal.close();
    ouvrirFluxTerminal();
  }, VEILLE_TERMINAL_MS);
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
    ouvrirFluxTerminal();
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
    demandeDeFluxTerminal += 1;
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
  if (versionDemandee || modeleDemande) fermerReprise(false);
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
  rendreConversationsCloses();
  // Le fil qu'on ouvre est celui qu'on rouvrira (US-36). On le range ici, au seul
  // endroit où une session devient la session courante.
  memoriserSession(id);
  // Défini par terminal-voix.js, chargé après ce fichier : au démarrage, le
  // fil est de toute façon collé en bas.
  if (typeof recollerLeFil === "function") recollerLeFil();
  document.getElementById("chantiers").style.display = "none";
  document.getElementById("equipes").style.display = "none";
  document.getElementById("instruction").disabled = false;
  document.getElementById("bouton-lancer").disabled = false;
  document.getElementById("choix-niveau").disabled = false;
  majLigneNiveau();
  if (source) source.close();
  rangerLeFilet();
  ouvrirFlux(id);
  rafraichir();
}

// 2026-11-18 (retour de Kev) : un flux peut mourir sans se fermer — veille du
// téléphone, réseau qui change, connexion acceptée qui ne rend plus rien. Le
// serveur pousse un battement nommé `ping` toutes les 15 s ; la veille compte
// ses passages sans nouvelle, et au troisième (≥ 60 s de silence) rouvre le
// flux et relit la conversation. Des passages comptés plutôt qu'une horloge :
// la veille suit les minuteurs de la page, rien d'autre.
const VEILLE_FLUX_MS = 20000;
const PASSAGES_MUETS_MAX = 3;
let passagesMuets = 0;
let veilleFlux = null;
function nouvelleDuFlux() { passagesMuets = 0; }
function veillerLeFlux(id) {
  if (veilleFlux !== null) clearInterval(veilleFlux);
  passagesMuets = 0;
  veilleFlux = setInterval(() => {
    if (id !== idSessionCourante || document.hidden) return;
    passagesMuets += 1;
    if (passagesMuets < PASSAGES_MUETS_MAX) return;
    if (source) source.close();
    ouvrirFlux(id);
    rafraichir();
  }, VEILLE_FLUX_MS);
}

let demandeDeFlux = 0;
function ouvrirFlux(id) {
  const n = ++demandeDeFlux;
  if (cookieDeFluxObtenu) { ouvrirFluxMaintenant(id); return; }
  // Seule la dernière demande ouvre : une conversation quittée pendant
  // l'attente du cookie n'ouvre pas son flux après coup.
  demanderCookieDeFlux().then(() => { if (n === demandeDeFlux) ouvrirFluxMaintenant(id); });
}

function ouvrirFluxMaintenant(id) {
  source = new EventSource(`/sessions/${id}/events`);
  veillerLeFlux(id);
  source.addEventListener("ping", nouvelleDuFlux);
  source.onmessage = (e) => {
    nouvelleDuFlux();
    let type = "";
    let evenement = null;
    try { evenement = JSON.parse(e.data); type = evenement.type || ""; } catch { /* événement sans corps */ }
    // Le direct : un morceau de réponse ou de raisonnement s'ajoute au tour en
    // cours sans relire — c'est le fragment que le serveur vient de pousser.
    // Tout le reste relit : la fin d'un tour a pu écrire dans le coffre, et
    // `niveau_regle` (un autre appareil a changé le niveau) passe, comme tout
    // événement sans type reconnu, par `rafraichir()`.
    const mordu = (type === "reponse" || type === "raisonnement")
      && appliquerMorceau(type, evenement && evenement.morceau);
    if (!mordu) rafraichir();
    // Fin d'un tour : un agent a pu ouvrir, clore ou toucher un carnet — et un
    // sous-agent vient de passer par le relais : le relevé se relit de lui-même
    // (S5), sans que la page se recharge à la main.
    if (type === "tour_termine") { relireListesEnFond(); rechargerReleveRelais(); }
    // M4 : la conversation vient d'être rattachée à un carnet — elle passe sous
    // son chantier dans le menu sans attendre la relecture de fond.
    if (type === "rattachement") relireListesEnFond();
  };
  // Le flux s'est coupé : le navigateur rouvre seul et rejoue `open`, sans rejouer
  // les événements manqués. C'est donc ici qu'on relit l'état complet — la première
  // ouverture, elle, est déjà suivie du `rafraichir()` de la fin de fonction.
  let ouverteUneFois = false;
  source.onopen = () => {
    nouvelleDuFlux();
    if (ouverteUneFois) rafraichir();
    ouverteUneFois = true;
  };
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
  const [{ sessions }, { chantiers, projets_en_attente: enAttente }] = await Promise.all([
    appel("GET", "/sessions"),
    appel("GET", "/chantiers"),
  ]);
  if (seq !== relireSeq) return sessions;  // une relecture plus récente est partie
  const signature = JSON.stringify([sessions, chantiers || [], enAttente || []]);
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
  // US-106 (M5) : « Projets en attente » vient de la même lecture.
  derniersProjetsEnAttente = Array.isArray(enAttente) ? enAttente : [];
  rendreProjetsEnAttente();
  // US-107 (M6) : « Conversations closes » aussi.
  rendreConversationsCloses();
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
  rechargerReleveRelais();
  // La conversation ouverte se relit aussi : l'onglet a pu rester caché pendant une
  // coupure du flux, et rater du même coup sa réouverture — les listes seules ne
  // ramèneraient jamais le tour terminé pendant ce temps.
  if (idSessionCourante) rafraichir();
});
setInterval(relireListesEnFond, INTERVALLE_LISTES_MS);

// M2 (US-101) : l'état des autres conversations change sans qu'aucun flux de
// cette page ne le dise — une attente posée ailleurs doit se voir vite. Les
// seules conversations sont relues, plus souvent que les chantiers, qui lisent
// le coffre. Une relecture complète partie entre-temps l'emporte. 12 s, pas
// 15 : « en 15 s au plus » (US-101), et une période distincte du filet de 15 s
// d'un tour en cours, que le harnais de page reconnaît à sa période.
const INTERVALLE_ETATS_MS = 12000;
async function relireEtatsEnFond() {
  if (document.hidden || relectureEnCours) return;
  const depart = relireSeq;
  let sessions;
  try { ({ sessions } = await appel("GET", "/sessions")); } catch { return; }
  if (depart !== relireSeq || !Array.isArray(sessions)) return;
  const signature = JSON.stringify([sessions, derniereListeChantiers]);
  if (signature === derniereSignatureListes) return;
  derniereSignatureListes = signature;
  derniereListeSessions = sessions;
  rendreConversations();
  rendreChantiersEnCours();
  rendreConversationsCloses();
}
setInterval(relireEtatsEnFond, INTERVALLE_ETATS_MS);

// M2 (US-102) : la conversation montrée à l'écran est lue — sur tous les
// appareils, puisque le « lu » vit au serveur. Seul compte le dernier tour
// fini, et seulement quand la page est visible : un téléphone en veille ne lit
// rien. Le même tour ne s'envoie qu'une fois.
const derniersLusEnvoyes = new Map();
function marquerLu(etat) {
  const tours = (etat && etat.tours) || [];
  const dernier = tours[tours.length - 1];
  if (document.hidden || !dernier || !dernier.termine || dernier.statut === "en_cours") return;
  if (derniersLusEnvoyes.get(etat.id) === dernier.id) return;
  derniersLusEnvoyes.set(etat.id, dernier.id);
  appel("POST", `/sessions/${etat.id}/lu`, { tour: dernier.id })
    .then(() => {
      const s = derniereListeSessions.find((x) => x.id === etat.id);
      if (s && (s.etat === "nouvelle" || s.etat === "echec")) relireEtatsEnFond();
    })
    .catch(() => derniersLusEnvoyes.delete(etat.id));
}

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
// Le niveau, ligne du « + » (2026-12-13) : la liste native reste la source
// (cachée) ; la ligne dit sa valeur, ses cinq choix la règlent.
function majLigneNiveau() {
  const choix = document.getElementById("choix-niveau");
  const titre = document.getElementById("titre-niveau");
  if (!choix || !titre) return;
  // Une table plutôt que `choix.options` : le DOM simulé des tests ne les parcourt pas.
  const libelles = { prudent: "Prudent", confiance: "Confiance", autonome: "Autonome",
                     "sorties assumées": "Sorties assumées", dangereux: "Dangereux" };
  document.getElementById("valeur-niveau").textContent = libelles[choix.value] || "";
  titre.disabled = choix.disabled;
  const liste = document.getElementById("liste-niveau");
  for (const b of (liste && liste.querySelectorAll ? liste.querySelectorAll("[data-niveau]") : [])) {
    b.setAttribute("aria-pressed", String(b.dataset.niveau === choix.value));
  }
}
document.getElementById("titre-niveau").onclick = () => {
  const liste = document.getElementById("liste-niveau");
  liste.hidden = !liste.hidden;
  document.getElementById("titre-niveau").setAttribute("aria-expanded", liste.hidden ? "false" : "true");
};
document.getElementById("liste-niveau").addEventListener("click", (e) => {
  const b = e.target.closest ? e.target.closest("[data-niveau]") : null;
  if (!b) return;
  const choix = document.getElementById("choix-niveau");
  choix.value = b.dataset.niveau;
  document.getElementById("liste-niveau").hidden = true;
  document.getElementById("titre-niveau").setAttribute("aria-expanded", "false");
  majLigneNiveau();
  choix.dispatchEvent(new Event("change"));
});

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
      if (e.target.value === "sorties assumées") {
        // Même geste écrit que Dangereux : le cran enlève toute carte pendant
        // deux heures, l'utilisateur assumant que les sorties partent chez le
        // fournisseur du modèle. Seuls les secrets restent refusés ou masqués.
        const mot = prompt("Le cran « sorties assumées » enlève toute demande de validation pendant deux heures — écritures, commandes et accès à une autre machine compris — et les sorties partiront chez le fournisseur du modèle. Seuls les secrets restent refusés ou masqués, et l'agent en lecture seule n'écrit pas pour autant.\n\nÉcrivez « sorties assumées » pour confirmer :");
        if (mot === null) return;
        // Comme le serveur le juge : insensible à la casse et aux espaces.
        corps.confirmation = mot.trim().toLowerCase().replace(/\s+/g, " ");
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
      demandeDeFlux += 1;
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

// Le sous-menu « agent ▾ → ses versions » (cadrage 2026-11-06), partagé par le
// panneau Agents, les sous-agents et le « + » d'Envoyer (2026-12-06).
// `agents` (facultatif) ajoute les agents sans version, qui le disent ;
// `rendreVersion` rend le bouton d'une version.
function groupesParAgent(versions, agents) {
  const groupes = [];
  for (const nom of agents || []) groupes.push({ agent: nom, versions: [] });
  for (const v of versions) {
    let g = groupes.find((x) => x.agent === v.agent);
    if (!g) { g = { agent: v.agent, versions: [] }; groupes.push(g); }
    g.versions.push(v);
  }
  return groupes;
}

function menuAgentsVersions(groupes, rendreVersion) {
  return groupes.map((g) => `
        <li>
          <button type="button" class="nom-version" data-groupe-agent="${attribut(g.agent)}" aria-expanded="false">${echapper(g.agent)} ▾</button>
          <ul class="sous-menu-agent" hidden>
            ${g.versions.length ? g.versions.map((v) => `
        <li>
          ${rendreVersion(v)}
        </li>`).join("") : `<li><div class="ou">aucune version</div></li>`}
          </ul>
        </li>`).join("");
}

// Déplier un agent : même geste partout où le sous-menu est rendu.
function deplierGroupeAgent(groupe) {
  const sous = groupe.parentElement.querySelector(".sous-menu-agent");
  if (!sous) return;
  sous.hidden = !sous.hidden;
  groupe.setAttribute("aria-expanded", sous.hidden ? "false" : "true");
}

// 2026-12-06 : « Nouvelle session » allégé — la liste #nouveau-version, visible,
// liste les versions de l'agent choisi, « sans version » en premier ; elle se
// recharge quand on change d'agent.
// Cadrage des versions d'agent, M3 (2026-12-10) : le modèle par défaut est fixé
// par agent — celui de sa version de départ, choisie comme le serveur la choisit
// pour une conversation de chantier (`_version_pour_agent`) : sa version de
// départ propre (étoile du panneau Agents), sinon la version par défaut si elle
// est de cet agent, sinon sa première utilisable. « Sans
// version » ne reste présélectionné que pour un agent qui n'en a aucune.
let versionsNouvelleSession = [];
let versionDefautNouvelleSession = "";
// Défaut par agent (2026-12-10) : il passe devant la version par défaut commune.
let defautsAgentsNouvelleSession = {};
function remplirVersionsNouvelleSession() {
  const agent = document.getElementById("nouveau-agent").value;
  const liste = document.getElementById("nouveau-version");
  const siennes = versionsNouvelleSession.filter((v) => v.agent === agent);
  liste.innerHTML = `<option value="">— sans version —</option>`
    + siennes.map((v) => `<option value="${attribut(v.id)}"${v.orpheline ? " disabled" : ""}>${echapper(v.nom)}${v.orpheline ? " (orpheline)" : ""}</option>`).join("");
  const utilisables = siennes.filter((v) => !v.orpheline && !v.outil_disparu);
  const depart = utilisables.find((v) => v.id === defautsAgentsNouvelleSession[agent])
    || utilisables.find((v) => v.id === versionDefautNouvelleSession) || utilisables[0];
  liste.value = depart ? depart.id : "";
  liste.dispatchEvent(new Event("change"));
}
document.getElementById("nouveau-agent").addEventListener("change", remplirVersionsNouvelleSession);

document.getElementById("bouton-nouvelle").onclick = () => {
  const bloc = document.getElementById("nouvelle-session");
  bloc.style.display = bloc.style.display === "none" ? "block" : "none";
  if (bloc.style.display !== "block") return;
  return tenter(async () => {
    try {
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
      // se choisit pas : son agent a quitté le coffre. Les versions du catalogue
      // « sous-agent » n'ont rien à faire ici (cadrage 2026-11-06) : elles
      // n'ouvrent pas de conversation, le serveur les refuserait — la même règle
      // que `coque.js` pour le choix de version d'une conversation ouverte.
      const { versions, defaut, defauts_agents } = await appel("GET", "/versions");
      defautsAgentsNouvelleSession = defauts_agents && typeof defauts_agents === "object" ? defauts_agents : {};
      versionsNouvelleSession = versions.filter((v) => (v.catalogue || "agent") !== "sous-agent");
      versionDefautNouvelleSession = defaut || "";
      remplirVersionsNouvelleSession();
    } finally {
      // Même si une lecture échoue en route, la ligne dit ce qui est choisi.
      resumerOptionsDeSession();
    }
  });
};

// Une version choisie fait foi : elle porte son agent, son outil et son modèle
// — fournisseur et modèle ne servent qu'à ouvrir une discussion sans version.
// L'agent, lui, reste : c'est lui qui pilote la liste des versions.
function alignerChampsDeSession() {
  const sans = !document.getElementById("nouveau-version").value;
  for (const id of ["nouveau-fournisseur", "nouveau-modele"]) {
    document.getElementById(id).hidden = !sans;
  }
}

document.getElementById("nouveau-version").addEventListener("change", alignerChampsDeSession);

// La ligne « Options » dit le choix en cours sans qu'on ait à l'ouvrir
// (DESIGN §1 bis, étape 3) : la version, sinon le fournisseur et le modèle.
function resumerOptionsDeSession() {
  const resume = document.getElementById("resume-options");
  if (!resume) return;
  const texteChoisi = (id) => {
    const champ = document.getElementById(id);
    const option = champ && champ.options ? champ.options[champ.selectedIndex] : null;
    return option ? option.textContent.trim() : "";
  };
  const version = document.getElementById("nouveau-version").value;
  const modele = document.getElementById("nouveau-modele").value.trim();
  // M3 : une version choisie dit aussi son modèle — le modèle de départ de la
  // conversation, qu'on change ensuite dans le « + ».
  const v = versionsNouvelleSession.find((x) => x.id === version);
  resume.textContent = version
    ? `· ${texteChoisi("nouveau-version")} · ${(v && v.modele) || "défaut de l'outil"}`
    : `· sans version · ${texteChoisi("nouveau-fournisseur")} · ${modele || "premier modèle"}`;
}
for (const id of ["nouveau-agent", "nouveau-version", "nouveau-fournisseur"]) {
  document.getElementById(id).addEventListener("change", resumerOptionsDeSession);
}
document.getElementById("nouveau-modele").addEventListener("input", resumerOptionsDeSession);
// Ouvrir le volet relit le choix : une valeur posée sans événement s'y voit aussi.
document.getElementById("nouvelle-options").addEventListener("toggle", resumerOptionsDeSession);

// Créer une session en désignant l'agent : le panneau ne se ferme qu'une fois la
// session réellement ouverte. Un agent refusé (inconnu du coffre, hors de la zone
// permise) laisse le panneau ouvert, avec la raison — on corrige et on réessaie.
document.getElementById("bouton-creer").onclick = () => {
  return tenter(async () => {
    const version = document.getElementById("nouveau-version").value;
    const agent = document.getElementById("nouveau-agent").value;
    const fournisseur = document.getElementById("nouveau-fournisseur").value;
    const modele = document.getElementById("nouveau-modele").value || "";
    // 2026-12-06 : une session créée depuis ce formulaire est simple et vierge :
    // elle n'envoie **jamais** de chantier, même quand un chantier est ouvert
    // (seul le « + » d'Envoyer reprend le chantier de la session ouverte).
    const session = await appel("POST", "/sessions", version
      ? { version }
      : { agent, fournisseur, modele });
    document.getElementById("nouvelle-session").style.display = "none";
    await chargerSessions();
    await choisirSession(session.id);
    // La session ouverte, on écrit : le focus va à la saisie — au bureau
    // seulement. Au téléphone, un focus donné après le réseau n'ouvre pas
    // toujours le clavier (iOS) mais cache la barre d'onglets (relecture
    // 2026-12-09) : on laisse le doigt toucher le champ.
    const saisie = document.getElementById("instruction");
    const telephone = typeof matchMedia === "function" && matchMedia("(max-width: 899px)").matches;
    if (!telephone && saisie && !saisie.disabled && typeof saisie.focus === "function") saisie.focus();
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
    if (typeof Event === "function") saisie.dispatchEvent(new Event("input"));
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

// Les pièces jointes (2026-12-13) : un fichier à la fois, gardé ici jusqu'à
// l'envoi. La liste fermée et la taille se vérifient tout de suite (le refus
// se dit sans rien envoyer) ; le serveur revérifie, contenu compris.
const PIECES_ACCEPTEES = [".png", ".jpg", ".jpeg", ".webp", ".heic", ".pdf", ".txt", ".md", ".csv", ".docx", ".xlsx"];
const PIECE_TAILLE_MAX = 20 * 1024 * 1024;
let pieceJointe = null;
function tailleLisible(o) {
  return o < 1024 ? `${o} o` : o < 1024 * 1024 ? `${Math.round(o / 1024)} Ko` : `${(o / 1024 / 1024).toFixed(1)} Mo`;
}
function afficherPieceJointe() {
  const bloc = document.getElementById("piece-jointe");
  if (!bloc) return;
  bloc.hidden = !pieceJointe;
  document.getElementById("piece-jointe-nom").textContent = pieceJointe
    ? `📎 ${pieceJointe.name} · ${tailleLisible(pieceJointe.size)}` : "";
}
document.getElementById("titre-joindre").onclick = () => {
  const liste = document.getElementById("liste-joindre");
  liste.hidden = !liste.hidden;
  document.getElementById("titre-joindre").setAttribute("aria-expanded", liste.hidden ? "false" : "true");
};
function choisirPieceJointe(e) {
  return tenter(async () => {
  const f = e.target.files && e.target.files[0];
  e.target.value = "";
  if (!f) return;
  const extension = (f.name.match(/\.[^.]+$/) || [""])[0].toLowerCase();
  if (!PIECES_ACCEPTEES.includes(extension)) {
    throw new Refus(0, `Type de fichier non accepté : « ${f.name} ». Acceptés : images (PNG, JPEG, WebP, HEIC), PDF, texte, Markdown, CSV, Word, Excel.`);
  }
  if (f.size > PIECE_TAILLE_MAX) throw new Refus(0, `« ${f.name} » dépasse 20 Mo.`);
  pieceJointe = f;
  afficherPieceJointe();
  });
}
{
  const champ = document.getElementById("champ-piece-jointe");
  champ.onchange = choisirPieceJointe;
  // Vidé à chaque ouverture : après une annulation, ou pour reprendre le même
  // fichier, le choix suivant déclenche bien `change`.
  champ.onclick = () => { champ.value = ""; };
}
document.getElementById("piece-jointe-oter").onclick = () => { pieceJointe = null; afficherPieceJointe(); };

document.getElementById("bouton-lancer").onclick = () => {
  return tenter(async () => {
    const champ = document.getElementById("instruction");
    if (!champ.value.trim() && !pieceJointe) return;
    let instruction = champ.value;
    if (pieceJointe) {
      // Le fichier part d'abord : un refus du serveur arrête l'envoi, et le
      // message comme la pièce restent là pour corriger.
      const rep = await appelAudio(`/sessions/${idSessionCourante}/pieces-jointes`, pieceJointe, {
        "X-Nom-Fichier": encodeURIComponent(pieceJointe.name), "Content-Type": "application/octet-stream" });
      const { chemin } = await rep.json();
      instruction = `${instruction.trim()}${instruction.trim() ? "\n\n" : ""}Pièce jointe : \`${chemin}\``;
    }
    await appel("POST", `/sessions/${idSessionCourante}/tours`, { instruction });
    pieceJointe = null;
    afficherPieceJointe();
    champ.value = "";
    if (typeof Event === "function") champ.dispatchEvent(new Event("input"));  // la saisie reprend sa hauteur
    // 2026-11-18 (retour de Kev) : le message n'apparaissait qu'au retour dans
    // la conversation quand le flux était muet. On relit tout de suite : le
    // message s'affiche, et le tour en cours arme le filet de 15 s.
    await rafraichir();
  });
};

