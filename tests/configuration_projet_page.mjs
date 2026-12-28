// O1 (US-111, US-112) : la configuration d'un projet, relevée dans un vrai
// Chromium au bureau puis au téléphone. Ce script ne juge rien : une ligne JSON
// par étape, `test_configuration_projet_page.py` compare.
//
// Usage : node tests/configuration_projet_page.mjs '<réglages JSON>'

import fs from "node:fs";
import { attendre, attendreQue, emettre, ouvrirNavigateur } from "./chromium.mjs";

const { url, ids, un, deux, fichier } = JSON.parse(process.argv[2]);

const RELEVE = `(() => {
  const visible = (el) => !!el && getComputedStyle(el).display !== "none" && el.getBoundingClientRect().height > 0;
  const texte = (el) => el.textContent.replace(/\\s+/g, " ").trim();
  const p = document.getElementById("page-projet");
  const etiquette = document.getElementById("projet-courant");
  return {
    deplie: document.querySelector("[data-deplier-projet]")?.getAttribute("aria-expanded"),
    reglages: [...document.querySelectorAll("button[data-regler-projet]")].filter(visible).map((b) => b.getAttribute("aria-label")),
    tiroir: document.getElementById("panneau-gauche").classList.contains("ouvert-mobile"),
    role: etiquette.getAttribute("role"), tabindex: etiquette.getAttribute("tabindex"), etiquette: etiquette.textContent,
    page: !visible(p) ? null : {
      nom: (p.querySelector("h2") || {}).textContent, texte: texte(p),
      agents: p.querySelectorAll("button[data-agent-du-projet]").length,
      ligneEquipe: !!p.querySelector("button[data-equipe-du-projet]"),
      equipe: [...p.querySelectorAll("[data-membre]")].filter(visible).map((e) => ({ agent: e.dataset.membre, texte: texte(e), bouton: e.tagName === "BUTTON" })),
      choix: [...p.querySelectorAll("button[data-version-de-l-equipe]")].filter(visible).map((b) => ({ nom: b.querySelector(".nom").firstChild.textContent.trim(), choisi: b.getAttribute("aria-pressed") })),
      sections: [...p.querySelectorAll("details[data-section-projet]")].map((d) => ({ nom: d.dataset.sectionProjet, ouverte: d.open, titre: texte(d.querySelector("summary")), haut: d.querySelector("summary").getBoundingClientRect().height })),
      sousAgents: [...p.querySelectorAll("details[open] [data-sous-agent-du-projet]")].filter(visible).map((e) => ({ agent: e.dataset.sousAgentDuProjet, texte: texte(e), bouton: e.tagName === "BUTTON" })),
      focusSous: document.activeElement?.dataset?.sousAgentDuProjet || "",
      cibles: [...p.querySelectorAll("button")].filter(visible).map((b) => b.getBoundingClientRect().height),
      erreur: ((p.querySelector("[role=alert]") || {}).textContent || "").trim(),
      focus: document.activeElement?.dataset?.membre || "",
    },
  };
})()`;
const ENTETES = `{ headers: { "Authorization": "Bearer " + localStorage.getItem("obsia_ui_token") } }`;
const COURANTE = `(async () => (await (await fetch("/sessions/" + idSessionCourante, ${ENTETES})).json()))()`;
const ORIGINE = `(document.querySelector("#tache .origine-version")?.textContent || "").replace(/\\s+/g, " ").trim()`;

const n = await ouvrirNavigateur();
const evaluer = n.evaluer;
const clic = (selecteur) => evaluer(`(() => { const b = document.querySelector(${JSON.stringify(selecteur)}); if (!b) return false; b.click(); return true; })()`);
const vu = (selecteur) => attendreQue(evaluer, `!!document.querySelector(${JSON.stringify(selecteur)})`, 6000);
const relever = async (scenario, plus = {}) => emettre({ scenario, ...(await evaluer(RELEVE)), ...plus });
const equipeAffichee = () => vu("#page-projet [data-membre]");
const choisir = async (agent, version) => {
  await clic(`#page-projet button[data-membre='${agent}']`);
  await vu("#page-projet button[data-version-de-l-equipe]");
  await clic(`#page-projet button[data-version-de-l-equipe='${version}']`);
  await equipeAffichee();
  await attendre(150);
};
const ecran = (width, height, mobile) => n.s("Emulation.setDeviceMetricsOverride", { width, height, deviceScaleFactor: 1, mobile });
const charger = async () => {
  await n.s("Page.navigate", { url });
  await vu("#liste-chantiers-gauche .nom-projet");
  await attendre(500);
};
const ouvrirCarnet = async (carnet) => {
  await evaluer(`ouvrirChantier(${JSON.stringify(carnet)})`);
  await attendre(900);
};

