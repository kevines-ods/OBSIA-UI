// Les couleurs (2026-12-10) : Bleu, OBSIA (le vert du logo), Violet, à côté du
// clair et du sombre. Choisie dans Apparence, la couleur se pose sur la racine,
// se garde sur l'appareil, et la barre système prend le fond affiché.
// Usage : node tests/couleurs.mjs <url>
import { attendre, emettre, ouvrirNavigateur } from "./chromium.mjs";

const [url] = process.argv.slice(2);
const MESURE = `(() => {
  const s = getComputedStyle(document.documentElement);
  return {
    couleur: document.documentElement.getAttribute("data-couleur"),
    accent: s.getPropertyValue("--accent").trim().toUpperCase(),
    // Le nom OBSIA prend la couleur (2026-12-10) : sa teinte calculée, en #RRGGBB.
    titre: (() => { const m = getComputedStyle(document.getElementById("titre-app")).color.match(/\\d+/g).slice(0, 3);
      return "#" + m.map((x) => Number(x).toString(16).padStart(2, "0")).join("").toUpperCase(); })(),
    fond: s.getPropertyValue("--bg").trim().toUpperCase(),
    meta: (document.querySelector('meta[name="theme-color"]').getAttribute("content") || "").toUpperCase(),
    garde: localStorage.getItem("obsia.couleur"),
    presse: [...document.querySelectorAll("#menu-apparence [data-couleur]")].filter((b) => b.getAttribute("aria-pressed") === "true").map((b) => b.dataset.couleur),
    boutons: [...document.querySelectorAll("#menu-apparence [data-couleur]")].map((b) => b.textContent.trim()),
  };
})()`;
const ouvrir = `(() => { document.getElementById("bouton-configuration").click(); document.getElementById("bouton-apparence").click(); })()`;
const choisir = (c) => `document.querySelector('#menu-apparence [data-couleur="${c}"]').click()`;
const n = await ouvrirNavigateur();
try {
  await n.s("Emulation.setDeviceMetricsOverride", { width: 1280, height: 800, deviceScaleFactor: 1, mobile: false });
  await n.s("Emulation.setEmulatedMedia", { features: [{ name: "prefers-color-scheme", value: "dark" }] });
  await n.s("Page.navigate", { url });
  await attendre(1800);
  await n.evaluer(`localStorage.removeItem("obsia.couleur"); localStorage.removeItem("obsia.theme")`);
  await n.s("Page.navigate", { url });
  await attendre(1800);
  await n.evaluer(ouvrir);
  await attendre(300);
  emettre({ scenario: "depart", ...(await n.evaluer(MESURE)) });
  for (const c of ["noir", "orange", "rouge", "obsia", "violet"]) {
    await n.evaluer(choisir(c));
    await attendre(200);
    emettre({ scenario: `${c}-sombre`, ...(await n.evaluer(MESURE)) });
  }
  // Gardée au rechargement.
  await n.s("Page.navigate", { url });
  await attendre(1800);
  await n.evaluer(ouvrir);
  await attendre(300);
  emettre({ scenario: "violet-recharge", ...(await n.evaluer(MESURE)) });
  // Clair choisi : la palette claire de la couleur.
  await n.evaluer(`document.querySelector('#menu-apparence [data-theme="clair"]').click()`);
  await attendre(200);
  emettre({ scenario: "violet-clair", ...(await n.evaluer(MESURE)) });
  await n.evaluer(choisir("obsia"));
  await attendre(200);
  emettre({ scenario: "obsia-clair", ...(await n.evaluer(MESURE)) });
  // Auto, appareil en clair : la palette claire aussi.
  await n.evaluer(`document.querySelector('#menu-apparence [data-theme="auto"]').click()`);
  await n.s("Emulation.setEmulatedMedia", { features: [{ name: "prefers-color-scheme", value: "light" }] });
  await attendre(300);
  emettre({ scenario: "obsia-auto-clair", ...(await n.evaluer(MESURE)) });
  // Bleu : retour à l'origine, rien de gardé.
  await n.s("Emulation.setEmulatedMedia", { features: [{ name: "prefers-color-scheme", value: "dark" }] });
  await n.evaluer(choisir("bleu"));
  await attendre(200);
  emettre({ scenario: "bleu", ...(await n.evaluer(MESURE)) });
} finally {
  n.fermer();
}
