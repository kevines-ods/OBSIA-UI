// Suppression d'une version d'agent depuis l'interface : le bouton
// « Supprimer » du formulaire d'édition, avec sa confirmation, envoie bien
// `POST /versions/<id>/suppression` et la version quitte la liste.
// Ne juge rien : une ligne JSON par mesure, `test_suppression_version.py`
// compare.
//
// Usage : node tests/suppression_version.mjs <url avec jeton>

import { attendre, emettre, ouvrirNavigateur } from "./chromium.mjs";

const url = process.argv[2];
if (!url) {
  console.error("usage : node tests/suppression_version.mjs <url avec jeton>");
  process.exit(2);
}

let navigateur;
async function main() {
  navigateur = await ouvrirNavigateur();
  const { s, evaluer } = navigateur;

  await s("Emulation.setDeviceMetricsOverride", { width: 1280, height: 800, deviceScaleFactor: 1, mobile: false });
  await s("Page.navigate", { url });
  await attendre(1500);

  // Deux versions via l'API (openai_compat : toujours connu, rien à simuler).
  const cree = await evaluer(`(async () => {
    const appel = async (methode, chemin, corps) => {
      const rep = await fetch(chemin, {
        method: methode,
        headers: { "Authorization": "Bearer " + localStorage.getItem("obsia_ui_token"), "Content-Type": "application/json" },
        body: corps ? JSON.stringify(corps) : undefined,
      });
      return { statut: rep.status, corps: await rep.json() };
    };
    const v1 = await appel("POST", "/versions", { nom: "à supprimer", agent: "assistant", outil: "openai_compat", modele: "", ecrire: false });
    const v2 = await appel("POST", "/versions", { nom: "à garder", agent: "assistant", outil: "openai_compat", modele: "", ecrire: false });
    return { statut: v1.statut, v1: v1.corps.id, v2: v2.corps.id };
  })()`);
  emettre({ scenario: "versions-creees", ...cree });

  // Panneau Agents.
  await evaluer(`document.getElementById("bouton-configuration").click()`);
  await attendre(200);
  await evaluer(`document.getElementById("bouton-agents").click()`);
  await attendre(1200);

  // Espion de fetch + confirm piloté.
  await evaluer(`window.__requetes = []; window.__confirm = null;
    const f0 = window.fetch.bind(window);
    window.fetch = (u, o) => { window.__requetes.push((o && o.method || "GET") + " " + u); return f0(u, o); };
    window.confirm = (m) => { window.__confirm = m; return window.__confirm_reponse; };`);

  // Ouvrir l'édition de la première version.
  await evaluer(`document.querySelector('#liste-versions [data-ouvrir-version]').click()`);
  await attendre(1200);
  emettre({
    scenario: "edition-ouverte",
    formulaireVisible: await evaluer(`!document.getElementById("formulaire-version").hidden`),
    supprimerVisible: await evaluer(`!document.getElementById("bouton-supprimer-version").hidden`),
    titre: await evaluer(`document.getElementById("formulaire-version-titre").textContent.trim()`),
  });

  // 1. Annulation de la confirmation : aucune requête de suppression ne part.
  await evaluer(`window.__confirm_reponse = false; window.__requetes = [];`);
  await evaluer(`document.getElementById("bouton-supprimer-version").click()`);
  await attendre(800);
  emettre({
    scenario: "annulation",
    confirmationDemandee: await evaluer(`window.__confirm || ""`),
    requetes: await evaluer(`window.__requetes`),
    liste: await evaluer(`document.getElementById("liste-versions").innerText`),
  });

  // 2. Confirmation : la suppression part, la liste se met à jour, le
  //    formulaire se referme.
  await evaluer(`window.__confirm_reponse = true; window.__requetes = [];`);
  await evaluer(`document.getElementById("bouton-supprimer-version").click()`);
  await attendre(1500);
  emettre({
    scenario: "suppression",
    requetes: await evaluer(`window.__requetes`),
    liste: await evaluer(`document.getElementById("liste-versions").innerText`),
    formulaireVisible: await evaluer(`!document.getElementById("formulaire-version").hidden`),
  });
}

main().catch((e) => { console.error(e); process.exit(1); })
  .finally(() => { if (navigateur) navigateur.fermer(); });
