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

