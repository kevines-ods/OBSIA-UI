// Les mesures au doigt (DESIGN §1 bis, étape 2, 2026-12-09) : sous un pointeur
// grossier, aucune cible visible sous 44 px, aucun champ sous 16 px, et un
// contrôle libellé montre son cadre (trait franc) dès le repos. À la souris,
// rien de cela ne s'impose.
// Usage : node tests/mesures_doigt.mjs <url>
import { attendre, emettre, ouvrirNavigateur } from "./chromium.mjs";

const [url] = process.argv.slice(2);
const MESURE = `(() => {
  const vu = (e) => { const r = e.getBoundingClientRect(); return r.width > 0 && r.height > 0 && getComputedStyle(e).visibility !== "hidden"; };
  const nom = (e) => e.id || e.getAttribute("aria-label") || e.textContent.trim().slice(0, 24) || e.tagName;
  const touchables = [...document.querySelectorAll("button, summary, select, input:not([type=checkbox]):not([type=radio]), textarea")].filter(vu);
  return {
    grossier: matchMedia("(pointer: coarse)").matches,
    petites: touchables.map((e) => [nom(e), Math.round(e.getBoundingClientRect().width), Math.round(e.getBoundingClientRect().height)])
      .filter(([, w, h]) => w < 44 || h < 44),
    champs: [...document.querySelectorAll("select, input, textarea")].filter(vu)
      .filter((e) => parseFloat(getComputedStyle(e).fontSize) < 16).map(nom),
    cadreEnvoyerPlus: getComputedStyle(document.getElementById("bouton-options")).borderTopColor,
    largeurPage: document.documentElement.scrollWidth,
    // Un volet garde son marqueur ▶ : un « summary » qui passe en flex le perd.
    marqueur: (() => { const d = document.createElement("details"); d.innerHTML = "<summary>volet</summary>";
      document.body.append(d); const sm = d.firstChild; const r = { affichage: getComputedStyle(sm).display,
      hauteur: Math.round(sm.getBoundingClientRect().height) }; d.remove(); return r; })(),
  };
})()`;
const n = await ouvrirNavigateur();
try {
  for (const [nom, doigt] of [["doigt", true], ["souris", false]]) {
    await n.s("Emulation.setDeviceMetricsOverride", { width: 390, height: 844, deviceScaleFactor: 1, mobile: true });
    await n.s("Emulation.setTouchEmulationEnabled", { enabled: doigt, ...(doigt ? { maxTouchPoints: 5 } : {}) });
    // Le trait mesuré est celui du thème sombre : depuis le thème clair
    // (2026-12-09), la page suit l'appareil, et un Chromium sans écran ne dit
    // pas toujours la même préférence. On la fixe.
    await n.s("Emulation.setEmulatedMedia", { features: [{ name: "prefers-color-scheme", value: "dark" }] });
    await n.s("Page.navigate", { url });
    await attendre(1800);
    await n.evaluer(`fermerTiroir()`);
    await attendre(300);
    emettre({ scenario: `${nom}:fil`, ...(await n.evaluer(MESURE)) });
    if (!doigt) continue;
    for (const ecran of ["agents", "fournisseurs", "voix-reglages", "contexte"]) {
      await n.evaluer(`fermerTiroir(); basculerModule(${JSON.stringify(ecran)})`);
      await attendre(800);
      emettre({ scenario: `${nom}:${ecran}`, ...(await n.evaluer(MESURE)) });
    }
    await n.evaluer(`fermerTiroir(); document.getElementById("onglet-conversations").click()`);
    await attendre(500);
    emettre({ scenario: `${nom}:conversations`, ...(await n.evaluer(MESURE)) });
  }
} finally {
  n.fermer();
}
