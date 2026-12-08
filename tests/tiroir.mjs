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
  const saisie = document.getElementById("zone-saisie");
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
    if (c.closest("#zone-saisie")) return "saisie";
    return c.id || c.tagName;
  };
  const titre = document.getElementById("tiroir-titre");
  // Ce que le tiroir recouvre en plein écran. inert doit les retirer du
  // parcours clavier : un contrôle invisible qu'Entrée peut activer est un
  // piège, pas une commodité.
  const recouvertes = {
    topbar: document.getElementById("barre-haut"),
    conversations: document.getElementById("panneau-gauche"),
    fil: document.getElementById("zone-fil"),
    saisie: document.getElementById("zone-saisie"),
    barreEtat: document.getElementById("barre-etat"),
  };
  const inertes = {};
  for (const [nom, e] of Object.entries(recouvertes)) {
    inertes[nom] = !!e && e.hasAttribute("inert");
  }
  const actif = document.activeElement;
  return {
    ouvert: tiroirs.classList.contains("ouvert"),
    tiroir: rect(tiroirs), zone: rect(zone), saisie: rect(saisie), bas: rect(bas),
    fenetre: { largeur: window.innerWidth, hauteur: window.innerHeight },
    // DESIGN §1 bis (2026-12-08) : au téléphone, la barre d'onglets reste sous
    // l'écran plein — son haut est la limite basse du tiroir.
    hautOnglets: (() => { const b = document.getElementById("barre-onglets"); const r = b && b.getBoundingClientRect();
      return r && r.height > 0 ? Math.round(r.top) : null; })(),
    dessusSaisie: dessus(saisie), dessusFil: dessus(zone),
    titre: titre ? titre.textContent.trim() : null,
    croix: !!document.getElementById("fermer-tiroir"),
    focus: actif ? actif.id : "",
    // Le focus est-il encore dans le tiroir, et où est-il sinon ?
    focusDansTiroir: !!(actif && actif !== document.body && actif.closest && actif.closest("#tiroirs")),
    focusDansRecouvert: !!(actif && actif !== document.body && actif.closest
      && [...Object.values(recouvertes)].some((e) => e && e.contains(actif))),
    // Où la tabulation est passée, geste par geste : un focus qui traverse la
    // saisie puis revient dans le tiroir ne se voit pas sur l'état final.
    passages: window.__passages || [],
    corps: !actif || actif === document.body,
    inertes,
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

// Le dernier contrôle atteignable du tiroir, puis quatre tabulations : sans
// `inert`, elles entrent dans la zone de saisie, la barre d'état et la barre du
// haut — invisibles. La saisie est rendue utilisable d'abord (`instruction`,
// « Envoyer ») : c'est dans cet état que Kev a vu Tab y passer et Entrée
// envoyer le message. On ne presse jamais Entrée ici : seule la tabulation
// nous intéresse, et un contrôle atteint est déjà la preuve du défaut.
async function tabulerDepuisLeTiroir() {
  await evaluer(`(() => {
    const instruction = document.getElementById("instruction");
    const lancer = document.getElementById("bouton-lancer");
    if (instruction) instruction.disabled = false;
    if (lancer) lancer.disabled = false;
    const tiroirs = document.getElementById("tiroirs");
    const focusables = [...tiroirs.querySelectorAll('button, input, select, textarea, a[href], [tabindex]:not([tabindex="-1"])')]
      .filter((e) => !e.disabled && e.offsetParent !== null);
    const dernier = focusables[focusables.length - 1];
    if (dernier) dernier.focus();
  })()`);
  await attendre(200);
  await evaluer(`window.__passages = []`);
  for (let i = 0; i < 4; i += 1) {
    await touche("Tab", "Tab", 9);
    await evaluer(`(() => {
      const a = document.activeElement;
      const zones = [["topbar", "barre-haut"], ["conversations", "panneau-gauche"], ["fil", "zone-fil"],
                     ["saisie", "zone-saisie"], ["barreEtat", "barre-etat"]];
      let ou = "corps";
      if (a && a !== document.body) {
        const zone = zones.find(([, id]) => { const z = document.getElementById(id); return z && z.contains(a); });
        ou = zone ? zone[0] : (a.closest("#tiroirs") ? "tiroirs" : (a.id || a.tagName));
      }
      window.__passages.push(ou);
    })()`);
  }
}

try {
  // --- téléphone : le tiroir prend la fenêtre entière ---------------------
  await s("Emulation.setDeviceMetricsOverride", { width: 390, height: 844, deviceScaleFactor: 2, mobile: true });
  await s("Page.navigate", { url });
  await attendre(1800);
  // Page d'arrivée : aucune conversation, Chantiers s'affiche tout seul. Ce
  // n'est pas un geste : le focus doit rester là où il était (le corps).
  emettre({ scenario: "telephone:arrivee", ...(await evaluer(MESURE)) });
  await repartirFerme();
  await ouvrirModule("bouton-mcp");
  emettre({ scenario: "telephone:ouvert", ...(await evaluer(MESURE)) });
  await tabulerDepuisLeTiroir();
  emettre({ scenario: "telephone:tab", ...(await evaluer(MESURE)) });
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
