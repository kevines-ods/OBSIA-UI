// La saisie compacte au téléphone (2026-12-10) : la rangée « contexte » sous la
// saisie laisse place à une fine jauge colorée au-dessus du champ ; le compte et
// « Réinitialiser » passent dans le menu « + » ; le champ part sur une ligne et
// grandit en écrivant, jusqu'à son plafond. Au bureau, rien ne change.
// Usage : node tests/saisie_compacte.mjs <url>
import { attendre, emettre, ouvrirNavigateur } from "./chromium.mjs";

const [url] = process.argv.slice(2);
const MESURE = `(() => {
  const r = (id) => { const e = document.getElementById(id); if (!e || !e.getClientRects().length) return null;
    const b = e.getBoundingClientRect(); return { haut: Math.round(b.top), hauteur: Math.round(b.height) }; };
  const fine = document.getElementById("jauge-fine");
  return {
    barreEtat: r("barre-etat"), contexteMenu: r("contexte-menu"), fine: r("jauge-fine"),
    niveau: fine.dataset.niveau || null, remplie: fine.querySelector(".jauge-fine-remplie").style.width,
    couleur: getComputedStyle(fine.querySelector(".jauge-fine-remplie")).backgroundColor,
    champ: r("instruction"), saisie: r("zone-saisie"), onglets: r("barre-onglets"),
    jaugeMenu: document.getElementById("jauge-menu").textContent.trim(),
    jauge: document.getElementById("jauge").textContent.trim(),
    plafond: Math.round(innerHeight * 0.3),
  };
})()`;
const saisir = (texte) => `(() => { const t = document.getElementById("instruction"); t.disabled = false;
  t.value = ${JSON.stringify(texte)}; t.dispatchEvent(new Event("input")); })()`;
const seuil = (n) => `localStorage.setItem("obsia.seuil", "${n}"); localStorage.setItem("obsia.seuil.unite", "tokens")`;
const n = await ouvrirNavigateur();
try {
  // Au bureau : la barre d'état reste, le menu ne porte pas le contexte, le
  // champ garde ses trois lignes.
  await n.s("Emulation.setDeviceMetricsOverride", { width: 1280, height: 800, deviceScaleFactor: 1, mobile: false });
  await n.s("Page.navigate", { url });
  await attendre(1800);
  await n.evaluer(`document.getElementById("bouton-options").click()`);
  await attendre(300);
  emettre({ scenario: "bureau", ...(await n.evaluer(MESURE)) });

  await n.s("Emulation.setDeviceMetricsOverride", { width: 390, height: 844, deviceScaleFactor: 1, mobile: true });
  await n.evaluer(`localStorage.removeItem("obsia.seuil")`);
  await n.s("Page.navigate", { url });
  await attendre(1800);
  emettre({ scenario: "telephone", ...(await n.evaluer(MESURE)) });
  await n.evaluer(saisir("une\ndeux\ntrois\nquatre"));
  await attendre(100);
  emettre({ scenario: "quatre-lignes", ...(await n.evaluer(MESURE)) });
  await n.evaluer(saisir(Array(40).fill("ligne").join("\n")));
  await attendre(100);
  emettre({ scenario: "quarante-lignes", ...(await n.evaluer(MESURE)) });
  await n.evaluer(saisir(""));
  await attendre(100);
  emettre({ scenario: "videe", ...(await n.evaluer(MESURE)) });
  // Le menu « + » porte le compte et « Réinitialiser » ; ce dernier pose la
  // même question que ↻ et referme le menu.
  await n.evaluer(`document.getElementById("instruction").blur(); document.getElementById("bouton-options").click()`);
  await attendre(300);
  const menu = await n.evaluer(MESURE);
  await n.evaluer(`window.__questions = []; window.confirm = (q) => { window.__questions.push(q); return false; };
    document.getElementById("bouton-reinitialiser-menu").click()`);
  await attendre(300);
  emettre({ scenario: "menu", ...menu, questions: await n.evaluer(`window.__questions`),
    menuFerme: await n.evaluer(`document.getElementById("menu-options").hidden`) });
  // Une limite connue : la fine jauge paraît, et change de couleur.
  for (const [nom, valeur] of [["normal", 100000], ["alerte", 140], ["atteint", 50]]) {
    await n.evaluer(seuil(valeur));
    await n.s("Page.navigate", { url });
    await attendre(1800);
    emettre({ scenario: `seuil-${nom}`, ...(await n.evaluer(MESURE)) });
  }
} finally {
  n.fermer();
}
