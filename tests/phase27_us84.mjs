// US-84 (phase 27) : le fil en bulles, mesuré dans Chromium.
// Usage : node tests/phase27_us84.mjs <url avec jeton> <id session> <largeur>
import { attendre, emettre, ouvrirNavigateur } from "./chromium.mjs";

const [url, idSession, largeur] = process.argv.slice(2);
const n = await ouvrirNavigateur();
try {
  await n.s("Emulation.setDeviceMetricsOverride", { width: +largeur, height: 900, deviceScaleFactor: 1, mobile: +largeur < 600 });
  await n.s("Page.navigate", { url });
  await attendre(1500);
  await n.evaluer(`(() => { const s = document.getElementById("selecteur-sessions"); s.value = ${JSON.stringify(idSession)}; s.dispatchEvent(new Event("change")); })()`);
  await attendre(1500);
  emettre({ scenario: `${largeur}`, ...(await n.evaluer(`(() => {
    const tache = document.getElementById("tache").getBoundingClientRect();
    const r = (e) => { const b = e.getBoundingClientRect(); return { g: Math.round(b.left), d: Math.round(b.right), h: Math.round(b.top) }; };
    const vous = [...document.querySelectorAll("#tache .bulle-vous")];
    const agent = [...document.querySelectorAll("#tache .bulle-agent")];
    return {
      fil: { g: Math.round(tache.left), d: Math.round(tache.right) },
      vous: vous.map((e) => ({ ...r(e), texte: e.querySelector(".bulle-texte").textContent, qui: e.querySelector(".qui").textContent })),
      agent: agent.map((e) => ({ ...r(e), qui: e.querySelector(".panel-head").textContent, texte: e.querySelector(".panel-body").textContent })),
      largeurPage: document.documentElement.scrollWidth,
    };
  })()`)) });
} finally {
  n.fermer();
}
