// US-125 (M7) : la page d'un projet en attente — l'agent d'abord, puis sa
// version, et la conversation naît sur ce projet, rattachée ensuite au carnet
// qu'elle créera (M4). La même page au téléphone (écran plein) et au bureau (le
// tiroir). O1 (US-111, US-112) : les réglages du projet s'y posent, dessous —
// l'équipe, la version sur laquelle s'ouvre chaque agent. Un projet ouvert y
// vient par sa ligne du menu ou par son nom en haut de la conversation : la page
// s'ouvre alors sur l'équipe.
let projetAffiche = "";
let agentDuProjet = "";
let erreurDuProjet = "";
let creationSurProjet = false;
// O1 : l'équipe, telle que `GET /projets/configuration` la rend ; `null` tant
// que la page montre le choix de l'agent.
let equipeAffichee = null;
let membreRegle = "";
let reglageEnCours = false;
let pageProjetSurEquipe = false;
// D'où l'on vient : ‹ y ramène, au téléphone (`fermer-tiroir`).
let pageProjetDepuisLeFil = false;

function ouvrirPageProjet(nom, { equipe = false, depuisLeFil = false } = {}) {
  projetAffiche = nom;
  pageProjetSurEquipe = equipe;
  pageProjetDepuisLeFil = depuisLeFil;
  equipeAffichee = null;
  membreRegle = "";
  agentDuProjet = "";
  erreurDuProjet = "";
  // Un seul écran plein au téléphone ; au bureau, la page prend la place des
  // chantiers et du carnet lu, et laisse les autres modules ouverts.
  if (matchMedia("(max-width: 899px)").matches) fermerTiroir();
  for (const id of ["chantiers", "carnet"]) {
    const m = moduleDe(id);
    if (!estPlace(m) && document.getElementById(m.element).style.display === "block") rangerModule(m);
  }
  tiroirConversations(false);
  return ouvrirModule(moduleDe("projet"));
}

function chargerPageProjet() {
  const bloc = document.getElementById("page-projet");
  if (!projetAffiche) { bloc.innerHTML = ""; return undefined; }
  bloc.innerHTML = `<h2>${echapper(projetAffiche)}</h2><p class="aide">Lecture des agents…</p>`;
  if (pageProjetSurEquipe) return ouvrirEquipe();
  return tenter(async () => {
    // Relus à chaque ouverture : une version a pu naître entre-temps.
    versionsConnues = null;
    agentsConnus = null;
    await chargerVersionsEtAgents();
    rendrePageProjet();
  });
}

// Une ligne de la page : un bouton sur toute la largeur.
function lignePage(attributs, nom, droite, detail = "") {
  return `<li><button type="button" class="ligne-page" ${attributs}><span class="nom">${echapper(nom)}${detail ? `<span class="detail">${echapper(detail)}</span>` : ""}</span><span class="droite">${droite}</span></button></li>`;
}

const versionsUtilisables = () => (versionsConnues || []).filter((v) => !v.outil_disparu && !v.orpheline);
const outilEtModele = (v) => [String(v.outil || "").replace(/^acp:/, ""), v.modele].filter(Boolean).join(" · ");

