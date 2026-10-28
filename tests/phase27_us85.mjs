// US-85 (phase 27) : plus de menu des conversations ; les conversations d'un
// projet se dépliant sous lui dans le panneau. Usage : node tests/phase27_us85.mjs <url> <id à ouvrir>
import { attendre, emettre, ouvrirNavigateur } from "./chromium.mjs";

const [url, idAOuvrir] = process.argv.slice(2);
const ETAT = `(() => ({
  menu: !!document.getElementById("selecteur-sessions"),
  etiquette: document.getElementById("projet-courant").textContent,
  visible: !document.getElementById("projet-courant").hidden,
  courante: idSessionCourante,
  depliees: [...document.querySelectorAll("#liste-chantiers-gauche .sous-conversations button[data-ouvrir-session]")]
    .map((b) => ({ id: b.dataset.ouvrirSession, nom: b.textContent, courant: b.getAttribute("aria-current") === "true" })),
}))()`;
const n = await ouvrirNavigateur();
try {
  await n.s("Emulation.setDeviceMetricsOverride", { width: 1280, height: 800, deviceScaleFactor: 1, mobile: false });
  await n.s("Page.navigate", { url });
  await attendre(2000);
  emettre({ scenario: "ouverture", ...(await n.evaluer(ETAT)) });
  await n.evaluer(`document.querySelector('#liste-chantiers-gauche .sous-conversations button[data-ouvrir-session="${idAOuvrir}"]').click()`);
  await attendre(1200);
  emettre({ scenario: "ouverte", ...(await n.evaluer(ETAT)) });
} finally {
  n.fermer();
}
