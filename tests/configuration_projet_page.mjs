// O1 (US-111, US-112) : la configuration d'un projet, relevée dans un vrai
// Chromium au bureau puis au téléphone. Ce script ne juge rien : une ligne JSON
// par étape, `test_configuration_projet_page.py` compare.
//
// Usage : node tests/configuration_projet_page.mjs '<réglages JSON>'

import fs from "node:fs";
import { attendre as pause, attendreQue, emettre, ouvrirNavigateur } from "./chromium.mjs";

const { url, ids, un, deux, fichier, journal } = JSON.parse(process.argv[2]);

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
// Après une pause, on attend encore que la page n'ait plus d'échange en cours :
// sur une machine chargée, la réponse d'un enregistrement dépasse toute durée
// fixe, et le relevé lisait l'ancienne valeur (CI de la #416). Le flux
// d'événements, qui ne finit jamais, ne compte pas.
const enVol = new Set();
let dernierEchange = 0;
n.surEvenement(({ method, params }) => {
  if (method === "Network.requestWillBeSent" && params.type !== "EventSource") enVol.add(params.requestId);
  else if (method !== "Network.loadingFinished" && method !== "Network.loadingFailed") return;
  else enVol.delete(params.requestId);
  dernierEchange = Date.now();
});
await n.s("Network.enable");
const attendre = async (ms) => {
  await pause(ms);
  const fin = Date.now() + 15000;
  while (Date.now() < fin && (enVol.size || Date.now() - dernierEchange < 100)) await pause(20);
  await evaluer("0"); // la page a traité la dernière réponse
};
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
  enVol.clear(); // ce que l'ancienne page attendait ne finira pas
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

  // O4a : l'orchestrateur du projet, et l'interrupteur global.
  const ORCHESTRATEUR = "#page-projet details[data-section-projet='orchestrateur']";
  const relire = () => evaluer(`(() => { const d = document.querySelector("${ORCHESTRATEUR}"); if (!d) return null;
    return { valeurs: ["niveau", "priorite", "carnets_actifs_max"].map((c) => d.querySelector("[name=" + c + "]").value), niveaux: [...d.querySelectorAll("select option")].map((x) => x.value),
      ouvert: d.open, texte: d.textContent.replace(/\\s+/g, " ") }; })()`);
  const saisir = async (valeurs) => {
    await evaluer(`(() => { const f = document.querySelector("${ORCHESTRATEUR} form"); if (!f) return; for (const [c, v] of Object.entries(${JSON.stringify(valeurs)})) f.elements[c].value = v; f.requestSubmit(); })()`);
    await attendre(400);
    return relire();
  };
  const serveur = () => evaluer(`appel("GET", "/projets/configuration?projet=alpha").then((c) => [c.niveau, c.priorite, c.carnets_actifs_max])`);
  await clic(ORCHESTRATEUR + " > summary");
  await attendre(150);
  const releves = { avant: await relire(), regle: await saisir({ niveau: "observateur", priorite: "4", carnets_actifs_max: "2" }) };
  const garde = await serveur();
  // Un autre appareil change le niveau pendant que cette page montre l'ancien.
  await evaluer(`appel("POST", "/projets/configuration", { projet: "alpha", niveau: "non_suivi" }).catch(() => {})`);
  await evaluer(`(() => { const vrai = window.fetch; window.fetch = (u, o) => { if (o && o.method === "POST") window.dernierEnvoi = Object.keys(JSON.parse(o.body)).sort(); return vrai(u, o); }; window.rendreFetch = () => { window.fetch = vrai; }; })()`);
  await saisir({ priorite: "5" });
  const envoi = await evaluer(`window.dernierEnvoi || null`);
  await evaluer(`rendreFetch()`);
  const apresAutre = await serveur();
  const interrupteur = () => evaluer(`(() => { const b = document.getElementById("bouton-orchestration"); return b && { role: b.getAttribute("role"), coche: b.getAttribute("aria-checked"), presse: b.getAttribute("aria-pressed"), texte: b.textContent.trim(), groupe: b.parentElement.id, menu: !document.getElementById("menu-configuration").hidden }; })()`);
  const menu = async (repos = attendre) => { await clic("#bouton-configuration"); await repos(300); };
  const mentions = async () => {
    await clic("button[data-regler-projet]");
    await equipeAffichee();
    await attendre(150);
    return evaluer(`[...document.querySelectorAll("#page-projet details[data-section-projet]")].filter((d) => d.textContent.includes("Orchestration éteinte")).map((d) => d.dataset.sectionProjet)`);
  };
  await menu();
  const bouton = { avant: await interrupteur() };
  await clic("#bouton-orchestration");
  await attendre(300);
  bouton.eteint = await interrupteur();
  await menu();
  const dites = { eteint: await mentions() };
  await evaluer(`appel("POST", "/orchestration", { active: true }).catch(() => {})`);
  await menu();
  bouton.relu = await interrupteur();
  await menu();
  dites.allume = await mentions();
  // Lecture en échec, puis lecture lente pendant laquelle on touche l'interrupteur (allumé jusqu'ici).
  const etatServeur = () => evaluer(`fetch("/orchestration", ${ENTETES}).then((r) => r.json()).then((o) => o.active)`);
  const detourner = (corps) => evaluer(`(() => { const vrai = window.fetch; window.rendreFetch = () => { window.fetch = vrai; }; window.fetch = (u, o) => String(u).includes("/orchestration") && (!o || o.method !== "POST") ? ${corps} : vrai(u, o); })()`);
  const inerte = () => evaluer(`document.getElementById("bouton-orchestration").getAttribute("aria-disabled")`);
  await detourner(`Promise.reject(new TypeError("réseau coupé"))`);
  await menu();
  const panne = { ...(await interrupteur()), inerte: await inerte() };
  await clic("#bouton-orchestration");
  await attendre(300);
  await evaluer(`rendreFetch()`);
  panne.serveur = await etatServeur();
  await menu();
  await detourner(`new Promise((r) => setTimeout(r, 500)).then(() => vrai(u, o))`);
  await menu(pause); // on touche l'interrupteur pendant la lecture, pas après
  await clic("#bouton-orchestration");
  await attendre(900);
  await evaluer(`rendreFetch()`);
  // La panne a rendu l'état inconnu : ce premier toucher ne fait que lire.
  const lent = { inconnu: await etatServeur() };
  await menu();
  await detourner(`new Promise((r) => setTimeout(r, 500)).then(() => vrai(u, o))`);
  await menu(pause); // on touche l'interrupteur pendant la lecture, pas après
  await clic("#bouton-orchestration");
  await attendre(1200);
  await evaluer(`rendreFetch()`);
  Object.assign(lent, { serveur: await etatServeur(), ...(await interrupteur()), inerte: await inerte(), nom: await evaluer(`document.getElementById("bouton-orchestration").getAttribute("aria-label")`) });
  await evaluer(`appel("POST", "/orchestration", { active: true })`);
  await menu();
  await ecran(390, 844, true);
  await clic(ORCHESTRATEUR + " > summary");
  await attendre(150);
  const telephone = await evaluer(`[...document.querySelectorAll("${ORCHESTRATEUR} select, ${ORCHESTRATEUR} input, ${ORCHESTRATEUR} form button")].map((x) => x.getBoundingClientRect().height)`);
  await evaluer(`fermerTiroir()`);
  await menu();
  telephone.push(await evaluer(`document.getElementById("bouton-orchestration")?.getBoundingClientRect().height || 0`));
  await menu();
  await ecran(1280, 800, false);
  await attendre(200);
  await clic("button[data-regler-projet]");
  await equipeAffichee();
  emettre({ scenario: "orchestrateur", releves, serveur: garde, envoi, apresAutre, bouton, mentions: dites, telephone, panne, lent });

  // O4b : le module « Orchestrateur », ouvert du menu.
  const etatModule = () => evaluer(`(() => { const e = (n) => document.getElementById("orchestrateur-" + n), v = (x) => !!x && x.getBoundingClientRect().height > 0;
    if (!e("outil")) return null;
    return { outil: e("outil").value, outils: [...e("outil").options].map((o) => [o.value, o.textContent]), modele: e("choix").value, modeles: [...e("choix").options].map((o) => o.value),
      etat: e("etat").textContent, enLigne: v(e("en-ligne")), libre: v(e("libre")) && !v(e("choix")) }; })()`);
  const moteur = () => evaluer(`appel("GET", "/orchestrateur").then((r) => r.moteur, () => null)`);
  const choisirOutil = async (id, attendu) => {
    await evaluer(`(() => { const s = document.getElementById("orchestrateur-outil"); if (!s) return; s.value = ${JSON.stringify(id)}; s.dispatchEvent(new Event("change", { bubbles: true })); })()`);
    await attendreQue(evaluer, attendu, 12000);
  };
  const enregistrer = async () => { await evaluer(`document.getElementById("orchestrateur-modele")?.requestSubmit()`); await attendre(400); };
  const ouvrirModuleOrchestrateur = async () => { await menu(); await clic("#bouton-orchestrateur"); await attendre(700); };
  // O4c : les projets suivis et la file d'attente.
  const listes = () => evaluer(`(() => { const l = (n) => [...document.querySelectorAll("#orchestrateur-" + n + " > li")].map((x) => ({ texte: x.textContent.replace(/\\s+/g, " ").trim(), bouton: !!x.querySelector("button") }));
    return { projets: l("projets"), file: l("file"), images: document.querySelectorAll("#orchestrateur-file img, #orchestrateur-projets img").length }; })()`);
  await evaluer(`fermerTiroir()`);
  await ouvrirModuleOrchestrateur();
  const module = { avant: await etatModule(), listesVides: await listes() };
  await evaluer(`appel("POST", "/projets/configuration", { projet: "alpha", niveau: "observateur", priorite: 4, carnets_actifs_max: 1 })`);
  await clic("#orchestrateur-relire");
  await attendre(400);
  module.listes = await listes();
  module.actifs = await evaluer(`appel("GET", "/orchestrateur").then((r) => (r.file || []).map((f) => f.actif))`);
  module.rendu = await evaluer(`(() => { if (typeof montrerSuiviOrchestrateur !== "function") return null;
    const f = (plus) => ({ carnet: "c", titre: "T", projet: "alpha", agent: "a", priorite: 0, conversation: "", etat: "", actif: true, ...plus });
    const vide = (plus) => { montrerSuiviOrchestrateur({ projets: [], projets_erreur: "", file: [], file_max: 4, ...plus }); return document.getElementById("orchestrateur-file").textContent; };
    window.filesVides = [vide({}), vide({ projets_erreur: "Réglage illisible" }), vide({ file_erreur: "File en panne" })];
    montrerSuiviOrchestrateur({ projets: [], projets_erreur: "Fichier illisible", file: [f({ titre: "<img src=x>", etat: "attend" }), f({ etat: "travaille" }), f({ etat: "echec" }), f({ etat: "nouvelle" }), f({ etat: "repos" })], file_max: 4 });
    return [...document.querySelectorAll("#orchestrateur-suivi p, #orchestrateur-suivi li")].map((x) => x.textContent.replace(/\\s+/g, " ").trim()); })()`);
  module.filesVides = await evaluer(`window.filesVides || []`);
  module.imagesListes = (await listes()).images;
  await clic("#orchestrateur-relire");
  await attendre(400);
  module.attendue = await evaluer(`appel("GET", "/orchestrateur").then((r) => ((r.file || []).find((f) => f.conversation) || {}).conversation || null)`);
  await evaluer(`idSessionCourante = null`);
  await clic("#orchestrateur-file button");
  await attendre(400);
  module.ouverte = await evaluer(`idSessionCourante`);
  await clic("#orchestrateur-projets button");
  await equipeAffichee();
  module.pageDuProjet = await evaluer(`(() => { const d = document.querySelector("${ORCHESTRATEUR}"); return { nom: document.querySelector("#page-projet h2")?.textContent, ouvert: d?.open, niveau: d?.querySelector("select")?.value }; })()`);
  await evaluer(`fermerTiroir()`);
  await ouvrirModuleOrchestrateur();
  await choisirOutil("openai_compat", `document.getElementById("orchestrateur-choix")?.options.length > 1`);
  module.choisi = await etatModule();
  await enregistrer();
  module.sansModele = await moteur();
  await evaluer(`(() => { const s = document.getElementById("orchestrateur-choix"); if (s) s.value = "test-model"; })()`);
  await enregistrer();
  module.regle = await etatModule();
  module.serveur = await moteur();
  const ligne = (plus) => JSON.stringify({ instant: 1798470000, evenement: "etape", projet: "alpha", carnet: "PROJETS/alpha/carnets/x.md", modele: "m", texte: "", cause: "c", ...plus });
  fs.writeFileSync(journal, [ligne({ statut: "propose", titre: "Le titre", texte: "Reprends <img src=x>", cause: "Étape <b>faite</b>" }), ligne({ statut: "aucun" }), ligne({ statut: "echec", cause: "panne" })].join("\n") + "\n");
  await evaluer(`fermerTiroir()`);
  await ouvrirModuleOrchestrateur();
  await attendreQue(evaluer, `document.getElementById("orchestrateur-choix")?.value === "test-model"`, 6000);
  module.rouvert = await etatModule();
  module.journal = await evaluer(`[...document.querySelectorAll("#orchestrateur-journal > li")].map((x) => x.textContent.replace(/\\s+/g, " "))`);
  module.images = await evaluer(`document.querySelectorAll("#orchestrateur-journal img, #orchestrateur-journal b").length`);
  await choisirOutil("enregistre:lointain", `document.getElementById("orchestrateur-libre")?.hidden === false`);
  module.lointain = await etatModule();
  module.annonce = await evaluer(`document.getElementById("orchestrateur-en-ligne").textContent`);
  const accords = () => evaluer(`document.getElementById("orchestrateur-accords-texte")?.value ?? null`);
  module.accordsDepart = await accords();
  await evaluer(`(() => { const t = document.getElementById("orchestrateur-accords-texte"); if (!t) return; t.value = " Lancer les tests. \\n\\n<b>Autre</b>"; document.getElementById("orchestrateur-accords").requestSubmit(); })()`);
  await attendre(400);
  module.accordsRendus = await accords();
  module.accordsServeur = await evaluer(`appel("GET", "/orchestrateur").then((r) => r.accords)`);
  await evaluer(`(() => { const t = document.getElementById("orchestrateur-accords-texte"); if (t) t.value = "saisie en cours"; document.getElementById("orchestrateur-journal").innerHTML = "TÉMOIN"; })()`);
  await clic("#orchestrateur-relire");
  await attendre(400);
  module.accordsSaisie = await accords();
  module.accordsRelu = await evaluer(`document.getElementById("orchestrateur-journal").textContent !== "TÉMOIN"`);
  // O6 : les messages à valider, en lot.
  const messageRange = (id, plus) => ({ id, instant: 1798470000, evenement: "etape", niveau: "prudent", modele: "m", carnet: "PROJETS/alpha/carnets/" + id + ".md", projet: "alpha", titre: "Carnet " + id, conversation: "disparue", texte: "Texte " + id, cause: "Cause <b>" + id + "</b>", statut: "en_attente", note: "", ...plus });
  const ranger = (liste) => fs.writeFileSync(journal.replace("journal.jsonl", "messages.json"), JSON.stringify(liste));
  const aValider = () => evaluer(`(() => { const e = (n) => document.getElementById("orchestrateur-" + n), v = (x) => !!x && x.getBoundingClientRect().height > 0; if (!e("messages-liste")) return null;
    return { lignes: [...e("messages-liste").children].map((x) => ({ texte: x.textContent.replace(/\\s+/g, " ").trim(), coche: x.querySelector("input")?.checked ?? null, champ: x.querySelector("textarea")?.value ?? null })),
      gestes: v(e("gestes")), tous: v(e("tous-ligne")), etat: e("messages-etat").textContent, images: e("messages-liste").querySelectorAll("img, b").length }; })()`);
  const cocher = (n) => clic(`#orchestrateur-messages-liste > li:nth-child(${n}) input`);
  // On attend la réponse, pas une durée : sur une machine chargée, elle peut
  // dépasser toute pause fixe. L'état du module se réécrit à chaque réponse.
  const geste = async (valeur) => { await clic(`#orchestrateur-gestes button[value=${valeur}]`); await attendreQue(evaluer, `!decisionOrchestrateurEnCours`, 15000); };
  const relireModule = async () => {
    await evaluer(`document.getElementById("orchestrateur-etat").textContent = "relecture attendue"`);
    await clic("#orchestrateur-relire");
    await attendreQue(evaluer, `document.getElementById("orchestrateur-etat").textContent !== "relecture attendue"`, 15000);
  };
  module.messagesVides = await aValider();
  // La pastille du menu : le nombre à valider, sur ce qui ouvre le menu et sur l'entrée.
  const pastilles = () => evaluer(`Object.fromEntries([["engrenage", "bouton-configuration"], ["onglet", "onglet-reglages"], ["entree", "bouton-orchestrateur"]].map(([nom, id]) => {
    const b = document.getElementById(id), s = getComputedStyle(b, "::before");
    return [nom, { nombre: s.content.replace(/"/g, ""), nomme: b.getAttribute("aria-label"), visible: b.getBoundingClientRect().height > 0, taille: parseFloat(s.height) || 0 }];
  }))`);
  const relireEnFond = () => evaluer(`relireEtatsEnFond()`);
  module.pastilleZero = await pastilles();
  await evaluer(`appel("POST", "/projets/configuration", { projet: "alpha", niveau: "prudent" })`);
  ranger([messageRange("un", { titre: "<img src=x>" }), messageRange("deux", { note: "Vous avez arrêté cette conversation." }), messageRange("trois"), messageRange("quatre", { statut: "valide" })]);
  await relireEnFond();
  await evaluer(`document.getElementById("menu-configuration").hidden && document.getElementById("bouton-configuration").click()`);
  module.pastilleTrois = await pastilles();
  await evaluer(`document.getElementById("menu-configuration").hidden || document.getElementById("bouton-configuration").click()`);
  await evaluer(`appel("POST", "/orchestration", { active: false })`);
  await relireEnFond();
  module.pastilleEteinte = await pastilles();
  await evaluer(`appel("POST", "/orchestration", { active: true })`);
  await relireModule();
  module.messages = await aValider();
  await geste("envoyer");
  module.messagesSansChoix = await aValider();
  await cocher(2);
  await evaluer(`(() => { const t = document.querySelector("#orchestrateur-messages-liste > li:nth-child(3) textarea"); if (t) t.value = "Réécrit"; })()`);
  await relireModule();
  module.messagesRelus = await aValider();
  // Une relecture de fond partie avant le geste revient après lui : elle ne compte plus.
  // La page relit aussi d'elle-même : toutes les réponses retenues se libèrent
  // ensemble, sinon la seconde faisait perdre la première et la suite attendait sans fin.
  await evaluer(`(() => { const vrai = window.fetch; const libre = new Promise((f) => { window.lacher = f; }); window.fetch = async (u, o) => { const r = await vrai(u, o); if (u === "/sessions") { window.retenue = true; await libre; } return r; }; window.rendreFetch = () => { window.fetch = vrai; }; window.enVol = relireEtatsEnFond(); })()`);
  await attendreQue(evaluer, `!!window.retenue`, 6000);
  await geste("refuser");
  module.messagesRefuse = await aValider();
  await evaluer(`(async () => { rendreFetch(); lacher(); await enVol; })()`);
  module.pastilleRefus = await pastilles();
  await clic("#orchestrateur-tous");
  await evaluer(`(() => { const t = document.querySelector("#orchestrateur-messages-liste > li:nth-child(1) textarea"); if (t) t.value = "  "; })()`);
  await geste("envoyer");
  module.messageVide = { ...(await aValider()), focus: await evaluer(`document.activeElement === document.querySelector("#orchestrateur-messages-liste > li:nth-child(1) textarea")`) };
  await evaluer(`(() => { const t = document.querySelector("#orchestrateur-messages-liste > li:nth-child(1) textarea"); if (t) t.value = t.defaultValue; })()`);
  await evaluer(`(() => { const vrai = window.fetch; window.fetch = (u, o) => { if (o && o.method === "POST") window.lotEnvoye = JSON.parse(o.body); return vrai(u, o); }; window.rendreFetch = () => { window.fetch = vrai; }; })()`);
  await geste("envoyer");
  await evaluer(`rendreFetch()`);
  module.lotEnvoye = await evaluer(`window.lotEnvoye || null`);
  module.messagesFinis = await aValider();
  module.pastilleFinie = await pastilles();
  module.journalTranche = await evaluer(`[...document.querySelectorAll("#orchestrateur-journal > li")].slice(0, 3).map((x) => x.textContent.replace(/\\s+/g, " "))`);
  module.bulle = await evaluer(`(() => { const d = document.createElement("div"); d.innerHTML = rendreTour({ id: "t", instruction: "TOUT LE TEXTE REMIS", agent: "batisseur", termine: true, reponse: "ok", reveil: { orchestrateur: { id: "x", texte: "Reprends <img src=x>", cause: "Étape faite", evenement: "etape", niveau: "prudent", corrige: false } } }, 0, "batisseur"); const b = d.querySelector(".bulle-reveil"); return b && { nom: b.getAttribute("aria-label"), texte: b.textContent, images: b.querySelectorAll("img").length }; })()`);
  ranger([messageRange("un"), messageRange("deux")]);
  await relireModule();
  await ecran(390, 844, true);
  module.pastilleTelephone = await pastilles();
  module.telephoneMessages = await evaluer(`[...document.querySelectorAll("#orchestrateur-messages .case-message, #orchestrateur-messages button, #orchestrateur-messages textarea")].map((x) => x.getBoundingClientRect().height)`);
  module.deborde = await evaluer(`document.documentElement.scrollWidth > innerWidth`);
  module.telephone = await evaluer(`[...document.querySelectorAll("#orchestrateur select, #orchestrateur input:not([type=checkbox]), #orchestrateur .case-message, #orchestrateur button")].map((x) => x.getBoundingClientRect().height).filter(Boolean)`);
  await evaluer(`idSessionCourante = null`);
  await clic("#orchestrateur-file button");
  await attendre(400);
  module.ouverteAuTelephone = await evaluer(`({ session: idSessionCourante, module: document.getElementById("orchestrateur").getBoundingClientRect().height > 0 })`);
  await ecran(1280, 800, false);
  await evaluer(`fermerTiroir()`);
  await evaluer(`appel("POST", "/orchestrateur", { outil: "" }).catch(() => {})`);
  await evaluer(`appel("POST", "/projets/configuration", { projet: "alpha", niveau: "non_suivi" }).catch(() => {})`);
  emettre({ scenario: "module-orchestrateur", ...module });
  await clic("button[data-regler-projet]");
  await equipeAffichee();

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
