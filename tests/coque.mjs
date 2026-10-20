// La coque grand écran, adaptée au téléphone (phase 18, tranche F), mesurée
// dans un vrai Chromium à 2560, 1920, 1280 et 390 px. Ne juge rien : une ligne
// JSON par état, `test_tranche_18f.py` compare.
//
// Usage : node tests/coque.mjs <url avec jeton>

import { attendre, emettre, ouvrirNavigateur } from "./chromium.mjs";

const url = process.argv[2];
if (!url) {
  console.error("usage : node tests/coque.mjs <url>");
  process.exit(2);
}

const ETAT = `(() => {
  const r = (id) => { const e = document.getElementById(id); if (!e) return null;
    const b = e.getBoundingClientRect(); const vu = b.width > 0 && b.height > 0 && getComputedStyle(e).visibility !== "hidden" && getComputedStyle(e).display !== "none";
    return { g: Math.round(b.left), d: Math.round(b.right), h: Math.round(b.top), b: Math.round(b.bottom), l: Math.round(b.width), vu }; };
  const main = document.querySelector("main").getBoundingClientRect();
  return {
    vue: innerWidth,
    largeurPage: document.documentElement.scrollWidth,
    main: { g: Math.round(main.left), d: Math.round(main.right) },
    gauche: r("panneau-gauche"), droite: r("tiroirs"), fil: r("tache"), saisie: r("instruction"),
    mcp: r("mcp"), fichiers: r("fichiers"), menu: r("bouton-conversations"),
    sessions: [...document.querySelectorAll("#liste-sessions [data-ouvrir-session]")].map((b) => b.dataset.ouvrirSession),
    chantiersGauche: document.querySelectorAll("#liste-chantiers-gauche [data-chantier]").length,
    courante: document.getElementById("selecteur-sessions").value,
    nouvelleOuverte: getComputedStyle(document.getElementById("nouvelle-session")).display !== "none",
    focus: document.activeElement ? document.activeElement.id : "",
    lignesBarre: (() => {
      const centres = [...document.querySelector(".topbar-actions").children].filter((e) => e.getBoundingClientRect().height > 0)
        .map((e) => { const b = e.getBoundingClientRect(); return b.top + b.height / 2; }).sort((x, y) => x - y);
      return centres.filter((c, i) => i === 0 || c - centres[i - 1] > 12).length;
    })(),
  };
})()`;

let navigateur;
async function main() {
  navigateur = await ouvrirNavigateur();
  const { s, evaluer } = navigateur;
  const touche = async (key, code, keyCode) => {
    const texte = key === "Enter" ? { text: "\r", unmodifiedText: "\r" } : {};
    await s("Input.dispatchKeyEvent", { type: "keyDown", key, code, windowsVirtualKeyCode: keyCode, ...texte });
    await s("Input.dispatchKeyEvent", { type: "keyUp", key, code, windowsVirtualKeyCode: keyCode });
    await attendre(200);
  };
  const ouvrir = async (largeur, hauteur, mobile) => {
    await s("Emulation.setDeviceMetricsOverride", { width: largeur, height: hauteur, deviceScaleFactor: mobile ? 2 : 1, mobile });
    await s("Page.navigate", { url });
    await attendre(1500);
  };

  for (const largeur of [2560, 1920, 1280]) {
    await ouvrir(largeur, 1300, false);
    await evaluer(`localStorage.removeItem("obsia_ui_panneaux")`);
    await ouvrir(largeur, 1300, false);
    await evaluer(`document.getElementById("bouton-mcp").click()`);
    await attendre(500);
    await evaluer(`document.getElementById("bouton-fichiers").click()`);
    await attendre(800);
    emettre({ scenario: `${largeur}:ouverture`, ...(await evaluer(ETAT)) });
  }

  // À 2560 : ouvrir une conversation depuis la liste, le « + », replier, recharger.
  await ouvrir(2560, 1300, false);
  const ids = await evaluer(`[...document.querySelectorAll("#liste-sessions [data-ouvrir-session]")].map((b) => b.dataset.ouvrirSession)`);
  await evaluer(`document.querySelector('#liste-sessions [data-ouvrir-session="${ids[ids.length - 1]}"]').click()`);
  await attendre(600);
  emettre({ scenario: "2560:conversation-ouverte", visee: ids[ids.length - 1], ...(await evaluer(ETAT)) });
  // Renommer puis supprimer, depuis le panneau, une conversation qui n'est pas
  // la courante.
  const autre = ids[0];
  await evaluer(`window.prompt = () => "Renommée depuis le panneau"; document.querySelector('#liste-sessions [data-renommer-session="${autre}"]').click()`);
  await attendre(600);
  emettre({ scenario: "2560:renommee-panneau", autre, noms: await evaluer(`[...document.querySelectorAll("#liste-sessions [data-ouvrir-session]")].map((b) => b.textContent)`), ...(await evaluer(ETAT)) });
  await evaluer(`window.confirm = () => true; document.querySelector('#liste-sessions [data-supprimer-session="${autre}"]').click()`);
  await attendre(800);
  emettre({ scenario: "2560:supprimee-panneau", autre, ...(await evaluer(ETAT)) });
  await evaluer(`document.getElementById("bouton-plus-session").click()`);
  await attendre(600);
  emettre({ scenario: "2560:plus", ...(await evaluer(ETAT)) });
  await evaluer(`document.getElementById("replier-gauche").focus()`);
  await touche("Enter", "Enter", 13);
  emettre({ scenario: "2560:gauche-repliee", ...(await evaluer(ETAT)) });
  await ouvrir(2560, 1300, false);
  emettre({ scenario: "2560:apres-rechargement", ...(await evaluer(ETAT)) });
  await evaluer(`document.getElementById("replier-gauche").click()`);
  await attendre(300);
  emettre({ scenario: "2560:gauche-rouverte", ...(await evaluer(ETAT)) });
  await evaluer(`document.getElementById("bouton-mcp").click()`);
  await attendre(500);
  await evaluer(`document.getElementById("replier-droite").click()`);
  await attendre(300);
  emettre({ scenario: "2560:droite-repliee", ...(await evaluer(ETAT)) });
  await evaluer(`document.getElementById("replier-droite").click()`);
  await attendre(300);
  await evaluer(`document.getElementById("mode-simple").click()`);
  await attendre(400);
  emettre({ scenario: "2560:mode-simple", ...(await evaluer(ETAT)) });
  await evaluer(`document.getElementById("mode-complet").click()`);
  await attendre(300);

  // Téléphone.
  await evaluer(`localStorage.removeItem("obsia_ui_panneaux")`);
  await ouvrir(390, 844, true);
  emettre({ scenario: "390:ouverture", ...(await evaluer(ETAT)) });
  await evaluer(`document.getElementById("bouton-conversations").click()`);
  await attendre(400);
  emettre({ scenario: "390:tiroir-ouvert", ...(await evaluer(ETAT)) });
  await touche("Escape", "Escape", 27);
  emettre({ scenario: "390:tiroir-echap", ...(await evaluer(ETAT)) });
  await evaluer(`document.getElementById("bouton-conversations").click()`);
  await attendre(400);
  await evaluer(`document.getElementById("zone-fil").dispatchEvent(new MouseEvent("click", { bubbles: true }))`);
  await attendre(300);
  emettre({ scenario: "390:tiroir-clic-ailleurs", ...(await evaluer(ETAT)) });
}

main()
  .catch((e) => { console.error(e.message); process.exitCode = 1; })
  .finally(() => navigateur?.fermer());
