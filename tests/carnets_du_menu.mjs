// M3 du chantier « le menu Conversations » (US-104) : « Chantiers en cours »
// range une ligne par carnet sous son projet, relevé dans un vrai Chromium au
// bureau puis au téléphone ; depuis US-110, chaque projet se replie. Ce script ne juge rien : il imprime une ligne JSON
// par étape ; `test_carnets_du_menu_page.py` compare.
//
// Usage : node tests/carnets_du_menu.mjs <url avec jeton> <carnet pris> <carnet libre>

import { attendre, emettre, ouvrirNavigateur } from "./chromium.mjs";

const [url, carnetPris, carnetLibre] = process.argv.slice(2);
if (!url || !carnetPris || !carnetLibre) {
  console.error("usage : node tests/carnets_du_menu.mjs <url avec jeton> <carnet pris> <carnet libre>");
  process.exit(2);
}

// Chaque projet de « Chantiers en cours » : sa ligne de titre, puis ses carnets.
const RELEVE = `(() => {
  const liste = document.getElementById("liste-chantiers-gauche");
  const projets = [...liste.querySelectorAll(":scope > li")].filter((li) => li.querySelector(".nom-projet")).map((li) => {
    const tete = li.querySelector(":scope > .ligne-projet") || li;
    const nom = li.querySelector(".nom-projet");
    const sym = tete.querySelector(".etat");
    const bouton = nom.closest("button");
    const ul = li.querySelector(":scope > ul.carnets-du-projet");
    return {
      nom: nom.textContent.trim(),
      cliquable: !!bouton || tete.querySelectorAll(":scope > button, :scope > .bloc-nom button").length > 0,
      deplie: bouton ? bouton.getAttribute("aria-expanded") : null,
      controle: bouton && ul ? bouton.getAttribute("aria-controls") === ul.id : false,
      chevron: bouton ? (bouton.querySelector(".chevron") || {}).textContent?.trim() || "" : "",
      haut: bouton ? bouton.getBoundingClientRect().height : 0,
      // Ce qui s'affiche, pas l'attribut : une règle CSS peut écraser l'attribut hidden.
      carnetsVisibles: !!ul && getComputedStyle(ul).display !== "none" && ul.getBoundingClientRect().height > 0,
      sous: (tete.querySelector(".sous") || {}).textContent?.trim() || "",
      etat: sym ? ([...sym.classList].find((c) => c !== "etat") || "repos") : null,
      carnets: [...li.querySelectorAll(":scope > ul.carnets-du-projet > li")].map((k) => {
        const b = k.querySelector(".bloc-nom button.nom-conv");
        const s = k.querySelector(":scope > .etat");
        const lire = k.querySelector(":scope > button[data-lire-carnet]");
        return {
          titre: b ? b.textContent.trim() : null,
          carnet: b ? b.dataset.chantier : null,
          session: b ? b.dataset.ouvrirSession || null : null,
          sous: (k.querySelector(".sous") || {}).textContent?.trim() || "",
          etat: s ? ([...s.classList].find((c) => c !== "etat") || "repos") : null,
          lire: lire ? { carnet: lire.dataset.lireCarnet, label: lire.getAttribute("aria-label"), haut: lire.getBoundingClientRect().height } : null,
          renommer: !!k.querySelector(":scope > button[data-renommer-session]"),
          supprimer: !!k.querySelector(":scope > button[data-supprimer-session]"),
        };
      }),
    };
  });
  return {
    projets,
    boutonCarnets: !!document.querySelector("#panneau-gauche .bouton-carnets"),
    sessions: [...document.querySelectorAll("#liste-sessions .nom-conv")].map((b) => b.textContent.trim()),
    closes: [...document.querySelectorAll("#liste-conversations-closes .nom-conv")].map((b) => b.textContent.trim()),
  };
})()`;

const compte = `(async () => {
  const h = { headers: { "Authorization": "Bearer " + localStorage.getItem("obsia_ui_token") } };
  const liste = (await (await fetch("/sessions", h)).json()).sessions;
  const tours = {};
  for (const s of liste) tours[s.id] = ((await (await fetch("/sessions/" + s.id, h)).json()).tours || []).length;
  return { total: liste.length, tours, courante: typeof idSessionCourante === "undefined" ? null : idSessionCourante,
           parCarnet: Object.fromEntries(liste.filter((s) => s.chantier).map((s) => [s.chantier, s.id])) };
})()`;

