// M6 du chantier « le menu Conversations » (US-107) : la section
// « Conversations closes », relevée dans un vrai Chromium au bureau puis au
// téléphone. Ce script ne juge rien : une ligne JSON par étape,
// `test_conversations_closes.py` compare.
//
// Usage : node tests/conversations_closes.mjs <url avec jeton> <id close> <id gelée>

import { attendre, attendreQue, emettre, ouvrirNavigateur } from "./chromium.mjs";

const [url, idClose, idGelee] = process.argv.slice(2);
if (!url || !idClose || !idGelee) {
  console.error("usage : node tests/conversations_closes.mjs <url avec jeton> <id close> <id gelée>");
  process.exit(2);
}

// Ce qui s'affiche, pas les attributs : une règle CSS peut écraser `hidden`.
const RELEVE = `(() => {
  const visible = (el) => !!el && getComputedStyle(el).display !== "none" && el.getBoundingClientRect().height > 0;
  const titre = document.getElementById("bouton-conversations-closes");
  const liste = document.getElementById("liste-conversations-closes");
  const noms = (sel) => [...document.querySelectorAll(sel)].map((b) => b.textContent.trim());
  return {
    sections: [...document.querySelectorAll("#panneau-gauche .sous-titre")].filter(visible).map((t) => t.textContent.replace(/[▸▾]/g, "").replace(/\\s+/g, " ").trim()),
    titreVisible: visible(titre),
    deplie: titre ? titre.getAttribute("aria-expanded") : null,
    controle: titre && liste ? titre.getAttribute("aria-controls") === liste.id : false,
    chevron: titre ? ((titre.querySelector(".chevron") || {}).textContent || "").trim() : "",
    compte: titre ? ((titre.querySelector(".compte") || {}).textContent || "").trim() : "",
    hautTitre: titre ? titre.getBoundingClientRect().height : 0,
    listeVisible: visible(liste),
    sessions: noms("#liste-sessions button.nom-conv"),
    dansChantiers: [...document.querySelectorAll("#liste-chantiers-gauche button[data-ouvrir-session]")]
      .map((b) => b.dataset.ouvrirSession).filter((i) => i === ${JSON.stringify(idClose)} || i === ${JSON.stringify(idGelee)}),
    closes: liste ? [...liste.querySelectorAll("li")].filter(visible).map((li) => {
      const nom = li.querySelector("button.nom-conv");
      const gestes = [...li.querySelectorAll("button")].filter(visible);
      return {
        nom: nom ? nom.textContent.trim() : "",
        courante: !!nom && nom.getAttribute("aria-current") === "true",
        renommer: !!li.querySelector("button[data-renommer-session]"),
        supprimer: !!li.querySelector("button[data-supprimer-session]"),
        haut: Math.min(...gestes.map((b) => b.getBoundingClientRect().height)),
      };
    }) : [],
    courante: typeof idSessionCourante === "undefined" ? null : idSessionCourante,
  };
})()`;

const RESTANTES = `(async () => {
  const h = { headers: { "Authorization": "Bearer " + localStorage.getItem("obsia_ui_token") } };
  return (await (await fetch("/sessions", h)).json()).sessions.map((s) => s.id);
})()`;

const cliquer = (selecteur) => `(() => { const b = document.querySelector(${JSON.stringify(selecteur)}); if (!b) return false; b.click(); return true; })()`;

let navigateur;
async function main() {
  navigateur = await ouvrirNavigateur();
  const { s, evaluer } = navigateur;

  await s("Emulation.setDeviceMetricsOverride", { width: 1280, height: 800, deviceScaleFactor: 1, mobile: false });
  await s("Page.navigate", { url });
  await attendreQue(evaluer, `!!document.querySelector("#liste-chantiers-gauche .nom-projet")`);
  await attendre(500);
  emettre({ scenario: "bureau-replie", ...(await evaluer(RELEVE)) });

  emettre({ scenario: "clic-section", trouve: await evaluer(cliquer("#bouton-conversations-closes")) });
  await attendre(300);
  emettre({ scenario: "bureau-deplie", ...(await evaluer(RELEVE)) });

  // Celle qui n'est pas déjà ouverte : le clic doit changer de conversation.
  emettre({ scenario: "avant-clic", ...(await evaluer(RELEVE)) });
  emettre({ scenario: "clic-nom", trouve: await evaluer(cliquer(`#liste-conversations-closes button[data-ouvrir-session="${idGelee}"]`)) });
  await attendreQue(evaluer, `typeof idSessionCourante !== "undefined" && idSessionCourante === ${JSON.stringify(idGelee)}`, 10000);
  await attendre(500);
  emettre({ scenario: "ouverte", ...(await evaluer(RELEVE)) });

  await evaluer(`window.confirm = () => true`);
  emettre({ scenario: "clic-supprimer", trouve: await evaluer(cliquer(`#liste-conversations-closes button[data-supprimer-session="${idGelee}"]`)) });
  await attendreQue(evaluer, `!document.querySelector('#liste-conversations-closes button[data-ouvrir-session="${idGelee}"]')`, 10000);
  emettre({ scenario: "supprimee", restantes: await evaluer(RESTANTES), ...(await evaluer(RELEVE)) });

  // Aucune conversation close : la section disparaît.
  await evaluer(`(() => { const garde = derniereListeSessions; derniereListeSessions = garde.filter((x) => !x.carnet_clos); rendreConversationsCloses(); derniereListeSessions = garde; })()`);
  emettre({ scenario: "vide", ...(await evaluer(RELEVE)) });

  await s("Emulation.setDeviceMetricsOverride", { width: 390, height: 844, deviceScaleFactor: 1, mobile: true });
  await s("Page.navigate", { url });
  await attendreQue(evaluer, `!!document.querySelector("#liste-chantiers-gauche .nom-projet")`);
  await evaluer(`document.getElementById("onglet-conversations").click()`);
  await attendre(600);
  await evaluer(cliquer("#bouton-conversations-closes"));
  await attendre(300);
  emettre({ scenario: "telephone", ...(await evaluer(RELEVE)) });
}

main()
  .catch((e) => { console.error(e.message); process.exitCode = 1; })
  .finally(() => navigateur?.fermer());
