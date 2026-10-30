// Le panneau des chantiers se met à jour seul.
// Usage : node tests/chantiers_a_jour.mjs <url> <id de conversation> <fichier-signal>
// Le test Python crée les carnets quand le fichier-signal lui demande.
import { writeFileSync } from "node:fs";
import { attendre, emettre, ouvrirNavigateur } from "./chromium.mjs";

const [url, idSession, signal] = process.argv.slice(2);
const NOMS = `[...document.querySelectorAll("#liste-chantiers-gauche .bloc-nom button[data-chantier]")].map((b) => b.textContent.trim())`;
const demander = async (etape) => { writeFileSync(signal, etape); await attendre(400); };
const n = await ouvrirNavigateur();
try {
  await n.s("Page.navigate", { url });
  await attendre(2000);
  await n.evaluer(`choisirSession(${JSON.stringify(idSession)})`);
  await attendre(800);
  emettre({ scenario: "depart", noms: await n.evaluer(NOMS) });
  // 1. Un carnet naît pendant que la page est ouverte ; on revient sur l'onglet.
  await demander("visibilite");
  await attendre(1500);
  emettre({ scenario: "sans-geste", noms: await n.evaluer(NOMS) });
  await n.evaluer(`document.dispatchEvent(new Event("visibilitychange"))`);
  await attendre(1000);
  emettre({ scenario: "visibilite", noms: await n.evaluer(NOMS) });
  // 2. Un carnet naît pendant un tour ; le tour se termine.
  await demander("tour");
  await n.evaluer(`document.getElementById("instruction").value = "Bonjour."; document.getElementById("bouton-lancer").click()`);
  await attendre(4000);
  emettre({ scenario: "fin-de-tour", noms: await n.evaluer(NOMS) });
  // 3. Un carnet naît sans aucun geste : la minuterie le fait apparaître.
  await demander("minuterie");
  await attendre(64000);
  emettre({ scenario: "minuterie", noms: await n.evaluer(NOMS) });
} finally {
  n.fermer();
}
