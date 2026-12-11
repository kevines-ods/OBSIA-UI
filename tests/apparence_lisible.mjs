// Le menu Apparence lisible (2026-12-10, tranche 1).
// Usage : node tests/apparence_lisible.mjs <url> <id de session> <id d'une 2e session>
import { attendre, emettre, ouvrirNavigateur } from "./chromium.mjs";

const [url, sid, sid2] = process.argv.slice(2);
const MESURE = `(() => {
  const menu = document.getElementById("menu-apparence");
  const vu = (e) => !!e && e.getClientRects().length > 0;
  const titres = [...menu.querySelectorAll(".titre-partie")].filter(vu).map((t) => t.textContent);
  const aides = [...menu.querySelectorAll(".partie-apparence")].filter((p) => {
    const a = document.getElementById(p.getAttribute("aria-describedby") || "");
    return a && a.textContent.trim().length > 0; }).length;
  const presets = [...menu.querySelectorAll("[data-preset]")];
  const schemas = Object.fromEntries(presets.map((b) => [b.dataset.preset, b.querySelectorAll(".schema-colonnes > span").length]));
  // Un élément flex rend toujours un seul rectangle (relecture 2026-12-10) :
  // on mesure plutôt que le nom ne déborde pas et tient sur une ligne.
  const hauteurs = presets.map((b) => { const nom = b.querySelector(".schema-colonnes + span");
    const ligne = parseFloat(getComputedStyle(nom).lineHeight) || 20;
    return nom.scrollWidth <= nom.clientWidth + 1 && b.scrollWidth <= b.clientWidth + 1 && nom.getBoundingClientRect().height < ligne * 1.5 ? 1 : 2; });
  const auto = menu.querySelector('[data-theme="auto"]');
  const tel = document.getElementById("apparence-telephone");
  return { titres, aides, schemas, hauteurs,
    unLigne: hauteurs.every((n) => n === 1),
    schemasCaches: presets.every((b) => b.querySelector(".schema-colonnes").getAttribute("aria-hidden") === "true"),
    nomDeux: presets[0] ? presets[0].textContent.trim() : null,
    autoUneLigne: auto ? auto.getBoundingClientRect().height < 40 : null,
    ligneTelephone: vu(tel), texteTelephone: tel ? tel.textContent : "",
    portee: (document.getElementById("portee-disposition") || {}).textContent || "",
    boutonDefaut: vu(document.getElementById("bouton-defaut-disposition")),
    menuBas: Math.round(menu.getBoundingClientRect().bottom), menuLargeur: Math.round(menu.getBoundingClientRect().width),
    defile: menu.scrollHeight <= menu.clientHeight + 1 || getComputedStyle(menu).overflowY === "auto",
    porteeAvantColonnes: (() => { const p = document.getElementById("portee-disposition"), c = document.getElementById("choix-colonnes");
      return !!p && !!c && !!(p.compareDocumentPosition(c) & Node.DOCUMENT_POSITION_FOLLOWING); })(),
    hauteurFenetre: innerHeight, largeurFenetre: innerWidth };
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
  // Course (relecture 2026-12-10) : un enregistrement lent pour A ne marque pas
  // B, ouverte entre-temps, comme ayant sa propre disposition.
  await n.evaluer(`(() => { const reel = window.fetch; window.__fetchReel = reel;
    window.fetch = async (chemin, opts) => { if (String(chemin).startsWith("/disposition") && opts && opts.method === "POST")
      await new Promise((r) => setTimeout(r, 1200)); return reel(chemin, opts); }; })()`);
  await n.evaluer(`document.querySelector('[data-preset="deux-fil-large"]').click()`);
  await attendre(100);
  await n.evaluer(`choisirSession(${JSON.stringify(sid2)})`);
  await attendre(2200);
  await n.evaluer(`window.fetch = window.__fetchReel`);
  await n.evaluer(OUVRIR);
  await attendre(300);
  emettre({ scenario: "course", ...(await n.evaluer(MESURE)) });
  // Tranche 2 : « Où l'afficher ». Les colonnes nommées par leur place, pour
  // chaque disposition ; une flèche sur une liste passe au contrôle suivant
  // sans changer la valeur.
  const noms = {};
  for (const preset of ["une-colonne-fil-seul", "quatre-egales", "trois-fil-centre"]) {
    await n.evaluer(`document.querySelector('[data-preset="${preset}"]').click()`);
    await attendre(500);
    noms[preset] = await n.evaluer(`[...document.getElementById("placement-fil").options].map((o) => o.textContent)`);
  }
  // De vraies touches (relecture 2026-12-10) : un KeyboardEvent synthétique ne
  // déclenche jamais l'action native de la liste.
  const touche = async (key, code, keyCode, modifiers = 0) => {
    await n.s("Input.dispatchKeyEvent", { type: "keyDown", key, code, windowsVirtualKeyCode: keyCode, modifiers });
    await n.s("Input.dispatchKeyEvent", { type: "keyUp", key, code, windowsVirtualKeyCode: keyCode, modifiers });
    await attendre(300);
  };
  await n.evaluer(`document.getElementById("placement-conversations").focus()`);
  const avantFleche = await n.evaluer(`document.getElementById("placement-conversations").value`);
  await touche("ArrowDown", "ArrowDown", 40);
  const apresFleche = await n.evaluer(`(() => { const a = document.activeElement;
    return { valeur: document.getElementById("placement-conversations").value, suivant: a && a.dataset ? a.dataset.placement || null : null,
      etiquette: document.querySelector('label[for="placement-conversations"]').textContent }; })()`);
  // Alt+↓ appartient à la liste native : le menu ne déplace pas le focus.
  await n.evaluer(`document.getElementById("placement-mcp").focus()`);
  await touche("ArrowDown", "ArrowDown", 40, 1);
  const altFocus = await n.evaluer(`document.activeElement ? document.activeElement.id : null`);
  await touche("Escape", "Escape", 27);
  const fleche = { valeurInchangee: apresFleche.valeur === avantFleche, suivant: apresFleche.suivant,
    etiquette: apresFleche.etiquette, altFocus };
  // L'ordre de la liste suit l'écran : un panneau placé en tête de colonne
  // vient avant ceux qui sont dessous.
  await n.evaluer(`(() => { const c = document.getElementById("placement-mcp"); c.value = "0"; c.dispatchEvent(new Event("change", { bubbles: true })); })()`);
  await attendre(700);
  fleche.ordre = await n.evaluer(`[...document.querySelectorAll("#liste-placement [data-placement]")].slice(0, 3).map((c) => c.dataset.placement)`);
  fleche.ecran = await n.evaluer(`[...document.querySelectorAll('#disposition .colonne[data-colonne="0"] [data-module]')].map((e) => e.dataset.module).filter((v, i, t) => t.indexOf(v) === i)`);
  emettre({ scenario: "ou-afficher", noms, ...fleche });
  // Un écran de portable bas : le menu tient dans la fenêtre, il défile.
  await n.s("Emulation.setDeviceMetricsOverride", { width: 1280, height: 720, deviceScaleFactor: 1, mobile: false });
  await attendre(400);
  await n.evaluer(OUVRIR);
  await attendre(300);
  emettre({ scenario: "portable", ...(await n.evaluer(MESURE)) });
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
    // Quatre pas depuis 2026-12-10 : le ‹ de l'écran plein compte parmi les boutons visibles.
    // Sept depuis la partie « Couleur » (même jour) : ses trois boutons s'y ajoutent.
    // Dix depuis Noir, Orange et Rouge (2026-12-11).
    for (let i = 0; i < 10; i++) {
      document.activeElement.dispatchEvent(new KeyboardEvent("keydown", { key: "ArrowDown", bubbles: true }));
      suite.push(document.activeElement.dataset.theme || document.activeElement.dataset.couleur || document.activeElement.id || document.activeElement.textContent);
    }
    return suite; })()`);
  emettre({ scenario: "telephone", ...mesure, cycle });
} finally {
  n.fermer();
}
