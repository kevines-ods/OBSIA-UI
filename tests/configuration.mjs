// Le sous-menu « Configuration », dans un vrai Chromium (phase 18, tranche C).
// Ne juge rien : une ligne JSON par état observé, `test_sous_menu_configuration.py` compare.
//
// Les gestes clavier passent par `Input.dispatchKeyEvent` — de vraies touches,
// pas des événements fabriqués dans la page — pour que la navigation au clavier
// soit éprouvée comme une personne sans souris la ferait.
//
// Usage : node tests/configuration.mjs <url avec jeton>

import { attendre, emettre, ouvrirNavigateur } from "./chromium.mjs";

const url = process.argv[2];
if (!url) {
  console.error("usage : node tests/configuration.mjs <url>");
  process.exit(2);
}

const ETAT = `(() => {
  const vu = (id) => { const e = document.getElementById(id); if (!e) return false;
    const r = e.getBoundingClientRect(); return r.width > 0 && r.height > 0 && getComputedStyle(e).visibility !== "hidden"; };
  const barre = document.querySelector(".topbar-actions");
  const directs = [...barre.children].filter((e) => getComputedStyle(e).display !== "none")
    .map((e) => e.id || (e.querySelector("button") || {}).id || "");
  // Une ligne = un groupe d'éléments dont les centres sont à moins de 12 px :
  // compter les hauts ferait une ligne de plus par différence de hauteur.
  const centres = [...barre.children].filter((e) => e.getBoundingClientRect().height > 0)
    .map((e) => { const r = e.getBoundingClientRect(); return r.top + r.height / 2; }).sort((a, b) => a - b);
  const lignesVues = centres.filter((c, i) => i === 0 || c - centres[i - 1] > 12).length;
  const bouton = document.getElementById("bouton-configuration");
  return {
    directs,
    lignes: lignesVues,
    menuOuvert: vu("menu-configuration"),
    ongletReglages: vu("onglet-reglages"),
    expanded: bouton ? bouton.getAttribute("aria-expanded") : null,
    entrees: ["bouton-contexte", "bouton-mcp", "bouton-equipes", "bouton-agents", "bouton-sous-agents", "bouton-appairer", "bouton-fournisseurs", "bouton-fichiers", "bouton-apparence"].filter(vu),
    idsFichiers: document.querySelectorAll("#bouton-fichiers").length,
    focus: document.activeElement ? document.activeElement.id : "",
    panneaux: ["mcp", "equipes", "appairage", "fichiers"].filter((id) => getComputedStyle(document.getElementById(id)).display !== "none"),
    coche: [...document.querySelectorAll("#menu-configuration [aria-pressed='true']")].map((e) => e.id),
    // Les rôles de menu (menu, menuitem…) sont exclus ; les « group » des deux
    // sections (2026-12-09) ne changent pas le motif disclosure.
    roles: [...document.querySelectorAll("#menu-configuration [role]")].map((e) => e.getAttribute("role")).filter((r) => r !== "group"),
    // L'ordre du menu (DESIGN §1 bis, étape 3) : boutons par identifiant,
    // intertitres par leur texte précédé de « § ».
    ordre: [...document.getElementById("menu-configuration").querySelectorAll("button, .intertitre-menu")]
      .map((e) => e.tagName === "BUTTON" ? e.id : "§" + e.textContent.trim()),
    // Chaque groupe est un « group » nommé par son intertitre (relecture
    // 2026-12-09) : le lecteur d'écran annonce le groupe en y entrant.
    groupes: [...document.querySelectorAll("#menu-configuration .groupe-menu")].map((g) => ({
      role: g.getAttribute("role"),
      nom: (document.getElementById(g.getAttribute("aria-labelledby")) || {}).textContent,
      entrees: g.querySelectorAll("button").length })),
    intertitresBoutons: [...document.querySelectorAll("#menu-configuration .intertitre-menu")].filter((e) => e.matches("button, [tabindex]")).length,
  };
})()`;

