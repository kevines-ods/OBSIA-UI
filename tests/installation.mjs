// L'application s'installe (DESIGN §1 bis, étape 4, 2026-12-09) : le navigateur
// lit le manifeste sans erreur ; sans jeton, la page le dit et propose
// d'appairer l'appareil ; un lien collé n'y laisse que son jeton.
// Usage : node tests/installation.mjs <base sans jeton> <jeton>
import { attendre, emettre, ouvrirNavigateur } from "./chromium.mjs";

const [base, jeton] = process.argv.slice(2);
const MESURE = `(() => ({
  panneau: !document.getElementById("sans-jeton").hidden,
  aide: document.getElementById("aide-appairage").hidden ? null : document.getElementById("aide-appairage").textContent.trim(),
  stocke: localStorage.getItem("obsia_ui_token"),
  adresse: location.pathname + location.search,
  refus: getComputedStyle(document.getElementById("refus")).display !== "none" ? document.getElementById("refus").textContent.trim() : null,
  manifeste: document.querySelector('link[rel="manifest"]')?.getAttribute("href"),
  pomme: document.querySelector('link[rel="apple-touch-icon"]')?.getAttribute("href"),
}))()`;
const coller = (texte) => `(() => { document.getElementById("lien-appairage").value = ${JSON.stringify(texte)};
  document.getElementById("form-appairage").requestSubmit(); })()`;
const n = await ouvrirNavigateur();
try {
  await n.s("Emulation.setDeviceMetricsOverride", { width: 390, height: 844, deviceScaleFactor: 1, mobile: true });
  // Un appareil neuf : aucun jeton rangé.
  await n.s("Page.navigate", { url: base + "/" });
  await attendre(800);
  await n.evaluer(`localStorage.clear()`);
  await n.s("Page.navigate", { url: base + "/" });
  await attendre(1800);
  const app = await n.s("Page.getAppManifest", {});
  let installable = null;
  try { installable = (await n.s("Page.getInstallabilityErrors", {})).installabilityErrors; } catch { installable = "indisponible"; }
  emettre({ scenario: "neuf", erreursManifeste: app.errors, urlManifeste: app.url, installable, ...(await n.evaluer(MESURE)) });
  await n.evaluer(coller("bonjour"));
  await attendre(300);
  emettre({ scenario: "texte-sans-jeton", ...(await n.evaluer(MESURE)) });
  // Le lien d'une autre adresse : la page n'en garde que le jeton et recharge sa racine.
  await n.evaluer(coller(`http://ailleurs.example:9/?token=${jeton}`));
  await attendre(2200);
  emettre({ scenario: "lien-colle", ...(await n.evaluer(MESURE)) });
} finally {
  n.fermer();
}
