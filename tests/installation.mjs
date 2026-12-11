// L'application s'installe (DESIGN §1 bis, étape 4, 2026-12-09) : le navigateur
// lit le manifeste sans erreur ; sans jeton, la page le dit et propose
// d'appairer l'appareil ; d'un collage, elle ne range que le jeton, et seulement
// une fois le serveur d'accord ; un jeton rangé que le serveur refuse est oublié
// et l'appairage redemandé (relecture 2026-12-09).
// Usage : node tests/installation.mjs <base sans jeton> <jeton>
import { attendre, emettre, ouvrirNavigateur } from "./chromium.mjs";

const [base, jeton] = process.argv.slice(2);
const MESURE = `(() => {
  const champ = document.getElementById("lien-appairage");
  const r = (id) => document.getElementById(id).getBoundingClientRect();
  return {
    panneau: !document.getElementById("sans-jeton").hidden,
    // Sans appairage, ni saisie ni barre d'état (2026-12-10).
    saisieVue: ["zone-saisie", "barre-etat"].filter((id) => getComputedStyle(document.getElementById(id)).display !== "none"),
    // L'icône d'OBSIA en tête de la page d'appairage (2026-12-10), chargée sans jeton.
    logo: (() => { const i = document.querySelector("#sans-jeton .logo-accueil"); if (!i) return null;
      const b = i.getBoundingClientRect(); return { charge: i.complete && i.naturalWidth > 0, taille: [Math.round(b.width), Math.round(b.height)] }; })(),
    raison: document.getElementById("raison-appairage").hidden ? null : document.getElementById("raison-appairage").textContent.trim(),
    aide: document.getElementById("aide-appairage").textContent.trim() || null,
    invalide: champ.getAttribute("aria-invalid"),
    focus: document.activeElement ? document.activeElement.id : null,
    stocke: localStorage.getItem("obsia_ui_token"),
    adresse: location.pathname + location.search,
    refus: getComputedStyle(document.getElementById("refus")).display !== "none" ? document.getElementById("refus").textContent.trim() : null,
    manifeste: document.querySelector('link[rel="manifest"]')?.getAttribute("href"),
    pomme: document.querySelector('link[rel="apple-touch-icon"]')?.getAttribute("href"),
    doigt: { champ: [Math.round(r("lien-appairage").height), parseFloat(getComputedStyle(champ).fontSize)],
             bouton: Math.round(r("bouton-appairer-ici").height) },
  };
})()`;
const coller = (texte) => `(() => { document.getElementById("lien-appairage").value = ${JSON.stringify(texte)};
  document.getElementById("form-appairage").requestSubmit(); })()`;
const n = await ouvrirNavigateur();
const recharger = async () => { await n.s("Page.navigate", { url: base + "/" }); await attendre(1800); };
try {
  await n.s("Emulation.setDeviceMetricsOverride", { width: 390, height: 844, deviceScaleFactor: 1, mobile: true });
  await n.s("Emulation.setTouchEmulationEnabled", { enabled: true, maxTouchPoints: 5 });
  // Un appareil neuf : aucun jeton rangé.
  await n.s("Page.navigate", { url: base + "/" });
  await attendre(800);
  await n.evaluer(`localStorage.clear()`);
  await recharger();
  const app = await n.s("Page.getAppManifest", {});
  let installable = null;
  try { installable = (await n.s("Page.getInstallabilityErrors", {})).installabilityErrors; } catch { installable = "indisponible"; }
  emettre({ scenario: "neuf", erreursManifeste: app.errors, urlManifeste: app.url, installable, ...(await n.evaluer(MESURE)) });
  // Un mot ordinaire, puis un jeton tronqué (sélection incomplète au doigt) :
  // le serveur les refuse, rien n'est rangé.
  for (const [nom, texte] of [["mot", "bonjours"], ["tronque", jeton.slice(0, 20)], ["sans-jeton", "Bonjour à tous"]]) {
    await n.evaluer(coller(texte));
    await attendre(500);
    emettre({ scenario: nom, ...(await n.evaluer(MESURE)) });
  }
  // Le lien d'une autre adresse : la page n'en garde que le jeton et recharge sa racine.
  await n.evaluer(coller(`http://ailleurs.example:9/?token=${jeton}`));
  await attendre(2200);
  emettre({ scenario: "lien-colle", ...(await n.evaluer(MESURE)) });
  // Le module Appairer offre de copier le lien en entier.
  await n.evaluer(`document.getElementById("onglet-reglages").click()`);
  await attendre(300);
  await n.evaluer(`document.getElementById("bouton-appairer").click()`);
  await attendre(800);
  // Un vrai toucher (geste de l'utilisateur), et le presse-papiers permis :
  // sans cela, Chromium refuse toute copie. Un refus de la permission fait
  // échouer le test ici, avec sa raison, plutôt que plus loin sans elle.
  await n.s("Browser.grantPermissions", { permissions: ["clipboardReadWrite", "clipboardSanitizedWrite"], origin: base });
  const centre = await n.evaluer(`(() => { const b = document.getElementById("bouton-copier-lien"); b.scrollIntoView({ block: "center" });
    const r = b.getBoundingClientRect(); return [r.left + r.width / 2, r.top + r.height / 2]; })()`);
  await n.s("Input.dispatchTouchEvent", { type: "touchStart", touchPoints: [{ x: centre[0], y: centre[1] }] });
  await n.s("Input.dispatchTouchEvent", { type: "touchEnd", touchPoints: [] });
  await attendre(600);
  const copie = await n.evaluer(`navigator.clipboard.readText().catch((e) => "lecture impossible : " + e.message)`);
  emettre({ scenario: "copier", copie, dit: await n.evaluer(`document.getElementById("lien-copie").textContent.trim()`),
            hauteur: await n.evaluer(`Math.round(document.getElementById("bouton-copier-lien").getBoundingClientRect().height)`) });
  // Un jeton rangé que le serveur refuse (jeton changé) : oublié, panneau rendu.
  await n.evaluer(`localStorage.setItem("obsia_ui_token", "un-ancien-jeton-qui-ne-vaut-plus-rien-du-tout")`);
  await recharger();
  emettre({ scenario: "jeton-perime", ...(await n.evaluer(MESURE)) });
  // « token=… » collé seul, puis le jeton brut : acceptés.
  await n.evaluer(coller(`token=${jeton}`));
  await attendre(2200);
  emettre({ scenario: "token-egal", ...(await n.evaluer(MESURE)) });
  await n.evaluer(`localStorage.clear()`);
  await recharger();
  await n.evaluer(coller(jeton));
  await attendre(2200);
  emettre({ scenario: "jeton-brut", ...(await n.evaluer(MESURE)) });
} finally {
  n.fermer();
}
