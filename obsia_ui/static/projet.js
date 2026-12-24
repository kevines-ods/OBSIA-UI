// US-125 (M7) : la page d'un projet en attente — l'agent d'abord, puis sa
// version, et la conversation naît sur ce projet, rattachée ensuite au carnet
// qu'elle créera (M4). La même page au téléphone (écran plein) et au bureau (le
// tiroir). Les réglages du projet s'y poseront, sous le choix de la version.
let projetAffiche = "";
let agentDuProjet = "";
let erreurDuProjet = "";
let creationSurProjet = false;

function ouvrirPageProjet(nom) {
  projetAffiche = nom;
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
  return tenter(async () => {
    // Relus à chaque ouverture : une version a pu naître entre-temps.
    versionsConnues = null;
    agentsConnus = null;
    await chargerVersionsEtAgents();
    rendrePageProjet();
  });
}

function rendrePageProjet() {
  const bloc = document.getElementById("page-projet");
  const utilisables = (versionsConnues || []).filter((v) => !v.outil_disparu && !v.orpheline);
  const groupes = groupesParAgent(utilisables, agentsConnus);
  const choisi = groupes.find((g) => g.agent === agentDuProjet && g.versions.length);
  const erreur = erreurDuProjet || (utilisables.length ? "" : "Aucune version d'agent utilisable. Crée-en une dans Agents.");
  const ligne = (attributs, nom, droite, detail = "") =>
    `<li><button type="button" class="ligne-page" ${attributs}><span class="nom">${echapper(nom)}${detail ? `<span class="detail">${echapper(detail)}</span>` : ""}</span><span class="droite">${droite}</span></button></li>`;
  let corps = "";
  if (choisi) {
    corps = `
      <h3>Agent</h3>
      <ul class="liste-page">${ligne("data-changer-agent", choisi.agent, `<span class="changer">Changer</span>`)}</ul>
      <h3>Avec quelle version ?</h3>
      <ul class="liste-page">${choisi.versions.map((v) =>
        ligne(`data-version-du-projet="${attribut(v.id)}"`, v.nom, "Ouvrir ›", [String(v.outil || "").replace(/^acp:/, ""), v.modele].filter(Boolean).join(" · "))).join("")}</ul>`;
  } else if (utilisables.length) {
    const avec = groupes.filter((g) => g.versions.length);
    const sans = groupes.filter((g) => !g.versions.length);
    corps = `
      <h3>Avec quel agent ?</h3>
      <ul class="liste-page">${avec.map((g) =>
        ligne(`data-agent-du-projet="${attribut(g.agent)}"`, g.agent, `${g.versions.length} version${g.versions.length > 1 ? "s" : ""} ›`)).join("")}${sans.map((g) =>
        `<li class="ligne-page sans-version"><span class="nom">${echapper(g.agent)}</span><span class="droite">aucune version</span></li>`).join("")}</ul>`;
  }
  bloc.innerHTML = `<h2>${echapper(projetAffiche)}</h2>${erreur ? `<p class="erreur-page" role="alert">${echapper(erreur)}</p>` : ""}${corps}`;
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
  return undefined;
});
