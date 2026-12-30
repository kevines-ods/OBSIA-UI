// Rafraîchir la page ne redemande pas le jeton.
// Et un script qui n'est pas un fichier de l'interface ne s'y exécute pas :
// le jeton vit dans le navigateur, un script injecté le lirait.
// Et la page n'envoie rien ailleurs qu'au serveur qui la sert.
// Usage : node tests/page_sans_jeton.mjs <url avec jeton> <url d'un autre serveur>
import { attendre, emettre, ouvrirNavigateur } from "./chromium.mjs";

const [url, ailleurs] = process.argv.slice(2);
const ETAT = `({ adresse: location.href, conversations: typeof derniereListeSessions === "undefined" ? -1 : derniereListeSessions.length,
  refus: (document.body.innerText.match(/jeton manquant/i) || []).length })`;
// Attendre un état, pas une durée : un runner chargé ne fait pas tomber l'épreuve.
const sonder = async (delai = 15000) => {
  const fin = Date.now() + delai;
  let e = { conversations: -1 };
  while (Date.now() < fin) {
    try { e = await n.evaluer(ETAT); } catch { /* page en cours de chargement */ }
    if (e.conversations > 0 || e.refus > 0) break;
    await attendre(200);
  }
  return e;
};
const n = await ouvrirNavigateur();
try {
  // Posé avant tout script de la page : ce que la politique refuse, dès l'amorce.
  await n.s("Page.enable", {});
  await n.s("Page.addScriptToEvaluateOnNewDocument", { source: `window.__refus = [];
    document.addEventListener("securitypolicyviolation", (e) => window.__refus.push(e.effectiveDirective + " " + e.blockedURI));` });
  await n.s("Page.navigate", { url });
  emettre({ scenario: "premier", ...(await sonder()) });
  await n.s("Page.reload", {});
  await attendre(300);
  emettre({ scenario: "rafraichi", ...(await sonder()) });
  const amorce = await n.evaluer("window.__refus");
  // Chaque voie d'injection, dans la vraie page servie. Un script de
  // l'interface, chargé de la même façon, sert de témoin.
  await n.evaluer(`(() => {
    window.__execute = [];
    const poser = (balise, attributs, texte) => {
      const e = document.createElement(balise);
      for (const [nom, valeur] of Object.entries(attributs)) e.setAttribute(nom, valeur);
      if (texte) e.textContent = texte;
      document.body.append(e);
      return e;
    };
    poser("script", {}, "window.__execute.push('en-ligne')");
    poser("script", { src: "data:text/javascript,window.__execute.push('data')" });
    poser("script", { src: URL.createObjectURL(new Blob(["window.__execute.push('blob')"], { type: "text/javascript" })) });
    document.body.insertAdjacentHTML("beforeend", '<img src="data:," onerror="window.__execute.push(&quot;gestionnaire&quot;)">');
    poser("a", { href: "javascript:void window.__execute.push('lien')" }, "x").click();
    poser("object", { data: "data:text/html,x" });
    poser("base", { href: "https://exemple.invalid/" });
    poser("script", { src: "/jauge.js?temoin" }).onload = () => window.__execute.push("temoin");
  })()`);
  await attendre(1500);
  emettre({ scenario: "injection", amorce, ...(await n.evaluer(
    "({ execute: window.__execute, refus: window.__refus, base: document.baseURI })")) });
  // Chaque voie d'envoi vers un autre serveur, qui compte ce qu'il reçoit.
  // Page neuve : l'injection plus haut l'a encombrée.
  await n.s("Page.navigate", { url });
  await attendre(300);
  await sonder();
  const passe = await n.evaluer(`(async () => {
    const ailleurs = ${JSON.stringify(ailleurs)};
    const poser = (balise, attributs) => {
      const e = document.createElement(balise);
      for (const [nom, valeur] of Object.entries(attributs)) e.setAttribute(nom, valeur);
      document.body.append(e);
      return e;
    };
    window.__refus = [];
    fetch(ailleurs + "/fetch", { mode: "no-cors" }).catch(() => {});
    navigator.sendBeacon(ailleurs + "/balise", "x");
    try { new EventSource(ailleurs + "/flux"); } catch { /* refusé */ }
    try { new WebSocket(ailleurs.replace("http", "ws") + "/prise"); } catch { /* refusé */ }
    poser("img", { src: ailleurs + "/image" });
    poser("div", { style: "width:9px;height:9px;background:url(" + ailleurs + "/fond)" });
    poser("link", { rel: "stylesheet", href: ailleurs + "/style" });
    poser("audio", { src: ailleurs + "/son", preload: "auto" });
    poser("iframe", { src: ailleurs + "/cadre" });
    poser("iframe", { name: "recoit" });
    poser("form", { action: ailleurs + "/formulaire", method: "post", target: "recoit" }).submit();
    // Attendre dix refus distincts, pas une durée ; sans eux, ce qui part a le
    // temps d'arriver.
    for (let i = 0; i < 50 && new Set(window.__refus).size < 10; i++) await new Promise((fini) => setTimeout(fini, 100));
    const refus = window.__refus.slice();
    // Ce dont la page a besoin : ses routes, son image, le son lu en blob.
    window.__refus = [];
    const route = (await fetch("/icone.svg")).status;
    const montrer = (src) => new Promise((fini) => {
      const e = new Image(); e.onload = () => fini(true); e.onerror = () => fini(false); e.src = src; });
    const image = await montrer("/icone.svg?temoin");
    // Le code QR d'appairage arrive en data:.
    const qr = await montrer("data:image/svg+xml," + encodeURIComponent('<svg xmlns="http://www.w3.org/2000/svg" width="9" height="9"/>'));
    poser("audio", { src: URL.createObjectURL(new Blob(["x"], { type: "audio/wav" })), preload: "auto" });
    await new Promise((fini) => setTimeout(fini, 500));
    return { refus, route, image, qr, gene: window.__refus.filter((x) => !(x + "/").includes(ailleurs.split("//")[1] + "/")) };
  })()`);
  emettre({ scenario: "envois", ...passe });
} finally {
  n.fermer();
}
