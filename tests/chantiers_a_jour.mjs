// Le panneau des chantiers se met à jour seul.
// Usage : node tests/chantiers_a_jour.mjs <url> <id de conversation> <fichier-signal>
// Le test Python crée les carnets quand le fichier-signal lui demande.
import { writeFileSync } from "node:fs";
import { attendre, emettre, ouvrirNavigateur } from "./chromium.mjs";

const [url, idSession, signal] = process.argv.slice(2);
const ETAT = `({
  noms: [...document.querySelectorAll("#liste-chantiers-gauche .bloc-nom button[data-chantier]")].map((b) => b.textContent.trim()),
  relectures: relecturesDeFond, demandes: demandesDeRelecture, visible: !document.hidden,
  marque: !!(document.querySelector("#liste-chantiers-gauche button[data-chantier]") || {}).__marque,
})`;
const mesurer = () => n.evaluer(ETAT);
const demander = async (etape) => { writeFileSync(signal, etape); await attendre(400); };
const sonder = async (condition, delai = 10000) => {  // attendre un état, pas une durée
  const fin = Date.now() + delai;
  let e = await mesurer();
  while (!condition(e) && Date.now() < fin) { await attendre(200); e = await mesurer(); }
  return e;
};
const n = await ouvrirNavigateur();
try {
  await n.s("Page.navigate", { url });
  await attendre(1000);
  await n.evaluer(`choisirSession(${JSON.stringify(idSession)})`);
  emettre({ scenario: "depart", ...(await sonder((e) => e.noms.includes("Alpha"))) });
  // 1. Sans geste, rien ne se relit (fenêtre de 5 s), même si un carnet naît.
  await demander("visibilite");
  const r0 = (await mesurer()).relectures;
  await attendre(5000);
  const e1 = await mesurer();
  emettre({ scenario: "sans-geste", ...e1, delta: e1.relectures - r0 });
  // 2. Retour sur l'onglet.
  await n.evaluer(`document.dispatchEvent(new Event("visibilitychange"))`);
  emettre({ scenario: "visibilite", ...(await sonder((e) => e.noms.includes("Bravo"), 5000)) });
  // 3. Une relecture qui ne trouve rien de neuf ne redessine pas : le focus reste.
  // Un nœud marqué survit à une relecture qui ne redessine pas — et donc le
  // focus, un clic en cours ou un menu ouvert avec lui.
  await n.evaluer(`document.querySelector("#liste-chantiers-gauche button[data-chantier]").__marque = true`);
  const marqueAvant = (await mesurer()).marque;
  await n.evaluer(`relireListesEnFond()`);
  await attendre(800);
  emettre({ scenario: "rien-de-neuf", ...(await mesurer()), marqueAvant });
  // 4. Page cachée : aucune relecture.
  const r1 = (await mesurer()).relectures;
  await n.evaluer(`Object.defineProperty(document, "hidden", { configurable: true, get: () => true });
    relireListesEnFond(); delete document.hidden;`);
  emettre({ scenario: "cachee", delta: (await mesurer()).relectures - r1 });
  // 5. Un tour : une seule relecture, à sa fin, même s'il envoie plusieurs morceaux.
  await demander("tour");
  const r2 = (await mesurer()).demandes;
  await n.evaluer(`document.getElementById("instruction").value = "Bonjour."; document.getElementById("bouton-lancer").click()`);
  const e5 = await sonder((e) => e.noms.includes("Charlie"), 8000);
  await attendre(500);
  const fini = await n.evaluer(`(() => { const t = (dernierEtat.tours || []).at(-1); return !!t && t.termine && !t.erreur; })()`);
  emettre({ scenario: "fin-de-tour", ...e5, delta: (await mesurer()).demandes - r2, fini });
  // 6. Sans geste, la minuterie de 60 s.
  await demander("minuterie");
  emettre({ scenario: "minuterie", ...(await sonder((e) => e.noms.includes("Delta"), 66000)) });
  // 7. 2026-12-06 : le formulaire « Nouvelle session » n'envoie JAMAIS de
  // chantier, même quand la session ouverte est sous chantier.
  await n.evaluer(`document.getElementById("bouton-nouvelle").click()`);
  await attendre(800);
  await n.evaluer(`document.getElementById("bouton-creer").click()`);
  await attendre(1200);
  emettre({ scenario: "formulaire-sans-chantier", ...(await n.evaluer(`(() => {
    const s = derniereListeSessions.find((x) => x.id === idSessionCourante);
    return { bascule: !!s && s.id !== ${JSON.stringify(idSession)}, chantier: s && s.chantier, agent: s && s.agent };
  })()`)) });
} finally {
  n.fermer();
}
