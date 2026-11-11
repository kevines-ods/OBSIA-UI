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
