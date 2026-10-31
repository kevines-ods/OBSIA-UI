// Un tour en échec, vu dans un vrai Chromium (phase 18, tranche MÉMOIRE) :
// l'erreur doit se lire, et aucun bloc de tâche vide ne doit rester à l'écran.
// Ne juge rien : imprime une ligne JSON, `test_fournisseurs_directs.py` compare.
//
// Usage : node tests/fil_en_echec.mjs <url avec jeton> <identifiant de session>

import { attendre, emettre, ouvrirNavigateur } from "./chromium.mjs";

const [url, idSession] = process.argv.slice(2);
if (!url || !idSession) {
  console.error("usage : node tests/fil_en_echec.mjs <url> <session>");
  process.exit(2);
}

let navigateur;
async function main() {
  navigateur = await ouvrirNavigateur();
  const { s, evaluer } = navigateur;
  await s("Page.navigate", { url });
  await attendre(1500);
  await evaluer(`choisirSession(${JSON.stringify(idSession)})`);
  await attendre(800);
  emettre(await evaluer(`(() => ({
    erreurs: [...document.querySelectorAll("#tache .erreur")].map((e) => e.textContent).join(" | "),
    blocsVides: [...document.querySelectorAll("#tache .panel-body")].filter((b) => b.textContent.trim() === "…").length,
  }))()`));
}

main()
  .catch((e) => { console.error(e.message); process.exitCode = 1; })
  .finally(() => navigateur?.fermer());