let navigateur;
async function main() {
  navigateur = await ouvrirNavigateur();
  const { s, evaluer } = navigateur;
  const touche = async (key, code, keyCode) => {
    // Entrée porte son caractère : c'est lui qui active un bouton, comme au clavier.
    const texte = key === "Enter" ? { text: "\r", unmodifiedText: "\r" } : {};
    await s("Input.dispatchKeyEvent", { type: "keyDown", key, code, windowsVirtualKeyCode: keyCode, ...texte });
    await s("Input.dispatchKeyEvent", { type: "keyUp", key, code, windowsVirtualKeyCode: keyCode });
    await attendre(150);
  };
  for (const [nom, largeur, hauteur, mobile] of [["telephone", 390, 844, true], ["bureau", 1280, 800, false]]) {
    await s("Emulation.setDeviceMetricsOverride", { width: largeur, height: hauteur, deviceScaleFactor: mobile ? 2 : 1, mobile });
    await s("Page.navigate", { url });
    await attendre(1500);
    // On part d'un tiroir vide : sans session, la page ouvre les chantiers.
    // L'en-tête (titre + ✕) reste : ce n'est pas un module.
    await evaluer(`[...document.getElementById("tiroirs").children].filter((p) => !p.classList.contains("tiroir-tete")).forEach((p) => { p.style.display = "none"; })`);
    await attendre(200);
    // DESIGN §1 bis (2026-12-08) : au téléphone, l'engrenage est caché et
    // l'onglet Réglages de la barre du bas ouvre la même liste.
    const ouvreur = nom === "telephone" ? "onglet-reglages" : "bouton-configuration";
    const releve = async (scenario) => emettre({ scenario: `${nom}:${scenario}`, ...(await evaluer(ETAT)) });
    // Sur téléphone le tiroir est un calque plein écran : tant qu'un module y est
    // affiché, la barre du haut est recouverte et sort du parcours clavier
    // (`inert`, tranche « tiroir inert »). Une personne referme le tiroir avant
    // de revenir à la barre ; les scénarios qui reprennent la barre au clavier
    // après avoir ouvert un module rejouent ce geste. Au-delà de 900 px le
    // tiroir est une colonne : rien n'est recouvert, rien à refermer.
    const refermerLeTiroir = async () => {
      if (nom !== "telephone") return;
      await evaluer(`[...document.getElementById("tiroirs").children].filter((p) => !p.classList.contains("tiroir-tete")).forEach((p) => { p.style.display = "none"; })`);
      await attendre(250);
    };

    await releve("ouverture");
    await evaluer(`document.getElementById("${ouvreur}").click()`);
    await attendre(200);
    await releve("menu-ouvert");
    await evaluer(`document.getElementById("bouton-mcp").click()`);
    await attendre(600);
    await releve("mcp-choisi");
    await evaluer(`document.getElementById("${ouvreur}").click()`);
    await attendre(200);
    await releve("menu-rouvert");
    await refermerLeTiroir();
    await touche("Escape", "Escape", 27);
    await releve("echap");
    await evaluer(`document.getElementById("${ouvreur}").click()`);
    await attendre(200);
    await evaluer(`document.getElementById("zone-fil").dispatchEvent(new MouseEvent("click", { bubbles: true }))`);
    await attendre(200);
    await releve("clic-ailleurs");
    // Au clavier seul : le focus sur le bouton, Entrée ouvre, ↓ descend, Entrée choisit.
    await evaluer(`document.getElementById("${ouvreur}").focus()`);
    await touche("Enter", "Enter", 13);
    await releve("clavier-ouvert");
    await touche("ArrowDown", "ArrowDown", 40);
    await releve("clavier-descend");
    // Franchir l'intertitre : ↑ depuis Fournisseurs, première entrée de
    // « Réglés une fois », mène à la dernière de « Pendant le travail » ; ↓ y revient.
    await evaluer(`document.getElementById("bouton-fournisseurs").focus()`);
    await touche("ArrowUp", "ArrowUp", 38);
    await releve("clavier-franchit-haut");
    await touche("ArrowDown", "ArrowDown", 40);
    await releve("clavier-franchit-bas");
    await evaluer(`document.getElementById("bouton-contexte").focus()`);
    await touche("ArrowDown", "ArrowDown", 40);
    // Contexte est en tête depuis la phase 19 : un ↓ de plus mène à Équipes,
    // l'entrée que ce scénario choisit depuis toujours.
    await touche("ArrowDown", "ArrowDown", 40);
    await touche("Enter", "Enter", 13);
    await attendre(500);
    await releve("clavier-choisi");
    await refermerLeTiroir();
    // Tab quitte la liste : elle se referme.
    await evaluer(`document.getElementById("${ouvreur}").focus()`);
    await touche("Enter", "Enter", 13);
    // Une tabulation par entrée (huit depuis la phase 27 : Fichiers ajoutée, US-79),
    // plus celle qui sort.
    const nbEntrees = await evaluer(`document.querySelectorAll("#menu-configuration button").length`);
    for (let i = 0; i < nbEntrees + 1; i += 1) await touche("Tab", "Tab", 9);
    await releve("tab-sort");
    // Appairer, depuis la liste.
    await evaluer(`document.getElementById("${ouvreur}").click()`);
    await attendre(200);
    await evaluer(`document.getElementById("bouton-appairer").click()`);
    await attendre(800);
    await releve("appairer-choisi");
    // Fichiers, depuis la liste (US-79) : le chemin livré, pas un clic par id
    // menu fermé. Puis rouvert, l'entrée est cochée.
    await evaluer(`document.getElementById("${ouvreur}").click()`);
    await attendre(200);
    await evaluer(`document.querySelector("#menu-configuration #bouton-fichiers").click()`);
    await attendre(800);
    await releve("fichiers-choisi");
    await evaluer(`document.getElementById("${ouvreur}").click()`);
    await attendre(200);
    await releve("fichiers-coche");
    await evaluer(`document.getElementById("${ouvreur}").click()`);
  }
}

main()
  .catch((e) => { console.error(e.message); process.exitCode = 1; })
  .finally(() => navigateur?.fermer());
