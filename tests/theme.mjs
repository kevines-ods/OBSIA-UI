// Le thème clair (DESIGN §3, 2026-12-09) : il suit l'appareil, sauf choix
// contraire dans Apparence, gardé sur l'appareil ; mêmes seuils de contraste
// que le sombre ; la barre système suit le thème affiché.
// Usage : node tests/theme.mjs <url>
import { attendre, emettre, ouvrirNavigateur } from "./chromium.mjs";

const [url] = process.argv.slice(2);
const MESURE = `(() => {
  const css = getComputedStyle(document.documentElement);
  const v = (n) => css.getPropertyValue(n).trim();
  const lum = (h) => { const c = [1, 3, 5].map((i) => parseInt(h.slice(i, i + 2), 16) / 255)
    .map((x) => x <= 0.03928 ? x / 12.92 : ((x + 0.055) / 1.055) ** 2.4); return 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2]; };
  const cr = (a, b) => { const [x, y] = [lum(a), lum(b)].sort((p, q) => q - p); return Math.round((x + 0.05) / (y + 0.05) * 100) / 100; };
  const fonds = ["--bg", "--surface", "--surface-2"];
  const textes = ["--text", "--text-muted", "--accent", "--ok", "--warn", "--error", "--reasoning"];
  return {
    attribut: document.documentElement.getAttribute("data-theme"),
    fond: v("--bg"), schema: css.colorScheme,
    barre: document.querySelector('meta[name="theme-color"]').getAttribute("content"),
    stocke: localStorage.getItem("obsia.theme"),
    corps: getComputedStyle(document.body).backgroundColor,
    textesFaibles: textes.flatMap((t) => fonds.map((f) => [t, f, cr(v(t), v(f))])).filter(([, , r]) => r < 4.5),
    traitFaible: fonds.map((f) => ["--line-strong", f, cr(v("--line-strong"), v(f))]).filter(([, , r]) => r < 3),
    surAccent: cr(v("--accent-text-on"), v("--accent")),
    coches: [...document.querySelectorAll("#choix-theme [data-theme]")].filter((b) => b.getAttribute("aria-pressed") === "true").map((b) => b.dataset.theme),
  };
})()`;
const n = await ouvrirNavigateur();
const systeme = (valeur) => n.s("Emulation.setEmulatedMedia", { features: [{ name: "prefers-color-scheme", value: valeur }] });
const ouvrir = async () => { await n.s("Page.navigate", { url }); await attendre(1500); };
const choisir = async (t) => {
  await n.evaluer(`(() => { const m = document.getElementById("menu-apparence"); if (m.hidden) document.getElementById("bouton-apparence").click(); })()`);
  await attendre(200);
  await n.evaluer(`document.querySelector('#choix-theme [data-theme="${t}"]').click()`);
  await attendre(200);
};
try {
  await n.s("Emulation.setDeviceMetricsOverride", { width: 390, height: 844, deviceScaleFactor: 1, mobile: true });
  await systeme("dark"); await ouvrir();
  await n.evaluer(`localStorage.removeItem("obsia.theme")`); await ouvrir();
  emettre({ scenario: "auto-sombre", ...(await n.evaluer(MESURE)) });
  await systeme("light"); await attendre(300);
  emettre({ scenario: "auto-clair", ...(await n.evaluer(MESURE)) });
  await choisir("sombre");
  emettre({ scenario: "choix-sombre", ...(await n.evaluer(MESURE)) });
  await ouvrir();
  emettre({ scenario: "choix-sombre-recharge", ...(await n.evaluer(MESURE)) });
  await systeme("dark"); await choisir("clair");
  emettre({ scenario: "choix-clair", ...(await n.evaluer(MESURE)) });
  await choisir("auto");
  emettre({ scenario: "retour-auto", ...(await n.evaluer(MESURE)) });
} finally {
  n.fermer();
}
