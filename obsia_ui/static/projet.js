// US-125 (M7) : la page d'un projet en attente — l'agent d'abord, puis sa
// version, et la conversation naît sur ce projet, rattachée ensuite au carnet
// qu'elle créera (M4). La même page au téléphone (écran plein) et au bureau (le
// tiroir). O1 (US-111, US-112) : les réglages du projet s'y posent, dessous —
// l'équipe, la version sur laquelle s'ouvre chaque agent. O3 : les réglages se
// rangent en sous-menus repliables, l'équipe et les sous-agents. Un projet ouvert
// y vient par sa ligne du menu ou par son nom en haut de la conversation : la
// page s'ouvre alors sur ces réglages.
let projetAffiche = "";
let agentDuProjet = "";
let erreurDuProjet = "";
let creationSurProjet = false;
// O1 : l'équipe, telle que `GET /projets/configuration` la rend ; `null` tant
// que la page montre le choix de l'agent.
let equipeAffichee = null;
let sousAgentsAffiches = [];
let versionsDeSousAgent = [];
let seuilDuProjet = null;
// O4a : les réglages de l'orchestrateur tels que la page les montre, et l'interrupteur.
let orchestrateurDuProjet = {};
let orchestrationActive = true;
let membreRegle = "";
// Le sous-menu d'où vient l'agent touché, et ceux qui sont dépliés.
let sectionReglee = "equipe";
let sectionsOuvertes = new Set(["equipe"]);
let reglageEnCours = false;
let pageProjetSurEquipe = false;
// D'où l'on vient : ‹ y ramène, au téléphone (`fermer-tiroir`).
let pageProjetDepuisLeFil = false;

function ouvrirPageProjet(nom, { equipe = false, depuisLeFil = false, section = "equipe" } = {}) {
  projetAffiche = nom;
  pageProjetSurEquipe = equipe;
  pageProjetDepuisLeFil = depuisLeFil;
  equipeAffichee = null;
  membreRegle = "";
  sectionsOuvertes = new Set([section]);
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
      <ul class="liste-page">${lignePage("data-equipe-du-projet", "Équipe, sous-agents, contexte, orchestrateur", "›", "la version de chaque agent, le seuil, le suivi")}</ul>`;
  return undefined;
}

// --- O1 : l'équipe du projet ----------------------------------------------

function prendreConfiguration(configuration) {
  equipeAffichee = configuration.equipe;
  sousAgentsAffiches = configuration.sous_agents;
  seuilDuProjet = configuration.seuil_reinitialisation;
  orchestrateurDuProjet = Object.fromEntries(CHAMPS_ORCHESTRATEUR.map((c) => [c, configuration[c]]));
  orchestrationActive = configuration.orchestration_active;
}

function ouvrirEquipe() {
  const projet = projetAffiche;
  return tenter(async () => {
    try {
      // Relue à chaque ouverture : un autre appareil a pu la régler.
      versionsConnues = null;
      agentsConnus = null;
      const [configuration, toutes] = await Promise.all([
        appel("GET", "/projets/configuration?projet=" + encodeURIComponent(projet)), appel("GET", "/versions"),
        chargerVersionsEtAgents()]);
      if (projet !== projetAffiche) return;
      versionsDeSousAgent = toutes.versions.filter((v) => v.catalogue === "sous-agent");
      prendreConfiguration(configuration);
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

// Les deux sous-menus : ce que chacun règle, et l'attribut de ses lignes.
const SECTIONS_DU_PROJET = [
  { cle: "equipe", titre: "Équipe", attribut: "data-membre", membres: () => equipeAffichee,
    aide: "La version sur laquelle s'ouvre chaque nouveau carnet de ce projet.",
    question: "Sur quelle version ouvrir ses carnets ?", defaut: "celle de l'agent, pour tous les projets",
    versions: () => versionsUtilisables() },
  { cle: "sous-agents", titre: "Sous-agents", attribut: "data-sous-agent-du-projet", membres: () => sousAgentsAffiches,
    aide: "La version proposée quand un agent délègue sans en nommer une : vous validez la carte. Seule la relecture d'une PR part sans demander, avec la version réglée ici pour le contradicteur ; sans réglage, elle demande aussi.",
    question: "Quelle version proposer en sous-agent ?", defaut: "sa première version de sous-agent lançable",
    versions: () => versionsDeSousAgent.filter((v) => v.lancable) },
];
const ETATS_DU_MEMBRE = { reglee: "réglée", indisponible: "indisponible", hors_equipe: "par défaut" };

function rendreSection(section) {
  const lignes = section.membres().map((m) => (m.version || m.effective
    ? lignePage(`${section.attribut}="${attribut(m.agent)}"`, m.agent, `${ETATS_DU_MEMBRE[m.etat]} ›`, m.effective ? m.effective.nom : "aucune version")
    : `<li class="ligne-page sans-version" ${section.attribut}="${attribut(m.agent)}"><span class="nom">${echapper(m.agent)}</span><span class="droite">aucune version</span></li>`));
  return `
      <details class="section-projet" data-section-projet="${section.cle}"${sectionsOuvertes.has(section.cle) ? " open" : ""}>
        <summary>${section.titre}</summary>
        <p class="aide">${section.aide}</p>
        <ul class="liste-page">${lignes.join("")}</ul>
      </details>`;
}

// O3b (US-114) : le seuil de réinitialisation. En dessous de cette valeur, la
// page prévient : le contexte de départ peut déjà le dépasser.
const SEUIL_BAS = 30;

function rendreSeuil() {
  const bas = seuilDuProjet !== null && seuilDuProjet < SEUIL_BAS
    ? `<p class="aide seuil-bas" role="status">Seuil bas : l'agent peut repartir à neuf à chaque commit de son carnet.</p>` : "";
  return `
      <details class="section-projet" data-section-projet="contexte"${sectionsOuvertes.has("contexte") ? " open" : ""}>
        <summary>Contexte</summary>
        <p class="aide">Passé ce seuil, l'agent repart en session neuve, avec son seul carnet, à la fin d'un tour, dès que le dernier commit de ce carnet, fait après ce passage, porte « Étape en cours ». Le fil reste. Ce qu'il faisait tourner en arrière-plan s'arrête.</p>
        <form class="seuil-projet" data-seuil-du-projet>
          <label for="seuil-du-projet">Seuil, en % de la fenêtre du modèle</label>
          <input id="seuil-du-projet" type="number" min="1" max="100" step="1" inputmode="numeric" placeholder="aucun" value="${seuilDuProjet ?? ""}">
          <button type="submit">Enregistrer</button>
        </form>
        ${bas}${mentionEteinte("aucun agent n'est réinitialisé")}
        <p class="aide">Vide : jamais. Un modèle qui n'annonce pas sa fenêtre n'est jamais réinitialisé.</p>
      </details>`;
}

