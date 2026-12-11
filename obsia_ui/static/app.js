// Le script de la page (obsia_ui/static/app.html), servi sans jeton à /app.js.
const params = new URLSearchParams(location.search);
let jeton = params.get("token") || localStorage.getItem("obsia_ui_token") || "";
if (jeton) localStorage.setItem("obsia_ui_token", jeton);
// Le jeton quitte l'adresse dès qu'il est lu (US-47) : une capture d'écran,
// l'historique ou un partage de lien ne le montrent plus. Il reste dans le
// stockage local, d'où la page le relit.
if (params.has("token")) {
  params.delete("token");
  const reste = params.toString();
  history.replaceState(null, "", location.pathname + (reste ? "?" + reste : "") + location.hash);
}

// Le thème (DESIGN §3, 2026-12-09) : « auto » suit l'appareil ; « clair » ou
// « sombre » est un choix gardé sur cet appareil (`obsia.theme`). Posé dès le
// premier script, avant que le reste de la page ne se dessine. La couleur de la
// barre système (`theme-color`) suit le thème réellement affiché.
const THEMES = ["auto", "sombre", "clair"];
function themeChoisi() {
  const t = localStorage.getItem("obsia.theme");
  return THEMES.includes(t) ? t : "auto";
}
function themeAffiche() {
  const t = themeChoisi();
  if (t !== "auto") return t;
  return typeof matchMedia === "function" && matchMedia("(prefers-color-scheme: light)").matches ? "clair" : "sombre";
}
// La couleur (2026-12-10) : la teinte de l'interface, indépendante du clair ou
// du sombre — « bleu » (celle d'origine), « obsia » (le vert du logo),
// « violet », « noir » (fond noir pur), « orange », « rouge ». Gardée sur cet appareil (`obsia.couleur`), posée en
// `data-couleur` sur la racine ; « bleu » n'en pose pas.
const COULEURS = ["bleu", "obsia", "violet", "noir", "orange", "rouge"];
function couleurChoisie() {
  const c = localStorage.getItem("obsia.couleur");
  return COULEURS.includes(c) ? c : "bleu";
}
function appliquerCouleur(choix) {
  if (choix !== undefined) {
    if (choix === "bleu") localStorage.removeItem("obsia.couleur");
    else localStorage.setItem("obsia.couleur", choix);
  }
  const racine = document.documentElement;
  const c = couleurChoisie();
  if (racine && c === "bleu") racine.removeAttribute("data-couleur");
  else if (racine) racine.setAttribute("data-couleur", c);
  appliquerTheme();
}
function appliquerTheme(choix) {
  if (choix !== undefined) {
    if (choix === "auto") localStorage.removeItem("obsia.theme");
    else localStorage.setItem("obsia.theme", choix);
  }
  const racine = document.documentElement;
  const t = themeChoisi();
  if (racine && t === "auto") racine.removeAttribute("data-theme");
  else if (racine) racine.setAttribute("data-theme", t);
  const meta = document.querySelector ? document.querySelector('meta[name="theme-color"]') : null;
  // La barre système prend le fond réellement affiché, couleur comprise.
  const fond = typeof getComputedStyle === "function" && racine ? getComputedStyle(racine).getPropertyValue("--bg").trim() : "";
  if (meta) meta.setAttribute("content", fond || (themeAffiche() === "clair" ? "#F6F7F9" : "#0B0E14"));
}
appliquerCouleur();
if (typeof matchMedia === "function") {
  const systeme = matchMedia("(prefers-color-scheme: light)");
  if (systeme.addEventListener) systeme.addEventListener("change", () => appliquerTheme());
}

// Le bouton qui reprend le focus après une fermeture : `id` s'il se voit, sinon
// `repli`. Au téléphone (DESIGN §1 bis), ☰ et l'engrenage sont cachés au profit
// de la barre d'onglets : le focus revient à l'onglet qui a ouvert l'écran.
function boutonVisible(id, repli) {
  const e = document.getElementById(id);
  if (e && e.offsetParent !== null) return e;
  return document.getElementById(repli) || e;
}
