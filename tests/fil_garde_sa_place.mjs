// Le fil garde sa place quand la disposition change (2026-11-20), dans un vrai
// Chromium. Ne juge rien : une ligne JSON par mesure, test_fil_garde_sa_place.py
// compare.
//
// Usage : node tests/fil_garde_sa_place.mjs <url avec jeton>

import { attendre, emettre, ouvrirNavigateur } from "./chromium.mjs";

const [url] = process.argv.slice(2);
let navigateur;
async function main() {
  navigateur = await ouvrirNavigateur();
  const { s, evaluer } = navigateur;
  await s("Emulation.setDeviceMetricsOverride", { width: 1600, height: 900, deviceScaleFactor: 1, mobile: false });
  await s("Page.navigate", { url });
  await attendre(1800);
  // Un fil assez long pour défiler, comme le rendu d'une longue conversation.
  await evaluer(`document.getElementById("tache").innerHTML =
    Array.from({ length: 80 }, (_, i) => '<div class="panel"><p>tour ' + i + '</p></div>').join("")`);
  await attendre(300);
  const mesure = () => evaluer(`(() => {
    const z = document.getElementById("zone-fil");
    return { haut: Math.round(z.scrollTop), max: Math.round(z.scrollHeight - z.clientHeight) };
  })()`);
  const dispositions = [
    `{ preset: "trois-fil-centre", colonnes: [["conversations"], ["fil"], ["agents"]] }`,
    `{ preset: "trois-fil-centre", colonnes: PLACEMENT_PAR_DEFAUT["trois-fil-centre"] }`,
  ];
  // En bas : la disposition d'un chantier s'applique après le rendu du fil.
  emettre({ scenario: "en-bas-avant", ...(await mesure()) });
  await evaluer(`appliquerDisposition(${dispositions[0]})`);
  await attendre(300);
  emettre({ scenario: "en-bas-apres", ...(await mesure()) });
  // Remonté pour relire : on ne l'arrache pas à la lecture.
  await evaluer(`document.getElementById("zone-fil").scrollTop = 200`);
  await attendre(300);
  await evaluer(`appliquerDisposition(${dispositions[1]})`);
  await attendre(300);
  emettre({ scenario: "remonte-apres", ...(await mesure()) });

  // 2026-12-19 (retour de Kev) : passer d'une conversation à l'autre par le
  // menu. Chacune s'ouvre sur son dernier message, même si l'on avait remonté
  // le fil de la précédente pour relire : avant, la position (et le drapeau
  // « collé en bas ») passait d'une conversation à l'autre.
  const ids = await evaluer(`(async () => {
    const ids = [];
    for (const nom of ["A", "B"]) {
      const r = await appel("POST", "/sessions", { agent: "assistant", fournisseur: "openai_compat", modele: "test-model" });
      ids.push(r.id);
      for (let i = 0; i < 8; i++) {
        for (let k = 0; k < 100; k++) {
          try { await appel("POST", "/sessions/" + r.id + "/tours", { instruction: nom + " " + i + " " + "texte long ".repeat(40) }); break; }
          catch (e) { await new Promise((ok) => setTimeout(ok, 150)); }
        }
      }
    }
    await chargerSessions();
    return ids;
  })()`);
  for (const largeur of ["bureau", "telephone"]) {
    const telephone = largeur === "telephone";
    if (telephone) await s("Emulation.setDeviceMetricsOverride", { width: 390, height: 844, deviceScaleFactor: 1, mobile: true });
    const ouvrir = async (id) => {
      if (telephone) { await evaluer(`document.getElementById("onglet-conversations").click()`); await attendre(300); }
      await evaluer(`document.querySelector('#panneau-gauche button.nom-conv[data-ouvrir-session="${id}"]').click()`);
      await attendre(1500);
    };
    await ouvrir(ids[0]);
    emettre({ scenario: `${largeur}-a-ouverte`, ...(await mesure()) });
    await evaluer(`document.getElementById("zone-fil").scrollTop = 300`);
    await attendre(300);
    await ouvrir(ids[1]);
    emettre({ scenario: `${largeur}-b-apres-a-remontee`, ...(await mesure()) });
    await evaluer(`document.getElementById("zone-fil").scrollTop = 300`);
    await attendre(300);
    await ouvrir(ids[0]);
    emettre({ scenario: `${largeur}-retour-sur-a`, ...(await mesure()) });
  }
}

main().catch((e) => { console.error(e); process.exit(1); })
  .finally(() => { if (navigateur) navigateur.fermer(); });