function rendrePageProjet() {
  if (equipeAffichee) return rendreEquipe();
  const bloc = document.getElementById("page-projet");
  const utilisables = versionsUtilisables();
  const groupes = groupesParAgent(utilisables, agentsConnus);
  const choisi = groupes.find((g) => g.agent === agentDuProjet && g.versions.length);
  const erreur = erreurDuProjet || (utilisables.length ? "" : "Aucune version d'agent utilisable. Crée-en une dans Agents.");
  let corps = "";
  if (choisi) {
    corps = `
      <h3>Agent</h3>
      <ul class="liste-page">${lignePage("data-changer-agent", choisi.agent, `<span class="changer">Changer</span>`)}</ul>
      <h3>Avec quelle version ?</h3>
      <ul class="liste-page">${choisi.versions.map((v) =>
        lignePage(`data-version-du-projet="${attribut(v.id)}"`, v.nom, "Ouvrir ›", outilEtModele(v))).join("")}</ul>`;
  } else if (utilisables.length) {
    const avec = groupes.filter((g) => g.versions.length);
    const sans = groupes.filter((g) => !g.versions.length);
    corps = `
      <h3>Avec quel agent ?</h3>
      <ul class="liste-page">${avec.map((g) =>
        lignePage(`data-agent-du-projet="${attribut(g.agent)}"`, g.agent, `${g.versions.length} version${g.versions.length > 1 ? "s" : ""} ›`)).join("")}${sans.map((g) =>
        `<li class="ligne-page sans-version"><span class="nom">${echapper(g.agent)}</span><span class="droite">aucune version</span></li>`).join("")}</ul>`;
  }
  bloc.innerHTML = `<h2>${echapper(projetAffiche)}</h2>${erreur ? `<p class="erreur-page" role="alert">${echapper(erreur)}</p>` : ""}${corps}
      <h3>Réglages du projet</h3>
      <ul class="liste-page">${lignePage("data-equipe-du-projet", "Équipe", "›", "la version de chaque agent")}</ul>`;
  return undefined;
}

// --- O1 : l'équipe du projet ----------------------------------------------

function ouvrirEquipe() {
  const projet = projetAffiche;
  return tenter(async () => {
    try {
      // Relue à chaque ouverture : un autre appareil a pu la régler.
      versionsConnues = null;
      agentsConnus = null;
      const [configuration] = await Promise.all([
        appel("GET", "/projets/configuration?projet=" + encodeURIComponent(projet)), chargerVersionsEtAgents()]);
      if (projet !== projetAffiche) return;
      equipeAffichee = configuration.equipe;
      membreRegle = "";
      erreurDuProjet = "";
      rendreEquipe();
      document.querySelector("#page-projet button[data-membre]")?.focus();
    } catch (e) {
      if (e instanceof Refus && projet === projetAffiche) {
        // Rien à régler sans configuration lisible : la raison, et rien d'autre.
        document.getElementById("page-projet").innerHTML =
          `<h2>${echapper(projet)}</h2><p class="erreur-page" role="alert">${echapper(e.raison)}</p>`;
      }
      throw e;
    }
  });
}

function rendreEquipe() {
  const etats = { reglee: "réglée", indisponible: "indisponible", hors_equipe: "par défaut" };
  const membre = equipeAffichee.find((m) => m.agent === membreRegle);
  let corps;
  if (membre) {
    const versions = versionsUtilisables().filter((v) => v.agent === membre.agent);
    const choix = (id, nom, detail) => lignePage(
      `data-version-de-l-equipe="${attribut(id)}" aria-pressed="${id === membre.version}"`,
      nom, id === membre.version ? `<span class="changer">✓ Réglée</span>` : "Choisir", detail);
    corps = `
      <h3>Agent</h3>
      <ul class="liste-page">${lignePage("data-changer-membre", membre.agent, `<span class="changer">Changer</span>`)}</ul>
      ${membre.raison ? `<p class="erreur-page">${echapper(membre.raison)}</p>` : ""}
      <h3>Sur quelle version ouvrir ses carnets ?</h3>
      <ul class="liste-page">${choix("", "Version par défaut", "celle de l'agent, pour tous les projets")}${versions.map((v) => choix(v.id, v.nom, outilEtModele(v))).join("")}</ul>`;
  } else {
    corps = `
      <h3>Équipe</h3>
      <p class="aide">La version sur laquelle s'ouvre chaque nouveau carnet de ce projet.</p>
      <ul class="liste-page">${equipeAffichee.map((m) => (m.version || m.effective
    ? lignePage(`data-membre="${attribut(m.agent)}"`, m.agent, `${etats[m.etat]} ›`, m.effective ? m.effective.nom : "aucune version")
    : `<li class="ligne-page sans-version" data-membre="${attribut(m.agent)}"><span class="nom">${echapper(m.agent)}</span><span class="droite">aucune version</span></li>`)).join("")}</ul>
      <ul class="liste-page retour-projet">${lignePage("data-retour-au-projet", "Retour au projet", "›", "ouvrir une conversation")}</ul>`;
  }
  document.getElementById("page-projet").innerHTML =
    `<h2>${echapper(projetAffiche)}</h2>${erreurDuProjet ? `<p class="erreur-page" role="alert">${echapper(erreurDuProjet)}</p>` : ""}${corps}`;
}

