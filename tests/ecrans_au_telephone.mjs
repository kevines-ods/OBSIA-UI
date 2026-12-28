// La garde du téléphone (M7) : chaque écran ouvert à 390 × 844, au doigt, sur un
// coffre chargé. Relève ce qui se voit et ne devrait pas : un élément `hidden`
// affiché, un texte écrasé en colonne étroite, un débordement, une cible trop
// petite. Ce script ne juge rien : `test_ecrans_au_telephone.py` compare.
//
// Usage : node tests/ecrans_au_telephone.mjs <url avec jeton> [dossier de captures]

import fs from "node:fs";
import path from "node:path";
import { attendre, attendreQue, emettre, ouvrirNavigateur, toutDeplier } from "./chromium.mjs";

const [url, captures] = process.argv.slice(2);
if (!url) {
  console.error("usage : node tests/ecrans_au_telephone.mjs <url avec jeton> [dossier de captures]");
  process.exit(2);
}
const LARGEUR = 390;

const RELEVE = `(() => {
  const L = ${LARGEUR};
  const visible = (e) => { const r = e.getBoundingClientRect(); return r.width > 0 && r.height > 0 && getComputedStyle(e).visibility !== "hidden" && !e.closest("[inert]"); };
  const nom = (e) => (e.id ? "#" + e.id : e.tagName.toLowerCase() + (typeof e.className === "string" && e.className ? "." + e.className.split(" ")[0] : "")) + " « " + e.textContent.replace(/\\s+/g, " ").trim().slice(0, 40) + " »";
  // Ce qui défile dans son propre cadre peut dépasser l'écran sans déborder.
  const defile = (e) => { for (let p = e.parentElement; p && p !== document.body; p = p.parentElement) { if (["auto", "scroll"].includes(getComputedStyle(p).overflowX) && p.scrollWidth > p.clientWidth && p.id !== "tiroirs" && p.id !== "panneau-gauche") return true; } return false; };
  const tous = [...document.body.querySelectorAll("*")].filter(visible);
  const lignes = (e) => { const r = document.createRange(); r.selectNodeContents(e); return new Set([...r.getClientRects()].filter((x) => x.width > 1).map((x) => Math.round(x.top / 6))).size; };
  const textes = tous.filter((e) => [...e.childNodes].some((n) => n.nodeType === 3 && n.textContent.trim().length >= 8));
  return {
    largeurPage: document.documentElement.scrollWidth,
    cachesAffiches: [...document.querySelectorAll("[hidden]")].filter((e) => getComputedStyle(e).display !== "none").map(nom),
    ecrases: textes.filter((e) => e.getBoundingClientRect().width < L * 0.45 && lignes(e) >= 3).map(nom),
    debordent: tous.filter((e) => { const r = e.getBoundingClientRect(); return (r.right > L + 1 || r.left < -1) && !defile(e); }).map(nom),
    petites: tous.filter((e) => e.matches("button, summary, select, textarea, input:not([type=checkbox]):not([type=radio])"))
      .filter((e) => { const r = e.getBoundingClientRect(); return r.width < 43.5 || r.height < 43.5; }).map(nom),
    // Un titre de section se lit contre son trait, pas flottant au-dessus.
    decolles: [...document.querySelectorAll("#panneau-gauche .sous-titre")].filter(visible).filter((e) => {
      const r = document.createRange(); r.selectNodeContents(e);
      const bas = Math.max(...[...r.getClientRects()].filter((x) => x.width > 1 && x.height < 30).map((x) => x.bottom));
      return e.getBoundingClientRect().bottom - bas > 10;
    }).map(nom),
    elements: tous.length,
  };
})()`;

const n = await ouvrirNavigateur();
let rang = 0;
async function relever(ecran) {
  emettre({ scenario: ecran, ...(await n.evaluer(RELEVE)) });
  if (!captures) return;
  const { data } = await n.s("Page.captureScreenshot", { format: "png" });
  rang += 1;
  fs.writeFileSync(path.join(captures, `${String(rang).padStart(2, "0")}-${ecran}.png`), Buffer.from(data, "base64"));
}
const cliquer = (selecteur) => n.evaluer(`(() => { const b = document.querySelector(${JSON.stringify(selecteur)}); if (!b) return false; b.scrollIntoView({ block: "center" }); b.click(); return true; })()`);

try {
  await n.s("Emulation.setDeviceMetricsOverride", { width: LARGEUR, height: 844, deviceScaleFactor: captures ? 2 : 1, mobile: true });
  await n.s("Emulation.setTouchEmulationEnabled", { enabled: true, maxTouchPoints: 5 });
  await n.s("Emulation.setEmulatedMedia", { features: [{ name: "prefers-color-scheme", value: process.env.THEME || "light" }] });
  await n.s("Page.navigate", { url });
  await attendreQue(n.evaluer, `!!document.querySelector("#liste-chantiers-gauche .nom-projet")`);
  await attendre(500);
  await n.evaluer(`fermerTiroir()`);
  await attendre(300);
  await relever("fil");

  await cliquer("#onglet-conversations");
  await attendre(400);
  await relever("conversations");
  await toutDeplier(n.evaluer);
  for (const titre of await n.evaluer(`[...document.querySelectorAll("#panneau-gauche .titre-section[aria-expanded=false]")].map((b) => b.id)`)) {
    await cliquer(`#${titre}`);
    await attendre(150);
  }
  await relever("conversations-depliees");

  // Le projet au nom le plus long, l'agent qui a le plus de versions.
  await n.evaluer(`[...document.querySelectorAll("[data-projet-attente]")].sort((a, b) => b.textContent.length - a.textContent.length)[0].click()`);
  await attendreQue(n.evaluer, `!!document.querySelector("#page-projet button[data-agent-du-projet]")`, 5000);
  await attendre(300);
  await relever("projet-agent");
  await cliquer("#page-projet button[data-agent-du-projet='batisseur']");
  await attendre(300);
  await relever("projet-version");
  // O1 : l'équipe du projet, puis les versions d'un de ses agents.
  await cliquer("#page-projet button[data-equipe-du-projet]");
  await attendreQue(n.evaluer, `!!document.querySelector("#page-projet button[data-membre]")`, 5000);
  await attendre(300);
  await relever("projet-equipe");
  await cliquer("#page-projet details[data-section-projet='sous-agents'] > summary");
  await attendre(300);
  await relever("projet-sous-agents");
  await cliquer("#page-projet button[data-membre='batisseur']");
  await attendre(300);
  await relever("projet-equipe-version");
  await n.evaluer(`fermerTiroir(); tiroirConversations(false)`);
  await attendre(300);

  await cliquer("#onglet-reglages");
  await attendre(300);
  await relever("reglages");
  // Chaque entrée de Configuration, d'après la page : un écran ajouté demain
  // est ouvert sans qu'on l'inscrive ici.
  for (const id of await n.evaluer(`[...document.querySelectorAll("#menu-configuration button[id]")].map((b) => b.id)`)) {
    await n.evaluer(`fermerTiroir()`);
    await attendre(150);
    if (await n.evaluer(`document.getElementById("menu-configuration").hidden`)) await cliquer("#onglet-reglages");
    await attendre(150);
    await cliquer(`#${id}`);
    await attendre(800);
    await relever(id.replace(/^bouton-/, ""));
  }
} catch (e) {
  console.error(e.message);
  process.exitCode = 1;
} finally {
  n.fermer();
}
