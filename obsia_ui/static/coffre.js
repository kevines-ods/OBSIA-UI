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
//
// 2026-11-18 : ouvrir un chantier envoie aussi l'amorce — les chemins du
// carnet et du résumé du projet — comme « Lancer une discussion » depuis le
// carnet : l'agent sait sur quoi il travaille sans qu'on le lui réexplique.
// Un second clic pendant l'ouverture ne crée pas une seconde conversation
// (relecture #245) : la liste est un écouteur délégué, le verrou est ici.
let ouvertureEnCours = false;
function ouvrirChantier(carnet) {
  if (ouvertureEnCours) return undefined;
  ouvertureEnCours = true;
  return tenter(async () => {
    try {
      await ouvrirChantierSansVerrou(carnet);
    } finally {
      ouvertureEnCours = false;
    }
  });
}

// O1 (US-112) : un carnet dont l'agent n'est pas dans l'équipe du projet s'ouvre
// sur la version par défaut, et le fil le dit. Retenu par conversation, le temps
// de la page : c'est un avis à l'ouverture, pas un état de la conversation.
const originesDeVersion = new Map();
function retenirOrigine(session) {
  const o = session.origine_version;
  if (!o || o.source === "equipe") return;
  originesDeVersion.set(session.id, `${o.raison} ${o.version ? `Conversation ouverte sur sa version par défaut, « ${o.version} ».` : "Aucune version par défaut : conversation ouverte sur le modèle du serveur."}`);
}
function mentionDeVersion(etat) {
  const mention = etat && originesDeVersion.get(etat.id);
  return mention ? `<div class="rattachement origine-version" role="note">${echapper(mention)}</div>` : "";
}

async function ouvrirChantierSansVerrou(carnet) {
  const frais = await appel("GET", "/chantiers/carnet?carnet=" + encodeURIComponent(carnet));
  const session = await appel("POST", "/sessions", { chantier: carnet });
  retenirOrigine(session);
  document.getElementById("nouvelle-session").style.display = "none";
  document.getElementById("chantiers").style.display = "none";
  await chargerSessions();
  choisirSession(session.id);
  // M3 (US-104) : un carnet qui a déjà sa conversation y ramène — rien ne s'y
  // envoie, l'amorce n'est que le premier message d'une conversation neuve.
  if (!session.existante) await envoyerAmorce(session.id, frais.amorce);
}

// Le premier tour d'une conversation de chantier. S'il ne part pas, la
// conversation existe déjà : l'amorce reste dans la zone de saisie, prête à
// repartir par « Envoyer » — rouvrir créerait une seconde conversation vide
// (relecture PR #199).
async function envoyerAmorce(idSession, amorce) {
  try {
    await appel("POST", `/sessions/${idSession}/tours`, { instruction: amorce });
  } catch (erreur) {
    const champ = document.getElementById("instruction");
    if (champ) champ.value = amorce;
    throw erreur;
  }
}


// US-87 : le carnet affiché, relu du coffre à chaque ouverture (Q8) — par la
// même route qui servira l'injection (US-89), pour que l'écran et l'agent
// lisent la même étape.
let carnetAffiche = null;

function lireCarnet(carnet) {
  carnetAffiche = carnet;
  const module = moduleDe("carnet");
  tiroirConversations(false);
  // Le carnet prend la place de la liste des chantiers dans le tiroir : deux
  // listes de chantiers à l'écran, c'est une de trop. Placée dans une colonne,
  // elle reste où la disposition l'a mise.
  const liste = moduleDe("chantiers");
  if (liste && !estPlace(liste) && document.getElementById("chantiers").style.display === "block") rangerModule(liste);
  const projet = moduleDe("projet");
  if (!estPlace(projet) && document.getElementById(projet.element).style.display === "block") rangerModule(projet);
  return ouvrirModule(module);
}

function chargerCarnet() {
  const bloc = document.getElementById("carnet");
  if (!carnetAffiche) { bloc.innerHTML = ""; return undefined; }
  return tenter(async () => {
    const c = await appel("GET", "/chantiers/carnet?carnet=" + encodeURIComponent(carnetAffiche));
    const etape = c.source_etape === "absente"
      ? `<p class="etape-absente">Étape en cours absente du carnet.</p>`
      : `<div class="etape-en-cours"><div class="libelle">Étape en cours${c.source_etape === "etapes" ? " — dernière entrée des étapes" : ""}</div>${c.etape.split("\n\n").map((p) => `<p>${echapper(p)}</p>`).join("")}</div>`;
    bloc.innerHTML = `
      <div class="panel-head">${echapper(c.titre || c.carnet.split("/").pop())}</div>
      <div class="carnet-entete">
        <span>projet ${echapper(c.projet)}</span> · <span>agent ${echapper(c.agent)}</span> · <span>en cours</span>
      </div>
      ${etape}
      <pre class="carnet-corps" tabindex="0" aria-label="Carnet, en lecture seule">${echapper(c.corps)}</pre>
      <div class="carnet-pied">
        <label>avec <select id="agent-discussion-carnet" aria-label="Agent de la discussion">
          <option value="${attribut(c.agent)}">${echapper(c.agent)}</option></select></label>
        <button type="button" class="accent" id="lancer-discussion-carnet"
          title="Nouvelle conversation sur l'agent choisi, avec l'en-tête et l'étape en cours">Lancer une discussion</button>
      </div>`;
    document.getElementById("lancer-discussion-carnet").onclick = () =>
      lancerDepuisCarnet(c.carnet, document.getElementById("agent-discussion-carnet").value);
    // 2026-11-25 : l'agent du carnet est présélectionné, les autres se
    // choisissent — un chantier repris par un autre agent ne relance plus
    // celui qui l'avait ouvert.
    const { agents } = await appel("GET", "/agents");
    const choix = document.getElementById("agent-discussion-carnet");
    if (choix) {
      choix.innerHTML = agents.map((a) => `<option value="${attribut(a.nom)}"${a.nom === c.agent ? " selected" : ""}>${echapper(a.nom)}</option>`).join("")
        + (agents.some((a) => a.nom === c.agent) ? "" : `<option value="${attribut(c.agent)}" selected>${echapper(c.agent)}</option>`);
    }
  });
}

// US-88/89 : une nouvelle conversation sur l'agent du carnet, dont le premier
// message est l'amorce que le serveur compose. Le carnet est **relu au clic**
// (critère 19) : c'est l'état du coffre à cet instant qui part, pas celui
// qu'affichait l'écran à l'ouverture.
function lancerDepuisCarnet(carnet, agent) {
  return tenter(async () => {
    const bouton = document.getElementById("lancer-discussion-carnet");
    if (bouton) bouton.disabled = true;
    try {
      const frais = await appel("GET", "/chantiers/carnet?carnet=" + encodeURIComponent(carnet));
      const session = await appel("POST", "/sessions", agent ? { chantier: carnet, agent } : { chantier: carnet });
      retenirOrigine(session);
      rangerModule(moduleDe("carnet"));
      await chargerSessions();
      choisirSession(session.id);
      if (!session.existante) await envoyerAmorce(session.id, frais.amorce);
    } finally {
      if (bouton) bouton.disabled = false;
    }
  });
}
