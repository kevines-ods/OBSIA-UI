// Nommer et supprimer une conversation, dans un vrai Chromium (phase 18,
// tranche B). Comme les autres mesures, ce script ne juge rien : il rejoue les
// gestes et imprime une ligne JSON par état observé ; `test_nommer_supprimer_conversation.py`
// compare.
//
// `prompt` et `confirm` sont remplacés dans la page par des réponses écrites
// d'avance : ce sont les deux dialogues natifs que les gestes ouvrent, et un
// navigateur sans interface ne peut pas y répondre à la main.
//
// Usage : node tests/conversations.mjs <url avec jeton>

import { attendre, emettre, ouvrirNavigateur } from "./chromium.mjs";

const url = process.argv[2];
if (!url) {
  console.error("usage : node tests/conversations.mjs <url>");
  process.exit(2);
}

const ETAT = `(() => {
  // US-85 (phase 27) : plus de menu des conversations — la liste et la
  // conversation ouverte se lisent dans l'état de la page.
  return {
    options: derniereListeSessions.map((s) => s.nom || s.agent + " · " + s.modele),
    nombre: derniereListeSessions.length,
    courante: idSessionCourante || "",
    etatVide: !!document.querySelector("#tache .etat-vide"),
    // L'état du flux de la conversation ouverte : 1 = ouvert (le serveur l'a
    // accepté), 2 = fermé (refusé). Sans jeton dans l'URL depuis 2026-12-16.
    flux: typeof source !== "undefined" && source ? source.readyState : -1,
  };
})()`;

let navigateur;
async function main() {
  navigateur = await ouvrirNavigateur();
  const { s, evaluer, surEvenement } = navigateur;
  const console_ = [];
  surEvenement((m) => {
    if (m.method === "Runtime.exceptionThrown") console_.push(m.params.exceptionDetails.text);
    if (m.method === "Runtime.consoleAPICalled" && m.params.type === "error") {
      console_.push(m.params.args.map((a) => a.value ?? a.description).join(" "));
    }
  });
  await s("Runtime.enable");
  await s("Page.navigate", { url });
  await attendre(1500);
  const releve = async (scenario, extra = {}) =>
    emettre({ scenario, ...(await evaluer(ETAT)), ...extra, console: console_.splice(0) });

  await releve("ouverture");

  // Le renommage passe par le crayon de la ligne, seul chemin depuis la
  // tranche UX du 2026-11-05 (le bouton de la barre du haut a disparu).
  await evaluer(`window.prompt = () => "Nom choisi à l'écran"; document.querySelector('[data-renommer-session="' + idSessionCourante + '"]').click()`);
  await attendre(600);
  await releve("renommee");

  await evaluer(`window.confirm = () => false; document.querySelector('[data-supprimer-session="' + idSessionCourante + '"]').click()`);
  await attendre(600);
  await releve("suppression-refusee-sans-confirmation");

  const supprimee = await evaluer(`idSessionCourante`);
  await evaluer(`window.confirm = () => true; document.querySelector('[data-supprimer-session="' + idSessionCourante + '"]').click()`);
  await attendre(800);
  await releve("supprimee-ouverte", { supprimee });

  await evaluer(`document.querySelector('[data-supprimer-session="' + idSessionCourante + '"]').click()`);
  await attendre(800);
  await releve("plus-aucune");
}

main()
  .catch((e) => { console.error(e.message); process.exitCode = 1; })
  .finally(() => navigateur?.fermer());