try {
  await ecran(1280, 800, false);
  await charger();
  await relever("bureau-menu");

  let trouve = await clic("button[data-regler-projet]");
  await equipeAffichee();
  await relever("bureau-ligne", { trouve, sessions: await evaluer(`(async () => (await (await fetch("/sessions", ${ENTETES})).json()).sessions.length)()`) });

  await clic("#bouton-projets-attente");
  await clic("button[data-projet-attente='Idées']");
  await vu("#page-projet button[data-agent-du-projet]");
  await relever("bureau-attente");
  await clic("#page-projet button[data-equipe-du-projet]");
  await equipeAffichee();
  await relever("bureau-attente-equipe");
  await clic("#page-projet button[data-retour-au-projet]");
  await attendre(150);
  await relever("bureau-retour-projet");

  await clic("button[data-regler-projet]");
  await equipeAffichee();
  await clic("#page-projet button[data-membre='batisseur']");
  await vu("#page-projet button[data-version-de-l-equipe]");
  await relever("choix");
  await clic(`#page-projet button[data-version-de-l-equipe='${ids["bati-deux"]}']`);
  await equipeAffichee();
  await attendre(150);
  await relever("reglee", { serveur: await evaluer(`(async () => {
    const lire = async (p) => (await (await fetch("/projets/configuration?projet=" + encodeURIComponent(p), ${ENTETES})).json()).equipe.find((m) => m.agent === "batisseur").version;
    return { alpha: await lire("alpha"), "Idées": await lire("Idées") };
  })()`) });

  // Un carnet ouvert maintenant part sur la version de l'équipe.
  await ouvrirCarnet(un);
  emettre({ scenario: "carnet-equipe", session: await evaluer(COURANTE), origine: await evaluer(ORIGINE) });

  await clic("button[data-regler-projet]");
  await equipeAffichee();
  await choisir("batisseur", "");
  await relever("retiree");
  await ouvrirCarnet(deux);
  const session = await evaluer(COURANTE);
  const origine = await evaluer(ORIGINE);
  await evaluer(`rafraichir()`);
  await attendre(400);
  const apresRendu = await evaluer(ORIGINE);

  // O3 : les sous-menus repliables, au toucher puis au clavier.
  const SECTION = "#page-projet details[data-section-projet='sous-agents']";
  await clic("button[data-regler-projet]");
  await equipeAffichee();
  await relever("sections");
  await clic(SECTION + " > summary");
  await attendre(150);
  await relever("sous-agents");
  await clic("#page-projet button[data-sous-agent-du-projet='visionnaire']");
  await vu("#page-projet button[data-version-de-l-equipe]");
  await relever("sous-agents-choix");
  await clic(`#page-projet button[data-version-de-l-equipe='${ids["sous-deux"]}']`);
  await equipeAffichee();
  await attendre(150);
  await relever("sous-agents-reglee");
  await evaluer(`document.querySelector("${SECTION} > summary").focus()`);
  for (const type of ["keyDown", "keyUp"]) {
    await n.s("Input.dispatchKeyEvent", { type, key: "Enter", code: "Enter", windowsVirtualKeyCode: 13, text: type === "keyDown" ? "\r" : undefined });
  }
  await attendre(150);
  await relever("sous-agents-clavier");
  // O3b : le seuil.
  const seuil = () => evaluer(`(() => { const f = document.querySelector("#page-projet form[data-seuil-du-projet]"); return f && { valeur: f.querySelector("input").value, texte: f.closest("details").textContent.replace(/\\s+/g, " "), ouvert: f.closest("details").open, haut: f.querySelector("input").getBoundingClientRect().height }; })()`);
  await clic("#page-projet details[data-section-projet='contexte'] > summary");
  await attendre(150);
  const regler = async (valeur) => {
    await evaluer(`(() => { const f = document.querySelector("#page-projet form[data-seuil-du-projet]"); if (!f) return; f.querySelector("input").value = ${JSON.stringify(valeur)}; f.requestSubmit(); })()`);
    await attendre(400);
    return seuil();
  };
  const seuils = { avant: await seuil(), haut: await regler("70"), bas: await regler("5"), vide: await regler("") };
  const alerte = (seuilProjet, tokens) => evaluer(`alerteDeContexte({ tokens: ${tokens}, fenetre: 200000, caracteres: 1, tours: 1, seuil_projet: ${seuilProjet} })`);
  emettre({ scenario: "seuils", seuils, alertes: { dessus: await alerte(50, 110000), dessous: await alerte(50, 90000), sans: await alerte(null, 110000), plein: await alerte(50, 190000) },
    coupure: await evaluer(`(() => { const d = document.createElement("div"); d.innerHTML = coupureEnHtml({ coupure: "Contexte <img src=x> réinitialisé" }); return { texte: d.textContent, images: d.querySelectorAll("img").length, vide: coupureEnHtml({}) }; })()`) });

  // Le nom du projet, en haut.
  await evaluer(`fermerTiroir()`);
  await clic("#projet-courant");
  await equipeAffichee();
  await relever("bureau-nom");
  await evaluer(`fermerTiroir()`);
  await evaluer(`document.getElementById("projet-courant").dispatchEvent(new KeyboardEvent("keydown", { key: "Enter", bubbles: true }))`);
  await equipeAffichee();
  await relever("bureau-nom-clavier");
  await evaluer(`fermerTiroir()`);

  // Une conversation sans projet, nommée pour que l'étiquette s'affiche.
  const sansProjet = await evaluer(`(async () => {
    const s = await appel("POST", "/sessions", { version: ${JSON.stringify(ids["bati-un"])}, agent: "batisseur" });
    await appel("POST", "/sessions/" + s.id + "/nom", { nom: "Divers" }).catch(() => {});
    await chargerSessions(); choisirSession(s.id); return s.id; })()`);
  await attendre(700);
  emettre({ scenario: "carnet-hors-equipe", session, origine, apresRendu, autre: await evaluer(ORIGINE) });
  await clic("#projet-courant");
  await attendre(300);
  await relever("bureau-sans-projet");

  // Une version réglée puis supprimée.
  await clic("button[data-regler-projet]");
  await equipeAffichee();
  await choisir("visionnaire", ids["vision-morte"]);
  await evaluer(`appel("POST", "/versions/${ids["vision-morte"]}/suppression", {})`);
  await evaluer(`fermerTiroir()`);
  await clic("button[data-regler-projet]");
  await equipeAffichee();
  await relever("supprimee");
  await clic("#page-projet button[data-membre='visionnaire']");
  await attendre(200);
  await relever("supprimee-choix");
  await clic("#page-projet button[data-version-de-l-equipe='']");
  await attendre(500);
  await relever("supprimee-retiree");

  await evaluer(`ouvrirPageProjet("gamma", { equipe: true })`);
  await vu("#page-projet [role=alert]");
  await relever("renomme");
  const sain = fs.readFileSync(fichier, "utf8");
  fs.writeFileSync(fichier, "{ cassé");
  await clic("button[data-regler-projet]");
  await vu("#page-projet [role=alert]");
  await attendre(300);
  await relever("illisible");
  fs.writeFileSync(fichier, sain);

  await ecran(390, 844, true);
  await charger();
  await clic("#onglet-conversations");
  await attendre(400);
  await relever("tel-menu", await evaluer(`({
    boutons: [...document.querySelectorAll("button[data-regler-projet]")].map((b) => { const r = b.getBoundingClientRect(); return { haut: r.height, large: r.width }; }),
    largeNom: document.querySelector(".ligne-projet").getBoundingClientRect().width })`));
  await clic("button[data-regler-projet]");
  await equipeAffichee();
  await clic("#page-projet details[data-section-projet='sous-agents'] > summary");
  await attendre(150);
  await relever("tel-ligne");
  await clic("#page-projet button[data-membre='batisseur']");
  await vu("#page-projet button[data-version-de-l-equipe]");
  await relever("tel-choix");
  await clic("#fermer-tiroir");
  await attendre(300);
  await relever("tel-ligne-retour");
  await evaluer(`tiroirConversations(false)`);
  await evaluer(`choisirSession(${JSON.stringify(session.id)})`);
  await attendre(700);
  // Ce que le doigt atteint, au-delà du trait dessiné : 22 px de part et d'autre.
  const portee = await evaluer(`(() => { const e = document.getElementById("projet-courant"), r = e.getBoundingClientRect(), x = r.left + r.width / 2, y = r.top + r.height / 2;
    const manques = []; for (let d = -21; d <= 21; d++) if (y + d >= 0 && document.elementFromPoint(x, y + d) !== e) manques.push(d); return manques; })()`);
  await clic("#projet-courant");
  await equipeAffichee();
  await relever("tel-nom", { portee });
  await clic("#fermer-tiroir");
  await attendre(300);
  await relever("tel-nom-retour");
  await evaluer(`choisirSession(${JSON.stringify(sansProjet)})`);
  await attendre(700);
  await clic("#projet-courant");
  await attendre(300);
  await relever("tel-sans-projet");
} catch (e) {
  console.error(e.message);
  process.exitCode = 1;
} finally {
  n.fermer();
}