// O4a (US-117) : l'orchestrateur du projet. Le niveau « autonome »
// s'ajoutera avec la tranche qui le livre.
const CHAMPS_ORCHESTRATEUR = ["niveau", "priorite", "carnets_actifs_max"];
const NIVEAUX_ORCHESTRATEUR = { non_suivi: "Non suivi", observateur: "Observateur", prudent: "Prudent" };

function mentionEteinte(effet) {
  return orchestrationActive ? "" : `<p class="aide orchestration-eteinte" role="status">Orchestration éteinte au menu Configuration : ${effet}. Ce réglage est gardé.</p>`;
}

function rendreOrchestrateur() {
  const { niveau, priorite, carnets_actifs_max: actifs } = orchestrateurDuProjet;
  return `
      <details class="section-projet" data-section-projet="orchestrateur"${sectionsOuvertes.has("orchestrateur") ? " open" : ""}>
        <summary>Orchestrateur</summary>
        <p class="aide">Observateur : l'orchestrateur lit les carnets du projet et montre ce qu'il enverrait, sans rien envoyer. Prudent : ses messages attendent votre accord, et ne partent qu'une fois validés. Il lui faut un modèle : Configuration, « Orchestrateur ».</p>
        ${mentionEteinte("aucun projet n'est suivi")}
        <form class="seuil-projet orchestrateur-projet" data-orchestrateur-du-projet>
          <label for="orchestrateur-niveau">Niveau</label>
          <select id="orchestrateur-niveau" name="niveau">${Object.entries(NIVEAUX_ORCHESTRATEUR).map(([id, nom]) =>
            `<option value="${id}"${id === niveau ? " selected" : ""}>${nom}</option>`).join("")}</select>
          <label for="orchestrateur-priorite">Priorité, de 0 à 9 (9 passe d'abord)</label>
          <input id="orchestrateur-priorite" name="priorite" type="number" min="0" max="9" step="1" inputmode="numeric" value="${priorite}">
          <label for="orchestrateur-actifs">Carnets actifs au plus</label>
          <input id="orchestrateur-actifs" name="carnets_actifs_max" type="number" min="1" max="99" step="1" inputmode="numeric" placeholder="sans limite" value="${actifs ?? ""}">
          <button type="submit">Enregistrer</button>
        </form>
      </details>`;
}

// Seuls les champs changés partent : un autre appareil a pu régler les autres.
function reglerOrchestrateur(formulaire) {
  const nombre = (texte) => (texte.trim() === "" ? null : Number(texte));
  const saisis = { niveau: formulaire.elements.niveau.value, priorite: nombre(formulaire.elements.priorite.value),
    carnets_actifs_max: nombre(formulaire.elements.carnets_actifs_max.value) };
  const changes = Object.fromEntries(Object.entries(saisis).filter(([c, v]) => v !== orchestrateurDuProjet[c]));
  if (!Object.keys(changes).length) return undefined;
  return reglerChamps(changes, "orchestrateur-niveau");
}

