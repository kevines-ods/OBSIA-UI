// Le menu Apparence lisible (2026-12-10, tranche 1).
// Usage : node tests/apparence_lisible.mjs <url> <id de session>
import { attendre, emettre, ouvrirNavigateur } from "./chromium.mjs";

const [url, sid] = process.argv.slice(2);
const MESURE = `(() => {
  const menu = document.getElementById("menu-apparence");
  const vu = (e) => !!e && e.getClientRects().length > 0;
  const titres = [...menu.querySelectorAll(".titre-partie")].filter(vu).map((t) => t.textContent);
  const aides = [...menu.querySelectorAll(".partie-apparence")].filter((p) => {
    const a = document.getElementById(p.getAttribute("aria-describedby") || "");
    return a && a.textContent.trim().length > 0; }).length;
  const presets = [...menu.querySelectorAll("[data-preset]")];
  const schemas = Object.fromEntries(presets.map((b) => [b.dataset.preset, b.querySelectorAll(".schema-colonnes > span").length]));
  const hauteurs = presets.map((b) => b.querySelector(".schema-colonnes + span").getClientRects().length);
  const auto = menu.querySelector('[data-theme="auto"]');
  const tel = document.getElementById("apparence-telephone");
  return { titres, aides, schemas, hauteurs,
    unLigne: hauteurs.every((n) => n === 1),
    schemasCaches: presets.every((b) => b.querySelector(".schema-colonnes").getAttribute("aria-hidden") === "true"),
    nomDeux: presets[0] ? presets[0].textContent.trim() : null,
    autoUneLigne: auto ? auto.getBoundingClientRect().height < 40 : null,
    ligneTelephone: vu(tel), texteTelephone: tel ? tel.textContent : "",
    portee: (document.getElementById("portee-disposition") || {}).textContent || "",
    boutonDefaut: vu(document.getElementById("bouton-defaut-disposition")) };
})()`;
const OUVRIR = `(() => { const m = document.getElementById("menu-apparence");
  if (m.hidden) document.getElementById("bouton-apparence").click(); })()`;
const n = await ouvrirNavigateur();
try {
  await n.s("Emulation.setDeviceMetricsOverride", { width: 1280, height: 900, deviceScaleFactor: 1, mobile: false });
  await n.s("Page.navigate", { url });
  await attendre(1800);
  // Sans conversation choisie : le défaut global.
  await n.evaluer(`idSessionCourante = null; dispositionPropre = false;`);
  await n.evaluer(OUVRIR);
  await attendre(300);
  emettre({ scenario: "bureau", ...(await n.evaluer(MESURE)) });
  await n.evaluer(`document.getElementById("bouton-apparence").click()`);
  await n.evaluer(`choisirSession(${JSON.stringify(sid)})`);
  await attendre(1200);
  await n.evaluer(OUVRIR);
  await attendre(300);
  emettre({ scenario: "session", ...(await n.evaluer(MESURE)) });
  await n.evaluer(`document.querySelector('[data-preset="trois-egales"]').click()`);
  await attendre(800);
  emettre({ scenario: "propre", ...(await n.evaluer(MESURE)) });
  // Tranche 2 : « Où l'afficher ». Les colonnes nommées par leur place, pour
  // chaque disposition ; une flèche sur une liste passe au contrôle suivant
  // sans changer la valeur.
  const noms = {};
  for (const preset of ["une-colonne-fil-seul", "quatre-egales", "trois-fil-centre"]) {
    await n.evaluer(`document.querySelector('[data-preset="${preset}"]').click()`);
    await attendre(500);
    noms[preset] = await n.evaluer(`[...document.getElementById("placement-fil").options].map((o) => o.textContent)`);
  }
  const fleche = await n.evaluer(`(() => { const c = document.getElementById("placement-conversations"); c.focus();
    const avant = c.value;
    c.dispatchEvent(new KeyboardEvent("keydown", { key: "ArrowDown", bubbles: true, cancelable: true }));
    const a = document.activeElement;
    return { valeurInchangee: c.value === avant, suivant: a && a.dataset ? a.dataset.placement || null : null,
      etiquette: document.querySelector('label[for="placement-conversations"]').textContent }; })()`);
  emettre({ scenario: "ou-afficher", noms, ...fleche });
  // Au téléphone.
  await n.s("Emulation.setDeviceMetricsOverride", { width: 390, height: 844, deviceScaleFactor: 1, mobile: true });
  await n.s("Page.navigate", { url });
  await attendre(1800);
  await n.evaluer(`document.getElementById("onglet-reglages") && document.getElementById("onglet-reglages").click()`);
  await attendre(300);
  await n.evaluer(OUVRIR);
  await attendre(300);
  const mesure = await n.evaluer(MESURE);
  const cycle = await n.evaluer(`(() => { const auto = document.querySelector('#menu-apparence [data-theme="auto"]'); auto.focus();
    const suite = [];
    for (let i = 0; i < 3; i++) {
      document.activeElement.dispatchEvent(new KeyboardEvent("keydown", { key: "ArrowDown", bubbles: true }));
      suite.push(document.activeElement.dataset.theme || document.activeElement.id || document.activeElement.textContent);
    }
    return suite; })()`);
  emettre({ scenario: "telephone", ...mesure, cycle });
} finally {
  n.fermer();
}