function choisirMembre(agent) {
  const quitte = membreRegle;
  membreRegle = agent;
  erreurDuProjet = "";
  rendreEquipe();
  const boutons = [...document.querySelectorAll("#page-projet button")];
  (agent ? boutons.find((b) => b.getAttribute("aria-pressed") === "true") || boutons.find((b) => b.dataset.versionDeLEquipe !== undefined)
    : boutons.find((b) => b.dataset.membre === quitte))?.focus();
}

function reglerMembre(version) {
  if (reglageEnCours) return undefined;
  reglageEnCours = true;
  const projet = projetAffiche;
  return tenter(async () => {
    try {
      const { equipe } = await appel("POST", "/projets/configuration", { projet, agent: membreRegle, version });
      // La page a pu changer de projet, ou revenir au choix de l'agent.
      if (projet !== projetAffiche || !equipeAffichee) return;
      equipeAffichee = equipe;
      choisirMembre("");
    } catch (e) {
      if (e instanceof Refus && projet === projetAffiche && equipeAffichee) {
        erreurDuProjet = e.raison;
        rendreEquipe();
      }
      throw e;
    } finally {
      reglageEnCours = false;
    }
  });
}

function revenirAuProjet() {
  equipeAffichee = null;
  membreRegle = "";
  choisirAgentDuProjet("");
}

// Changer d'étape redessine la page : le focus va au premier choix, sans quoi
// il retomberait sur `body` et le clavier repartirait du haut.
function choisirAgentDuProjet(agent) {
  agentDuProjet = agent;
  erreurDuProjet = "";
  rendrePageProjet();
  document.querySelector(`#page-projet button[${agent ? "data-version-du-projet" : "data-agent-du-projet"}]`)?.focus();
}

function creerSurProjet(version) {
  if (creationSurProjet) return undefined;
  creationSurProjet = true;
  const projet = projetAffiche;
  return tenter(async () => {
    try {
      const session = await appel("POST", "/sessions", { version, agent: agentDuProjet, projet });
      versionsConnues = null;
      agentsConnus = null;
      rangerModule(moduleDe("projet"));
      await chargerSessions();
      choisirSession(session.id);
    } catch (e) {
      // Le projet a pu être renommé ou déplacé : le refus se dit ici, sous les
      // yeux, et la liste du menu se relit.
      if (e instanceof Refus) {
        erreurDuProjet = e.raison;
        rendrePageProjet();
        await relireListes().catch(() => {});
      }
      throw e;
    } finally {
      creationSurProjet = false;
    }
  });
}

document.getElementById("page-projet").addEventListener("click", (e) => {
  const b = e.target.closest ? e.target.closest("button") : null;
  if (!b) return undefined;
  if (b.dataset.agentDuProjet) return choisirAgentDuProjet(b.dataset.agentDuProjet);
  if (b.dataset.changerAgent !== undefined) return choisirAgentDuProjet("");
  if (b.dataset.versionDuProjet) return creerSurProjet(b.dataset.versionDuProjet);
  if (b.dataset.equipeDuProjet !== undefined) return ouvrirEquipe();
  if (b.dataset.membre) return choisirMembre(b.dataset.membre);
  if (b.dataset.changerMembre !== undefined) return choisirMembre("");
  if (b.dataset.versionDeLEquipe !== undefined) return reglerMembre(b.dataset.versionDeLEquipe);
  if (b.dataset.retourAuProjet !== undefined) return revenirAuProjet();
  return undefined;
});
