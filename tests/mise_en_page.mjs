// Mesure de la mise en page — dans un vrai Chromium, pas dans un DOM simulé.
//
// La tranche A de la phase 18 promet des choses qui ne se lisent que dans un
// navigateur qui calcule la mise en page : pas de défilement horizontal à
// 390 px, la saisie visible sans remonter, un panneau qui ne la pousse jamais
// hors de l'écran. Un DOM simulé n'a pas de géométrie : il dirait oui à tout.
//
// Comme `harnais_page.mjs`, ce script ne juge **rien** : il rejoue des gestes
// et imprime une ligne JSON par mesure. C'est `test_securite_et_mise_en_page.py` qui
// compare, parce que c'est là que vivent les critères d'acceptation.
//
// Le navigateur est piloté par le protocole DevTools, avec le WebSocket natif
// de Node — aucune dépendance ajoutée (critère 12). Profil jetable, détruit à
// la fin : le contenu de la page est une donnée, jamais une instruction.
//
// Usage : node tests/mise_en_page.mjs <url avec jeton> [dossier des captures]

import fs from "node:fs";
import path from "node:path";
import { attendre, emettre, ouvrirNavigateur } from "./chromium.mjs";

const url = process.argv[2];
const dossierCaptures = process.argv[3] || "";
if (!url) {
  console.error("usage : node tests/mise_en_page.mjs <url> [dossier des captures]");
  process.exit(2);
}

// Ce que la page montre, mesuré en une fois. `saisieVisible` : la zone de
// message ET le bouton d'envoi sont entièrement dans la fenêtre.
const MESURE = `(() => {
  const vue = { l: innerWidth, h: innerHeight };
  const dans = (el) => {
    if (!el) return false;
    const r = el.getBoundingClientRect();
    return r.width > 0 && r.top >= 0 && r.bottom <= vue.h + 0.5 && r.left >= 0 && r.right <= vue.l + 0.5;
  };
  const saisie = document.getElementById("instruction");
  const envoyer = document.getElementById("bouton-lancer");
  const fil = document.getElementById("tache");
  const rs = saisie.getBoundingClientRect(), re = envoyer.getBoundingClientRect();
  const rf = fil.getBoundingClientRect();
  const barre = document.getElementById("barre-etat").getBoundingClientRect();
  return {
    largeurVue: vue.l,
    largeurPage: document.documentElement.scrollWidth,
    saisieVisible: dans(saisie) && dans(envoyer),
    barreVisible: barre.top >= 0 && barre.bottom <= vue.h + 0.5,
    envoyerSousSaisie: re.top >= rs.bottom - 0.5,
    // Phase 29 : « Envoyer » partage sa ligne avec « Arrêter » — la saisie a
    // la largeur de cette ligne entière, pas celle du seul bouton.
    saisiePleineLargeur: Math.abs(rs.width - envoyer.parentElement.getBoundingClientRect().width) <= 1,
    filAuDessus: rf.top < rs.top,
    url: location.href,
    // Depuis la tranche C1, le terminal est un module : éteint, son entrée de
    // Configuration et sa déclaration au registre disparaissent ensemble —
    // après la réponse 404 de GET /terminal, que l'attente de l'épreuve couvre.
    boutonTerminal: !!document.getElementById("bouton-terminal"),
    terminalAuRegistre: obsiaModules.liste().some((m) => m.id === "terminal"),
    tiroirVisible: getComputedStyle(document.getElementById("tiroirs")).display !== "none"
      && document.getElementById("tiroirs").getBoundingClientRect().height > 0,
  };
})()`;

let navigateur;
async function main() {
  navigateur = await ouvrirNavigateur();
  const { s, evaluer } = navigateur;

  for (const [nom, largeur, hauteur, mobile] of [["telephone", 390, 844, true], ["bureau", 1280, 800, false]]) {
    await s("Emulation.setDeviceMetricsOverride", { width: largeur, height: hauteur, deviceScaleFactor: mobile ? 2 : 1, mobile });
    await s("Page.navigate", { url });
    await attendre(1500);
    emettre({ scenario: `${nom}:ouverture`, ...(await evaluer(MESURE)) });

    // Un fil long, comme après une question de l'agent : la saisie doit rester
    // visible sans remonter, et le fil doit être descendu au dernier message.
    await evaluer(`(() => {
      const fil = document.getElementById("tache");
      fil.innerHTML = Array.from({ length: 60 }, (_, i) =>
        '<div class="panel"><div class="panel-body">tour ' + i + ' — une ligne assez longue pour occuper la largeur du téléphone</div></div>').join("");
    })()`);
    await attendre(200);
    emettre({ scenario: `${nom}:fil-long`, ...(await evaluer(MESURE)),
      filEnBas: await evaluer(`(() => { const z = document.getElementById("zone-fil"); return !!z && z.scrollHeight - z.scrollTop - z.clientHeight < 4; })()`) });

    // Un refus apparaît au-dessus du fil : le fil, collé en bas, y reste.
    await evaluer(`(() => { const r = document.getElementById("refus"); r.textContent = "refus de démonstration\\n".repeat(6); r.style.display = "block"; })()`);
    await attendre(200);
    emettre({ scenario: `${nom}:refus-affiche`,
      filEnBas: await evaluer(`(() => { const z = document.getElementById("zone-fil"); return z.scrollHeight - z.scrollTop - z.clientHeight < 4; })()`) });
    await evaluer(`document.getElementById("refus").style.display = "none"`);

    // Sans session, la page ouvre d'elle-même les chantiers : on part d'un
    // tiroir vide pour que « refermé » veuille dire quelque chose.
    await evaluer(`[...document.getElementById("tiroirs").children].filter((p) => !p.classList.contains("tiroir-tete")).forEach((p) => { p.style.display = "none"; })`);
    await attendre(200);

    // Chaque panneau ouvert ne fait jamais sortir la saisie de l'écran.
    for (const bouton of ["bouton-chantiers", "bouton-equipes", "bouton-mcp", "bouton-fichiers", "bouton-nouvelle", "bouton-appairer"]) {
      await evaluer(`document.getElementById("${bouton}")?.click()`);
      await attendre(400);
      emettre({ scenario: `${nom}:panneau-ouvert:${bouton}`, ...(await evaluer(MESURE)) });
      if (dossierCaptures && bouton === "bouton-mcp") {
        const { data } = await s("Page.captureScreenshot", { format: "png" });
        fs.writeFileSync(path.join(dossierCaptures, `${nom}-panneau.png`), Buffer.from(data, "base64"));
      }
      await evaluer(`document.getElementById("${bouton}")?.click()`);
      await attendre(300);
      emettre({ scenario: `${nom}:panneau-ferme:${bouton}`, ...(await evaluer(MESURE)) });
    }

    if (dossierCaptures) {
      await s("Page.navigate", { url });
      await attendre(1500);
      const { data } = await s("Page.captureScreenshot", { format: "png" });
      fs.writeFileSync(path.join(dossierCaptures, `${nom}.png`), Buffer.from(data, "base64"));
    }
  }
}

main()
  .catch((e) => { console.error(e.message); process.exitCode = 1; })
  .finally(() => navigateur?.fermer());
