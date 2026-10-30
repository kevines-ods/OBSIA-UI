// Rafraîchir la page ne redemande pas le jeton.
// Usage : node tests/page_sans_jeton.mjs <url avec jeton>
import { attendre, emettre, ouvrirNavigateur } from "./chromium.mjs";

const [url] = process.argv.slice(2);
const ETAT = `({ adresse: location.href, conversations: typeof derniereListeSessions === "undefined" ? -1 : derniereListeSessions.length,
  refus: (document.body.innerText.match(/jeton manquant/i) || []).length })`;
const n = await ouvrirNavigateur();
try {
  await n.s("Page.navigate", { url });
  await attendre(2000);
  emettre({ scenario: "premier", ...(await n.evaluer(ETAT)) });
  await n.s("Page.reload", {});
  await attendre(2000);
  emettre({ scenario: "rafraichi", ...(await n.evaluer(ETAT)) });
} finally {
  n.fermer();
}