const deplies = `(async () => {
  const h = { headers: { "Authorization": "Bearer " + localStorage.getItem("obsia_ui_token") } };
  const liste = (await (await fetch("/chantiers", h)).json()).chantiers;
  return Object.fromEntries(liste.map((c) => [c.nom, c.deplie]));
})()`;

const clicProjet = (nom) => `(() => {
  const n = [...document.querySelectorAll("#liste-chantiers-gauche .nom-projet")].find((x) => x.textContent.trim() === ${JSON.stringify(nom)});
  const b = n && n.closest("button");
  if (!b) return false;
  b.click();
  return true;
})()`;

// Le tiroir des conversations, au téléphone : ouvert, ou rendu au fil.
const TIROIR = `document.getElementById("panneau-gauche").classList.contains("ouvert-mobile")`;

const clicCarnet = (carnet) => `(() => {
  const b = [...document.querySelectorAll("#liste-chantiers-gauche button.nom-conv")].find((x) => x.dataset.chantier === ${JSON.stringify(carnet)});
  if (!b) return false;
  b.click();
  return true;
})()`;

let navigateur;
async function main() {
  navigateur = await ouvrirNavigateur();
  const { s, evaluer } = navigateur;

  await s("Emulation.setDeviceMetricsOverride", { width: 1280, height: 800, deviceScaleFactor: 1, mobile: false });
  await s("Page.navigate", { url });
  await attendre(2000);
  emettre({ scenario: "bureau-replie", ...(await evaluer(RELEVE)), serveur: await evaluer(deplies) });

  // Déplier Alpha : ses carnets se montrent, le serveur le retient.
  emettre({ scenario: "clic-projet", trouve: await evaluer(clicProjet("Alpha")) });
  await attendre(800);
  emettre({ scenario: "bureau", ...(await evaluer(RELEVE)), serveur: await evaluer(deplies) });

  // Un carnet qui a sa conversation : le clic l'ouvre, rien n'est créé ni envoyé.
  const avant = await evaluer(compte);
  emettre({ scenario: "clic-pris", trouve: await evaluer(clicCarnet(carnetPris)) });
  await attendre(1500);
  emettre({ scenario: "clic-pris-apres", avant, apres: await evaluer(compte) });

  // La redirection elle-même : ouvrir le carnet comme le fait « Ouvrir » du
  // module coffre (sans connaître la conversation) amène à l'existante.
  await evaluer(`ouvrirChantier(${JSON.stringify(carnetPris)})`);
  await attendre(2000);
  emettre({ scenario: "redirection", avant, apres: await evaluer(compte) });

  // Un carnet sans conversation : le clic en crée une, et l'amorce part.
  const avantLibre = await evaluer(compte);
  emettre({ scenario: "clic-libre", trouve: await evaluer(clicCarnet(carnetLibre)) });
  await attendre(3000);
  emettre({ scenario: "clic-libre-apres", avant: avantLibre, apres: await evaluer(compte) });

  // L'icône du carnet ouvre sa lecture.
  await evaluer(`document.querySelector('#liste-chantiers-gauche button[data-lire-carnet="${carnetPris}"]').click()`);
  await attendre(1500);
  emettre({ scenario: "lecture", affiche: await evaluer(`typeof carnetAffiche === "undefined" ? null : carnetAffiche`) });

  await s("Emulation.setDeviceMetricsOverride", { width: 390, height: 844, deviceScaleFactor: 1, mobile: true });
  await s("Page.navigate", { url });
  await attendre(2000);
  await evaluer(`document.getElementById("onglet-conversations").click()`);
  await attendre(600);
  emettre({ scenario: "telephone", ...(await evaluer(RELEVE)) });

  // Replier Alpha au téléphone : le serveur le retient pour tous.
  await evaluer(clicProjet("Alpha"));
  await attendre(800);
  emettre({ scenario: "telephone-replie", ...(await evaluer(RELEVE)), serveur: await evaluer(deplies), tiroir: await evaluer(TIROIR) });
}

main()
  .catch((e) => { console.error(e.message); process.exitCode = 1; })
  .finally(() => navigateur?.fermer());
