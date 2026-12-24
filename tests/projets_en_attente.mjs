// M5 et M7 du chantier « le menu Conversations » (US-106) : la section « Projets
// en attente » et la page d'un projet (un agent, puis sa version), relevées dans
// un vrai Chromium au bureau puis au téléphone. Ce
// script ne juge rien : une ligne JSON par étape, `test_projets_en_attente.py`
// compare.
//
// Usage : node tests/projets_en_attente.mjs <url avec jeton> <id de la version>

import { attendre, attendreQue, emettre, ouvrirNavigateur } from "./chromium.mjs";

const [url, version] = process.argv.slice(2);
if (!url || !version) {
  console.error("usage : node tests/projets_en_attente.mjs <url avec jeton> <id de la version>");
  process.exit(2);
}

// Ce qui s'affiche, pas les attributs : une règle CSS peut écraser `hidden`.
const RELEVE = `(() => {
  const visible = (el) => !!el && getComputedStyle(el).display !== "none" && el.getBoundingClientRect().height > 0;
  const titre = document.getElementById("bouton-projets-attente");
  const liste = document.getElementById("liste-projets-attente");
  return {
    sections: [...document.querySelectorAll("#panneau-gauche .sous-titre")].filter(visible).map((t) => t.textContent.replace(/[▸▾]/g, "").replace(/\\s+/g, " ").trim()),
    titreVisible: visible(titre),
    deplie: titre ? titre.getAttribute("aria-expanded") : null,
    controle: titre && liste ? titre.getAttribute("aria-controls") === liste.id : false,
    chevron: titre ? ((titre.querySelector(".chevron") || {}).textContent || "").trim() : "",
    compte: titre ? ((titre.querySelector(".compte") || {}).textContent || "").trim() : "",
    hautTitre: titre ? titre.getBoundingClientRect().height : 0,
    listeVisible: visible(liste),
    projets: liste ? [...liste.querySelectorAll("button[data-projet-attente]")].filter(visible).map((b) => ({
      nom: b.textContent.replace(/[▸▾]/g, "").trim(), ouvert: b.getAttribute("aria-expanded"), haut: b.getBoundingClientRect().height,
    })) : [],
    dansLeMenu: liste ? liste.querySelectorAll("[data-groupe-agent], [data-projet-version], [data-agent-du-projet]").length : 0,
    page: (() => {
      const p = document.getElementById("page-projet");
      if (!visible(p)) return null;
      const boutons = (sel) => [...p.querySelectorAll(sel)].filter(visible).map((b) => ({
        nom: (b.querySelector(".nom") || b).firstChild.textContent.trim(), texte: b.textContent.replace(/\\s+/g, " ").trim(),
        haut: b.getBoundingClientRect().height, large: b.getBoundingClientRect().width,
      }));
      return {
        nom: (p.querySelector("h2") || {}).textContent, questions: [...p.querySelectorAll("h3")].filter(visible).map((h) => h.textContent.trim()),
        agents: boutons("button[data-agent-du-projet]"), versions: boutons("button[data-version-du-projet]"), changer: boutons("button[data-changer-agent]"),
        sansVersion: [...p.querySelectorAll(".sans-version .nom")].filter(visible).map((e) => e.textContent.trim()),
        erreur: ((p.querySelector("[role=alert]") || {}).textContent || "").trim(), large: p.getBoundingClientRect().width,
        focusDedans: p.contains(document.activeElement),
      };
    })(),
    onglet: ((document.querySelector("#barre-onglets [aria-current=page]") || {}).dataset || {}).onglet || "",
    refus: (() => { const r = document.getElementById("refus"); return r && r.style.display !== "none" ? r.textContent.trim() : ""; })(),
    tiroir: document.getElementById("panneau-gauche").classList.contains("ouvert-mobile"),
  };
})()`;

const COMPTE = `(async () => {
  const h = { headers: { "Authorization": "Bearer " + localStorage.getItem("obsia_ui_token") } };
  const liste = (await (await fetch("/sessions", h)).json()).sessions;
  const details = {};
  for (const s of liste) { const d = await (await fetch("/sessions/" + s.id, h)).json(); details[s.id] = { projet: d.projet, chantier: d.chantier, version_id: d.version_id, tours: (d.tours || []).length }; }
  return { total: liste.length, details, courante: typeof idSessionCourante === "undefined" ? null : idSessionCourante };
})()`;

const cliquer = (selecteur) => `(() => { const b = document.querySelector(${JSON.stringify(selecteur)}); if (!b) return false; b.click(); return true; })()`;
const clicProjet = (nom) => `(() => {
  const b = [...document.querySelectorAll("#liste-projets-attente button[data-projet-attente]")].find((x) => x.dataset.projetAttente === ${JSON.stringify(nom)});
  if (!b) return false; b.click(); return true; })()`;
const clicAgent = cliquer("#page-projet button[data-agent-du-projet='assistant']");
const clicVersion = cliquer(`#page-projet button[data-version-du-projet='${version}']`);
const agentsAffiches = `!!document.querySelector("#page-projet button[data-agent-du-projet]")`;