const reglerSeuil = (texte) => reglerChamps(
  { seuil_reinitialisation: texte.trim() === "" ? null : Number(texte) }, "seuil-du-projet");

function reglerChamps(champs, focus) {
  if (reglageEnCours) return undefined;
  reglageEnCours = true;
  const projet = projetAffiche;
  return tenter(async () => {
    try {
      const configuration = await appel("POST", "/projets/configuration",
        { projet, ...champs });
      if (projet !== projetAffiche || !equipeAffichee) return;
      prendreConfiguration(configuration);
      erreurDuProjet = "";
      rendreEquipe();
      document.getElementById(focus)?.focus();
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

function rendreEquipe() {
  const section = SECTIONS_DU_PROJET.find((s) => s.cle === sectionReglee);
  const membre = section.membres().find((m) => m.agent === membreRegle);
  let corps;
  if (membre) {
    const versions = section.versions().filter((v) => v.agent === membre.agent);
    const choix = (id, nom, detail) => lignePage(
      `data-version-de-l-equipe="${attribut(id)}" aria-pressed="${id === membre.version}"`,
      nom, id === membre.version ? `<span class="changer">✓ Réglée</span>` : "Choisir", detail);
    corps = `
      <h3>${section.cle === "equipe" ? "Agent" : "Sous-agent"}</h3>
      <ul class="liste-page">${lignePage("data-changer-membre", membre.agent, `<span class="changer">Changer</span>`)}</ul>
      ${membre.raison ? `<p class="erreur-page">${echapper(membre.raison)}</p>` : ""}
      <h3>${section.question}</h3>
      <ul class="liste-page">${choix("", "Version par défaut", section.defaut)}${versions.map((v) => choix(v.id, v.nom, outilEtModele(v))).join("")}</ul>`;
  } else {
    corps = `${SECTIONS_DU_PROJET.map(rendreSection).join("")}${rendreSeuil()}${rendreOrchestrateur()}
      <ul class="liste-page retour-projet">${lignePage("data-retour-au-projet", "Retour au projet", "›", "ouvrir une conversation")}</ul>`;
  }
  document.getElementById("page-projet").innerHTML =
    `<h2>${echapper(projetAffiche)}</h2>${erreurDuProjet ? `<p class="erreur-page" role="alert">${echapper(erreurDuProjet)}</p>` : ""}${corps}`;
}

function choisirMembre(agent, cle = sectionReglee) {
  const quitte = membreRegle;
  membreRegle = agent;
  sectionReglee = cle;
  erreurDuProjet = "";
  rendreEquipe();
  const boutons = [...document.querySelectorAll("#page-projet button")];
  const ligne = SECTIONS_DU_PROJET.find((s) => s.cle === cle).attribut;
  (agent ? boutons.find((b) => b.getAttribute("aria-pressed") === "true") || boutons.find((b) => b.dataset.versionDeLEquipe !== undefined)
    : boutons.find((b) => b.getAttribute(ligne) === quitte))?.focus();
}

function reglerMembre(version) {
  if (reglageEnCours) return undefined;
  reglageEnCours = true;
  const projet = projetAffiche;
  return tenter(async () => {
    try {
      const configuration = await appel("POST", "/projets/configuration",
        { projet, agent: membreRegle, version, catalogue: sectionReglee === "equipe" ? "agent" : "sous-agent" });
      // La page a pu changer de projet, ou revenir au choix de l'agent.
      if (projet !== projetAffiche || !equipeAffichee) return;
      prendreConfiguration(configuration);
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
  if (b.dataset.membre) return choisirMembre(b.dataset.membre, "equipe");
  if (b.dataset.sousAgentDuProjet) return choisirMembre(b.dataset.sousAgentDuProjet, "sous-agents");
  if (b.dataset.changerMembre !== undefined) return choisirMembre("");
  if (b.dataset.versionDeLEquipe !== undefined) return reglerMembre(b.dataset.versionDeLEquipe);
  if (b.dataset.retourAuProjet !== undefined) return revenirAuProjet();
  return undefined;
});

// `toggle` ne remonte pas : écouté à la descente. L'état se garde pour que le
// sous-menu soit encore déplié après un réglage.
document.getElementById("page-projet").addEventListener("toggle", (e) => {
  const cle = e.target.dataset.sectionProjet;
  if (!cle) return;
  if (e.target.open) sectionsOuvertes.add(cle);
  else sectionsOuvertes.delete(cle);
}, true);

document.getElementById("page-projet").addEventListener("submit", (e) => {
  if (e.target.dataset.orchestrateurDuProjet !== undefined) {
    e.preventDefault();
    return reglerOrchestrateur(e.target);
  }
  if (e.target.dataset.seuilDuProjet === undefined) return undefined;
  e.preventDefault();
  return reglerSeuil(e.target.querySelector("input").value);
});
