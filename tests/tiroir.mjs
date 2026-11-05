// Le tiroir des modules de configuration (tranche UX 2026-11-05) : plein écran
// sur téléphone, 3e colonne pleine hauteur sur grand écran, en-tête qui nomme
// le module ouvert et porte le ✕.
//
// Ne juge rien : une ligne JSON par état observé, `test_tiroir.py` compare.
//
// Usage : node tests/tiroir.mjs <url avec jeton>
import { attendre, emettre, ouvrirNavigateur } from "./chromium.mjs";

const url = process.argv[2];
if (!url) {
  console.error("usage : node tests/tiroir.mjs <url avec jeton>");
  process.exit(2);
}

// Ce que l'écran montre du tiroir : ses bords, ceux du fil et de la saisie, qui
// couvre quoi, le titre, le focus et le verrou de défilement du fond.
const MESURE = `(() => {
  const tiroirs = document.getElementById("tiroirs");
  const zone = document.getElementById("zone-fil");
  const saisie = document.querySelector(".lancer-bloc");
  const bas = document.getElementById("barre-etat");
  const rect = (e) => {
    const r = e.getBoundingClientRect();
    return { gauche: Math.round(r.left), haut: Math.round(r.top), droite: Math.round(r.right),
             bas: Math.round(r.bottom), largeur: Math.round(r.width), hauteur: Math.round(r.height) };
  };
  // Ce qui reçoit réellement le clic au centre d'une zone : le tiroir le
  // recouvre-t-il, ou la zone répond-elle d'elle-même ?
  const dessus = (e) => {
    if (!e) return "absent";
    const r = e.getBoundingClientRect();
    const c = document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2);
    if (!c) return "absent";
    if (c.closest("#tiroirs")) return "tiroirs";
    if (c.closest("#zone-fil")) return "fil";
    if (c.closest(".lancer-bloc")) return "saisie";
    return c.id || c.tagName;
  };
  const titre = document.getElementById("tiroir-titre");
  return {
    ouvert: tiroirs.classList.contains("ouvert"),
    tiroir: rect(tiroirs), zone: rect(zone), saisie: rect(saisie), bas: rect(bas),
    fenetre: { largeur: window.innerWidth, hauteur: window.innerHeight },
    dessusSaisie: dessus(saisie), dessusFil: dessus(zone),
    titre: titre ? titre.textContent.trim() : null,
    croix: !!document.getElementById("fermer-tiroir"),
    focus: document.activeElement ? document.activeElement.id : "",
    verrou: getComputedStyle(document.body).overflow,
    // Le crayon de la barre du haut, doublon de ceux des conversations.
    renommer: document.getElementById("bouton-renommer") !== null,
  };
})()`;

const navigateur = await ouvrirNavigateur();
const { s, evaluer } = navigateur;
const touche = async (key, code, keyCode) => {
  await s("Input.dispatchKeyEvent", { type: "keyDown", key, code, windowsVirtualKeyCode: keyCode });
  await s("Input.dispatchKeyEvent", { type: "keyUp", key, code, windowsVirtualKeyCode: keyCode });
  await attendre(300);
};

// Ouvre un module par le vrai chemin : Configuration, puis l'entrée, focus
// posé dessus comme au clavier — c'est cet élément que la fermeture doit
// retrouver.
async function ouvrirModule(entree) {
  await evaluer(`document.getElementById("bouton-configuration").click()`);
  await attendre(250);
  await evaluer(`{ const e = document.getElementById(${JSON.stringify(entree)}); e.focus(); e.click(); }`);
  await attendre(900);
}

// La page d'arrivée peut déjà montrer un panneau (Chantiers, sans session) :
// on referme pour observer une vraie ouverture, déclenchée par Kev.
async function repartirFerme() {
  await evaluer(`document.getElementById("fermer-tiroir").click()`);
  await attendre(400);
}

try {
  // --- téléphone : le tiroir prend la fenêtre entière ---------------------
  await s("Emulation.setDeviceMetricsOverride", { width: 390, height: 844, deviceScaleFactor: 2, mobile: true });
  await s("Page.navigate", { url });
  await attendre(1800);
  await repartirFerme();
  await ouvrirModule("bouton-mcp");
  emettre({ scenario: "telephone:ouvert", ...(await evaluer(MESURE)) });
  await touche("Escape", "Escape", 27);
  emettre({ scenario: "telephone:echap", ...(await evaluer(MESURE)) });

  // --- grand écran : le tiroir est une 3e colonne, pas un calque ----------
  await s("Emulation.setDeviceMetricsOverride", { width: 1440, height: 900, deviceScaleFactor: 1, mobile: false });
  await s("Page.navigate", { url });
  await attendre(1800);
  await repartirFerme();
  await ouvrirModule("bouton-mcp");
  emettre({ scenario: "bureau:ouvert", ...(await evaluer(MESURE)) });
} finally {
  navigateur.fermer();
}