let navigateur;
async function main() {
  navigateur = await ouvrirNavigateur();
  const { s, evaluer } = navigateur;

  await s("Emulation.setDeviceMetricsOverride", { width: 1280, height: 800, deviceScaleFactor: 1, mobile: false });
  await s("Page.navigate", { url });
  await attendreQue(evaluer, `!!document.querySelector("#liste-chantiers-gauche .nom-projet")`);
  await attendre(500);
  emettre({ scenario: "bureau-replie", ...(await evaluer(RELEVE)) });

  emettre({ scenario: "clic-section", trouve: await evaluer(cliquer("#bouton-projets-attente")) });
  await attendre(300);
  emettre({ scenario: "bureau-deplie", ...(await evaluer(RELEVE)) });

  emettre({ scenario: "clic-projet", trouve: await evaluer(clicProjet("beta")) });
  await attendreQue(evaluer, agentsAffiches, 10000);
  emettre({ scenario: "page-agents", ...(await evaluer(RELEVE)) });
  emettre({ scenario: "clic-agent", trouve: await evaluer(clicAgent) });
  await attendre(200);
  emettre({ scenario: "page-versions", ...(await evaluer(RELEVE)) });
  emettre({ scenario: "clic-changer", trouve: await evaluer(cliquer("#page-projet button[data-changer-agent]")) });
  await attendre(200);
  emettre({ scenario: "page-changer", ...(await evaluer(RELEVE)) });
  await evaluer(clicAgent);

  // Deux touchers rapprochés sur la même version : une seule conversation.
  const avant = await evaluer(COMPTE);
  emettre({ scenario: "clic-version", trouve: await evaluer(`(() => { const b = document.querySelector("#page-projet button[data-version-du-projet]"); if (!b || b.dataset.versionDuProjet !== ${JSON.stringify(version)}) return false; b.click(); b.click(); return true; })()`) });
  await attendreQue(evaluer, `(async () => (await (await fetch("/sessions", { headers: { "Authorization": "Bearer " + localStorage.getItem("obsia_ui_token") } })).json()).sessions.length > ${avant.total})()`, 10000);
  await attendre(800);
  emettre({ scenario: "creee", avant, apres: await evaluer(COMPTE), ...(await evaluer(RELEVE)) });

  // Un projet renommé entre deux affichages : l'écran le montre encore, le
  // serveur ne le connaît plus. Le refus se dit, la liste se relit.
  await evaluer(`(() => { derniersProjetsEnAttente = [...derniersProjetsEnAttente, "gamma"]; projetsAttenteOuverts = true; rendreProjetsEnAttente(); })()`);
  await evaluer(clicProjet("gamma"));
  await attendreQue(evaluer, agentsAffiches, 10000);
  await evaluer(clicAgent);
  const avantPerime = await evaluer(COMPTE);
  emettre({ scenario: "clic-perime", trouve: await evaluer(clicVersion) });
  await attendre(1500);
  emettre({ scenario: "perime", avant: avantPerime, apres: await evaluer(COMPTE), ...(await evaluer(RELEVE)) });

  // Aucune version utilisable : la page le dit au lieu d'une liste muette.
  await evaluer(`(() => { versionsConnues = []; choisirAgentDuProjet(""); })()`);
  emettre({ scenario: "sans-version", ...(await evaluer(RELEVE)) });
  await evaluer(`fermerTiroir()`);

  // Aucun projet en attente : la section disparaît.
  await evaluer(`(() => { derniersProjetsEnAttente = []; rendreProjetsEnAttente(); })()`);
  emettre({ scenario: "vide", ...(await evaluer(RELEVE)) });

  await s("Emulation.setDeviceMetricsOverride", { width: 390, height: 844, deviceScaleFactor: 1, mobile: true });
  await s("Page.navigate", { url });
  await attendreQue(evaluer, `!!document.querySelector("#liste-chantiers-gauche .nom-projet")`);
  await evaluer(`document.getElementById("onglet-conversations").click()`);
  await attendre(600);
  await evaluer(cliquer("#bouton-projets-attente"));
  await attendre(300);
  emettre({ scenario: "telephone-menu", ...(await evaluer(RELEVE)) });
  await evaluer(clicProjet("Idées"));
  await attendreQue(evaluer, agentsAffiches, 10000);
  await attendre(200);
  emettre({ scenario: "telephone-agents", ...(await evaluer(RELEVE)) });
  // ‹ rend la liste d'où l'on vient, pas le fil.
  await evaluer(cliquer("#fermer-tiroir"));
  await attendre(300);
  emettre({ scenario: "telephone-retour", ...(await evaluer(RELEVE)) });
  await evaluer(clicProjet("Idées"));
  await attendreQue(evaluer, agentsAffiches, 10000);
  await evaluer(clicAgent);
  await attendre(200);
  emettre({ scenario: "telephone-versions", ...(await evaluer(RELEVE)) });
  const avantTel = await evaluer(COMPTE);
  emettre({ scenario: "clic-version-telephone", trouve: await evaluer(clicVersion) });
  await attendre(2000);
  emettre({ scenario: "creee-telephone", avant: avantTel, apres: await evaluer(COMPTE), ...(await evaluer(RELEVE)) });
}

main()
  .catch((e) => { console.error(e.message); process.exitCode = 1; })
  .finally(() => navigateur?.fermer());
