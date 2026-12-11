// Réglages → Installer l'application (retour de test du 2026-12-11) : au
// téléphone, rien ne disait où installer l'application. Sans proposition du
// navigateur, la page dit le geste (menu ⋮ d'Android, Partager d'iPhone) ;
// quand Chrome la propose (`beforeinstallprompt`), un bouton l'ouvre ; une fois
// installée, la page le dit. L'icône de l'onglet Réglages est une roue dentée.
// Usage : node tests/installer_app.mjs <url avec jeton>
import { attendre, emettre, ouvrirNavigateur } from "./chromium.mjs";

const [url] = process.argv.slice(2);
const MESURE = `(() => {
  const p = document.getElementById("installation");
  const b = document.getElementById("bouton-installer-app");
  return {
    entree: (() => { const e = document.getElementById("bouton-installer"); return e ? { texte: e.textContent.trim(), groupe: e.closest("[role=group]")?.id } : null; })(),
    visible: !!p && getComputedStyle(p).display !== "none",
    texte: p ? p.textContent.replace(/\\s+/g, " ").trim() : null,
    bouton: b ? { texte: b.textContent.trim(), hauteur: Math.round(b.getBoundingClientRect().height) } : null,
    proposee: window.__propose || 0,
    rejets: window.__rejets || 0,
    // L'icône de l'onglet Réglages : une roue dentée a des dents (un chemin
    // fermé à plus de 8 sommets), pas des rayons séparés autour d'un cercle.
    icone: (() => { const s = document.querySelector("#onglet-reglages svg"); if (!s) return null;
      const d = [...s.querySelectorAll("path")].map((x) => x.getAttribute("d")).join(" ");
      return { segments: (d.match(/M/gi) || []).length, ferme: /z/i.test(d), longueur: d.length }; })(),
  };
})()`;
const n = await ouvrirNavigateur();
try {
  await n.s("Emulation.setDeviceMetricsOverride", { width: 390, height: 844, deviceScaleFactor: 2, mobile: true });
  await n.s("Emulation.setTouchEmulationEnabled", { enabled: true });
  // Un premier chargement, puis le domaine Page : sans lui, le script injecté
  // ne s'applique pas aux chargements suivants.
  await n.s("Page.navigate", { url });
  await attendre(1200);
  // Chromium propose déjà l'installation de lui-même (manifeste reconnu) : le
  // vrai événement est arrêté avant la page, pour éprouver le cas sans proposition.
  await n.s("Page.enable");
  await n.s("Page.addScriptToEvaluateOnNewDocument", { source: `window.addEventListener("beforeinstallprompt",
    (e) => { if (!e.faux) e.stopImmediatePropagation(); }, true);` });
  await n.s("Page.navigate", { url });
  await attendre(1800);
  await n.evaluer(`document.getElementById("onglet-reglages").click()`);
  await attendre(300);
  await n.evaluer(`document.getElementById("bouton-installer").click()`);
  await attendre(400);
  emettre({ scenario: "sans-proposition", ...(await n.evaluer(MESURE)) });
  // Chrome propose l'installation : un faux événement, dont prompt() compte.
  await n.evaluer(`(() => { const e = new Event("beforeinstallprompt", { cancelable: true });
    e.prompt = () => { window.__propose = (window.__propose || 0) + 1; return Promise.resolve(); };
    e.userChoice = Promise.resolve({ outcome: "accepted" }); e.faux = true;
    window.dispatchEvent(e); })()`);
  await attendre(300);
  emettre({ scenario: "proposee", ...(await n.evaluer(MESURE)) });
  // Un double toucher (relecture #325) : la fenêtre ne s'ouvre qu'une fois, sans erreur.
  await n.evaluer(`window.__rejets = 0; window.addEventListener("unhandledrejection", () => { window.__rejets++; });
    const b = document.getElementById("bouton-installer-app"); b.click(); b.click();`);
  await attendre(300);
  await n.evaluer(`window.dispatchEvent(new Event("appinstalled"))`);
  await attendre(300);
  emettre({ scenario: "installee", ...(await n.evaluer(MESURE)) });
  // Six couleurs depuis le 2026-12-11 : au téléphone, chaque choix d'Apparence
  // tient dans l'écran (la rangée débordait, « Rouge » sortait à droite).
  await n.evaluer(`document.getElementById("onglet-reglages").click()`);
  await attendre(300);
  await n.evaluer(`document.getElementById("bouton-apparence").click()`);
  await attendre(400);
  emettre({ scenario: "apparence", hors: await n.evaluer(`[...document.querySelectorAll("#menu-apparence [data-theme], #menu-apparence [data-couleur]")]
    .filter((b) => { const r = b.getBoundingClientRect(); return r.left < 0 || r.right > innerWidth; }).map((b) => b.dataset.theme || b.dataset.couleur)`) });
} finally {
  n.fermer();
}
