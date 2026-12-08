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

// Le bouton qui reprend le focus après une fermeture : `id` s'il se voit, sinon
// `repli`. Au téléphone (DESIGN §1 bis), ☰ et l'engrenage sont cachés au profit
// de la barre d'onglets : le focus revient à l'onglet qui a ouvert l'écran.
function boutonVisible(id, repli) {
  const e = document.getElementById(id);
  if (e && e.offsetParent !== null) return e;
  return document.getElementById(repli) || e;
}
