// Cadrage 2026-11-06 — deux entrées Configuration (« Agents », « Sous-agents »),
// sous-menus par agent dans le panneau Agents, catalogue dans le formulaire.
// Ne juge rien : une ligne JSON par mesure, test_catalogue_versions_page.py compare.
//
// Usage : node tests/catalogue_versions.mjs <url avec jeton>

import { attendre, emettre, ouvrirNavigateur } from "./chromium.mjs";

const url = process.argv[2];
if (!url) {
  console.error("usage : node tests/catalogue_versions.mjs <url avec jeton>");
  process.exit(2);
}

let navigateur;
async function main() {
  navigateur = await ouvrirNavigateur();
  const { s, evaluer } = navigateur;

  await s("Emulation.setDeviceMetricsOverride", { width: 1280, height: 800, deviceScaleFactor: 1, mobile: false });
  await s("Page.navigate", { url });
  await attendre(1500);

  // Deux versions via l'API : une « agent », une « sous-agent » (openai_compat,
  // toujours connu ; sans bac -> non lançable -> badge « non lançable » attendu).
  const cree = await evaluer(`(async () => {
    const appel = async (methode, chemin, corps) => {
      const rep = await fetch(chemin, {
        method: methode,
        headers: { "Authorization": "Bearer " + localStorage.getItem("obsia_ui_token"), "Content-Type": "application/json" },
        body: corps ? JSON.stringify(corps) : undefined,
      });
      return { statut: rep.status, corps: await rep.json() };
    };
    const conv = await appel("POST", "/versions", { nom: "conv", agent: "assistant", outil: "openai_compat", modele: "", catalogue: "agent" });
    const sous = await appel("POST", "/versions", { nom: "sous", agent: "assistant", outil: "openai_compat", modele: "", catalogue: "sous-agent" });
    return { conv: conv.statut, sous: sous.statut };
  })()`);
  emettre({ scenario: "versions-creees", ...cree });

  // Le menu Configuration porte les deux entrées.
  await evaluer(`document.getElementById("bouton-configuration").click()`);
  await attendre(300);
  emettre({
    scenario: "menu-configuration",
    entrees: await evaluer(`[...document.querySelectorAll("#menu-configuration button")].map((b) => b.textContent.trim())`),
  });
  await evaluer(`document.getElementById("bouton-configuration").click()`);
  await attendre(200);

  // Panneau Agents : sous-menu par agent, replié puis déplié.
  await evaluer(`document.getElementById("bouton-configuration").click()`);
  await attendre(200);
  await evaluer(`[...document.querySelectorAll("#menu-configuration button")].find((b) => b.dataset.titre === "Agents").click()`);
  await attendre(1200);
  const initial = await evaluer(`(() => ({
    groupes: [...document.querySelectorAll("#liste-versions [data-groupe-agent]")].map((b) => b.dataset.groupeAgent),
    sousMenuCache: !!document.querySelector("#liste-versions .sous-menu-agent") && document.querySelector("#liste-versions .sous-menu-agent").hidden,
    nomsVisibles: [...document.querySelectorAll("#liste-versions [data-ouvrir-version]")].filter((b) => b.offsetParent !== null).map((b) => b.textContent.trim()),
    catalogueOptions: [...document.querySelectorAll("#version-catalogue option")].map((o) => o.value),
    menuDefaut: [...document.querySelectorAll("#menu-version-defaut [data-version-defaut]")].map((b) => b.textContent.trim()),
  }))()`);
  emettre({ scenario: "agents-initial", ...initial });

  await evaluer(`document.querySelector('#liste-versions [data-groupe-agent="assistant"]').click()`);
  await attendre(300);
  emettre({
    scenario: "agents-deplie",
    sousMenuVisible: await evaluer(`!document.querySelector("#liste-versions .sous-menu-agent").hidden`),
    noms: await evaluer(`[...document.querySelectorAll("#liste-versions [data-ouvrir-version]")].map((b) => b.textContent.trim())`),
  });

  // Panneau Sous-agents : sa propre page, liste filtrée, badge non lançable.
  await evaluer(`document.getElementById("bouton-configuration").click()`);
  await attendre(200);
  await evaluer(`[...document.querySelectorAll("#menu-configuration button")].find((b) => b.dataset.titre === "Sous-agents").click()`);
  await attendre(1200);
  emettre({
    scenario: "sous-agents",
    panneauVisible: await evaluer(`document.getElementById("sous-agents").style.display === "block"`),
    noms: await evaluer(`[...document.querySelectorAll("#liste-sous-agents [data-ouvrir-version]")].map((b) => b.textContent.trim())`),
    badgeNonLancable: await evaluer(`document.getElementById("liste-sous-agents").innerText.includes("non lançable")`),
  });

  // Premier clic d'édition depuis la page Sous-agents (relecture PR #149) :
  // le formulaire doit s'ouvrir même si le panneau Agents n'a jamais été chargé.
  await evaluer(`document.querySelector('#liste-sous-agents [data-ouvrir-version]').click()`);
  await attendre(1500);
  emettre({
    scenario: "edition-depuis-sous-agents",
    formulaireVisible: await evaluer(`!document.getElementById("formulaire-version").hidden`),
    catalogue: await evaluer(`document.getElementById("version-catalogue").value`),
    titre: await evaluer(`document.getElementById("formulaire-version-titre").textContent.trim()`),
    // Bug UX Kev : rester sur la page Sous-agents, ne pas basculer sur Agents.
    sousAgentsVisible: await evaluer(`document.getElementById("sous-agents").style.display === "block"`),
    agentsVisible: await evaluer(`document.getElementById("agents").style.display === "block"`),
    formulaireDansSousAgents: await evaluer(`document.getElementById("formulaire-version").closest("#sous-agents") !== null`),
  });
  await evaluer(`document.getElementById("bouton-annuler-version").click()`);
  await attendre(300);

  // Création depuis la page Sous-agents : formulaire ouvert, catalogue pré-rempli.
  await evaluer(`document.getElementById("bouton-creer-sous-agent").click()`);
  await attendre(1200);
  emettre({
    scenario: "creation-sous-agent",
    formulaireVisible: await evaluer(`!document.getElementById("formulaire-version").hidden`),
    catalogue: await evaluer(`document.getElementById("version-catalogue").value`),
    titre: await evaluer(`document.getElementById("formulaire-version-titre").textContent.trim()`),
    sousAgentsVisible: await evaluer(`document.getElementById("sous-agents").style.display === "block"`),
    agentsVisible: await evaluer(`document.getElementById("agents").style.display === "block"`),
    formulaireDansSousAgents: await evaluer(`document.getElementById("formulaire-version").closest("#sous-agents") !== null`),
  });
  // Choix agent/version (2026-12-04) : l'agent de base d'un sous-agent se
  // choisit par le sous-menu ; une version existante sert de modèle.
  emettre({
    scenario: "menu-agent-base",
    menu: await evaluer(`(async () => {
      const m = document.getElementById("menu-agent-base");
      const visible = !m.hidden && document.getElementById("version-agent").hidden;
      const groupes = [...m.querySelectorAll("[data-groupe-agent]")].map((b) => b.dataset.groupeAgent);
      const g = m.querySelector("[data-groupe-agent]");
      g.click();
      const deplie = g.getAttribute("aria-expanded") === "true";
      const agent = document.getElementById("version-agent").value;
      const modele = m.querySelector("[data-modele-version]");
      const versions = (await (await fetch("/versions?token=j")).json()).versions;
      const cible = modele && versions.find((v) => v.id === modele.dataset.modeleVersion);
      if (modele) modele.click();
      await new Promise((r) => setTimeout(r, 800));
      const outil = document.getElementById("version-outil").value;
      document.getElementById("bouton-annuler-version").click();
      const refermee = m.hidden && !document.getElementById("version-agent").hidden;
      return { visible, groupes, deplie, agent, outilAttendu: cible ? cible.outil : null, outil, refermee };
    })()`),
  });

  // --- Relectures PR #152, sur une page rechargée (état vierge) -------------
  await s("Page.navigate", { url });
  await attendre(2000);

  // BLOQUANT 1 : DIRECTEMENT sur Sous-agents (Agents jamais ouvert), clic sur
  // un nom -> l'édition doit s'ouvrir (dernieresVersions rechargé si vide).
  await evaluer(`document.getElementById("bouton-configuration").click()`);
  await attendre(300);
  await evaluer(`[...document.querySelectorAll("#menu-configuration button")].find((b) => b.dataset.titre === "Sous-agents").click()`);
  await attendre(1500);
  await evaluer(`document.querySelector('#liste-sous-agents [data-ouvrir-version]').click()`);
  await evaluer(`(async () => { for (let i = 0; i < 80 && document.getElementById("formulaire-version").hidden; i++) await new Promise((r) => setTimeout(r, 100)); })()`);
  emettre({
    scenario: "edition-directe-sans-agents",
    formulaireVisible: await evaluer(`!document.getElementById("formulaire-version").hidden`),
    titre: await evaluer(`document.getElementById("formulaire-version-titre").textContent.trim()`),
  });
  await evaluer(`document.getElementById("bouton-annuler-version").click()`);
  await attendre(400);

  // BLOQUANT 2 : édition d'un agent ouverte depuis Agents, puis « Créer un
  // sous-agent » depuis Sous-agents -> formulaire réinitialisé.
  await evaluer(`document.getElementById("bouton-configuration").click()`);
  await attendre(300);
  await evaluer(`[...document.querySelectorAll("#menu-configuration button")].find((b) => b.dataset.titre === "Agents").click()`);
  await attendre(1500);
  await evaluer(`document.querySelector('#liste-versions [data-groupe-agent="assistant"]').click()`);
  await attendre(400);
  await evaluer(`document.querySelector('#liste-versions [data-ouvrir-version]').click()`);
  await evaluer(`(async () => { for (let i = 0; i < 80 && document.getElementById("formulaire-version").hidden; i++) await new Promise((r) => setTimeout(r, 100)); })()`);
  const editionOuverte = await evaluer(`({
    visible: !document.getElementById("formulaire-version").hidden,
    marqueur: document.getElementById("formulaire-version").dataset.versionEdition || null,
  })`);
  await evaluer(`document.getElementById("bouton-configuration").click()`);
  await attendre(300);
  await evaluer(`[...document.querySelectorAll("#menu-configuration button")].find((b) => b.dataset.titre === "Sous-agents").click()`);
  await attendre(1500);
  await evaluer(`document.getElementById("bouton-creer-sous-agent").click()`);
  await evaluer(`(async () => { for (let i = 0; i < 80 && document.getElementById("formulaire-version").hidden; i++) await new Promise((r) => setTimeout(r, 100)); })()`);
  emettre({
    scenario: "creation-apres-edition",
    editionOuverte,
    apresCreation: await evaluer(`({
      titre: document.getElementById("formulaire-version-titre").textContent.trim(),
      marqueur: document.getElementById("formulaire-version").dataset.versionEdition || null,
      catalogue: document.getElementById("version-catalogue").value,
    })`),
  });
}

main().catch((e) => { console.error(e); process.exit(1); })
  .finally(() => { if (navigateur) navigateur.fermer(); });
