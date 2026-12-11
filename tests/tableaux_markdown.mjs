// Les tableaux Markdown des réponses du fil (2026-11-16) : `| a | b |` +
// ligne `|---|` se rendent en vrai tableau HTML — cellules échappées,
// alignements `:---:`/`---:`, tableau incomplet resté en texte, et sur
// téléphone un tableau large qui défile dans son cadre sans élargir le fil.
// Mesuré dans un vrai Chromium, fonctions du fil appelées telles quelles.
//
// Les charges passent par JSON.stringify : les retours à la ligne arrivent
// entiers à la fonction du fil, sans deviner les échappements.

import fs from "node:fs";
import { attendre, emettre, ouvrirNavigateur } from "./chromium.mjs";

// Les preuves : une capture par écran, dans le dossier demandé
// (OBSIA_CAPTURES=<dossier>).
const capturer = async (nom) => {
  const dossier = process.env.OBSIA_CAPTURES;
  if (!dossier) return;
  fs.mkdirSync(dossier, { recursive: true });
  const rep = await s("Page.captureScreenshot", { format: "png" });
  fs.writeFileSync(`${dossier}/${nom}.png`, Buffer.from(rep.data, "base64"));
};

const url = process.argv[2];
const { s, evaluer, fermer } = await ouvrirNavigateur();
const passer = (texte) => JSON.stringify(texte);
try {
  await s("Page.navigate", { url });
  await attendre(2500);

  // -- le rendu, cellule par cellule --------------------------------------
  const rendu = await evaluer(`(() => {
    const h = reponseEnHtml(${passer(`Avant.
| Élément | Quantité |
|:--------|---------:|
| vis | 12 |
| boulon | 300 |
Après.`)});
    const zone = document.createElement("div");
    zone.innerHTML = h;
    const table = zone.querySelector("table");
    const ths = [...((table && table.querySelectorAll("th")) || [])];
    const tds = [...((table && table.querySelectorAll("td")) || [])];
    return {
      tablePresente: !!table,
      entetes: ths.map((t) => t.textContent),
      // 2026-12-11 : la réponse est rendue dans un conteneur .reponse-md (le
      // Markdown complet) ; le texte d'avant et d'après se lit à l'intérieur,
      // en premier et dernier enfant, comme il se lisait dans la zone.
      caseAvant: ((zone.querySelector(".reponse-md") || zone).firstChild.textContent || "").trim(),
      caseApres: ((zone.querySelector(".reponse-md") || zone).lastChild.textContent || "").trim(),
      alinEments: ths.concat(tds).map((c) => c.style.textAlign),
      lignesCorps: table ? table.querySelectorAll("tbody tr").length : 0,
      boulon: tds.filter((t) => t.textContent === "boulon").length,
    };
  })()`);
  emettre({ scenario: "rendu", ...rendu });

  // -- l'échappement : aucune injection -----------------------------------
  const injection = await evaluer(`(() => {
    const h = reponseEnHtml(${passer("| a | b |\n|---|---|\n| <script>vol('x')</" + "script> | <img onerror=vol('y') src=x> |")});
    const zone = document.createElement("div");
    zone.innerHTML = h;
    document.body.appendChild(zone);
    const executes = [...zone.querySelectorAll("script")].length;
    const imagesPiegees = [...zone.querySelectorAll("img[onerror]")].length;
    const cellule = zone.querySelector("td");
    const enClair = cellule ? cellule.textContent : "";
    zone.remove();
    return { scriptsInjectes: executes, imagesPiegees: imagesPiegees, enClair };
  })()`);
  emettre({ scenario: "injection", ...injection });

  // -- le streaming : tant que la ligne de séparation n'est pas arrivée -----
  const streaming = await evaluer(`(() => {
    const avant = reponseEnHtml(${passer("| fichier | taille |")});
    const apres = reponseEnHtml(${passer("| fichier | taille |\n|---|---|\n| n.log | 12 Ko |")});
    const zone = document.createElement("div");
    zone.innerHTML = avant;
    return { resteTexte: !zone.querySelector("table") && avant.includes("| fichier |"),
             texteBrut: !zone.querySelector("table"),
             devientTable: apres.includes("<table>") && apres.includes("<thead>") };
  })()`);
  emettre({ scenario: "streaming", ...streaming });

  // -- la barre échappée d'une cellule ------------------------------------
  const barres = await evaluer(`(() => {
    const h = reponseEnHtml(${passer("| a | b |\n|---|---|\n| x\\|y | z |")});
    const zone = document.createElement("div");
    zone.innerHTML = h;
    const tds = [...zone.querySelectorAll("td")];
    return { uneSeuleBarre: tds.length === 2, premiere: tds[0] ? tds[0].textContent : "",
             barreEncoreLa: (tds[0] ? tds[0].textContent : "").includes("|") };
  })()`);
  emettre({ scenario: "barres", ...barres });

  // -- dans le fil, sur grand écran puis sur téléphone ---------------------
  for (const ecran of ["bureau", "telephone"]) {
    // Un grand écran affirmé : le viewport implicite du Chromium sans
    // interface est trop bas pour que la bulle y tienne entière.
    await s("Emulation.setDeviceMetricsOverride", ecran === "telephone"
      ? { width: 390, height: 844, deviceScaleFactor: 1, mobile: true }
      : { width: 1600, height: 900, deviceScaleFactor: 1, mobile: false });
    const colonnes = [...Array(12).keys()].map((i) => `col ${i + 1}`).join(" | ");
    const corps = ["a", "b"].map((p) => `| ${[...Array(12).keys()].map((i) => `${p}${i}`).join(" | ")} |`)
      + "\n| anniversaireanticonstitutionnel | une phrase bien plus large que la colonne, qui se replie par mots |";
    const reponse = `Voici le tableau :\n| ${colonnes} |\n|${" --- |".repeat(12)}\n${corps}\nEt la suite.`;
    const tour = JSON.stringify({ reponse, termine: true, agent: "assistant" });
    // Le fil doit être à l'écran, pas sous le tiroir des modules : la capture
    // ne prouve rien d'un tableau rendu derrière un panneau ouvert. La classe
    // « ouvert » part quand la page accorde ses panneaux — on l'attend.
    const tiroirFerme = await evaluer(`(async () => {
      const t = document.getElementById("tiroirs");
      if (t && t.classList.contains("ouvert")) {
        const f = document.getElementById("fermer-tiroir");
        if (f) f.click();
      }
      for (let i = 0; i < 40; i++) {
        const t2 = document.getElementById("tiroirs");
        if (!t2 || !t2.classList.contains("ouvert")) return { ferme: true };
        await new Promise((r) => setTimeout(r, 50));
      }
      return { ferme: !document.getElementById("tiroirs").classList.contains("ouvert") };
    })()`);
    const initial = await evaluer(`document.getElementById("tache").innerHTML`);
    const mesure = await evaluer(`(() => {
      const html = rendreTour(${tour}, 0, "assistant");
      document.getElementById("tache").innerHTML = html;
      const tache = document.getElementById("tache");
      const cadre = tache.querySelector(".tableau-md");
      const table = tache.querySelector("table");
      const bulle = tache.querySelector(".bulle-agent");
      bulle.scrollIntoView({ block: "center" });
      const r = bulle.getBoundingClientRect();
      const geo = {
        tablePresente: !!table,
        teteTh: table ? table.querySelectorAll("th").length : 0,
        lignesTd: table ? table.querySelectorAll("tbody tr").length : 0,
        cadreScrollable: !!cadre && cadre.scrollWidth > cadre.clientWidth,
        // La bulle du fil est réellement à l'écran, aucun panneau par-dessus.
        filVisible: r.top >= 0 && r.bottom <= innerHeight && r.right <= innerWidth && r.left >= 0 && tache.offsetParent !== null,
      };
      if (cadre && r) {
        const c = cadre.getBoundingClientRect();
        geo.cadreDansLeFil = c.right <= Math.ceil(r.right) + 1;
        geo.filDansLEcran = r.right <= Math.ceil(innerWidth) + 1;
        geo.bordDroit = Math.round(c.right);
      }
      if (cadre && table) {
        // Le tableau prend sa largeur naturelle : plus large que son cadre,
        // c'est lui qui défile — pas les colonnes qui s'écrasent.
        geo.tablePlusLargeQueCadre = table.getBoundingClientRect().width > cadre.getBoundingClientRect().width + 1;
        // Aucun en-tête plié : une seule ligne chacun, la colonne garde son
        // mot. (2026-11-16, correctif : la bulle hérite de sa césure à
        // « anywhere », le tableau ne doit pas en hériter lettre par lettre.)
        const hauteurLigne = parseFloat(getComputedStyle(table).lineHeight) || 18;
        geo.entetesUneLigne = [...table.querySelectorAll("th")]
          .every((th) => th.getBoundingClientRect().height <= hauteurLigne * 1.6);
        // Une cellule garde son mot le plus long entier :_mesuré contre une
        // portée de la même police, posée hors écran.
        const mesurer = (texte, fonte) => {
          const sonde = document.createElement("span");
          sonde.style.font = fonte; sonde.style.position = "absolute"; sonde.style.visibility = "hidden";
          sonde.textContent = texte; document.body.appendChild(sonde);
          const w = sonde.getBoundingClientRect().width; sonde.remove(); return w;
        };
        const motLong = "anniversaireanticonstitutionnel";
        const multiMots = "une phrase bien plus large que la colonne, qui se replie par mots";
        const fonte = getComputedStyle(table.querySelector("td") || table).font;
        const longDe = mesurer(motLong, fonte);
        const largeDe = mesurer(multiMots, fonte);
        const tdLong = [...table.querySelectorAll("td")].find((td) => td.textContent === motLong);
        // La cellule du mot long : le mot entier tient dans sa largeur.
        geo.motLongEntier = !!tdLong && tdLong.getBoundingClientRect().width + 0.5 >= longDe
          && tdLong.scrollHeight <= tdLong.clientHeight + 1;
        // La cellule multi-mots : ses mots sont entiers. À sa largeur
        // naturelle, elle reste sur une ligne aussi large que son texte ;
        // si une contrainte la replie, chaque mot l'est resté — la cellule
        // n'est jamais plus étroite que son mot le plus long.
        const tdMots = [...table.querySelectorAll("td")].find((td) => td.textContent === multiMots);
        const motsDe = Math.max(...multiMots.split(" ").map((m) => mesurer(m, fonte)));
        geo.motsEntiers = !!tdMots
          && ((tdMots.getBoundingClientRect().height <= hauteurLigne * 1.6
               && tdMots.getBoundingClientRect().width + 1 >= largeDe)
              || (tdMots.getBoundingClientRect().height > hauteurLigne * 1.6
                  && tdMots.getBoundingClientRect().width + 1 >= motsDe));
      }
      return geo;
    })()`);
    // Le tiroir était-il vraiment fermé quand la mesure et la capture ont eu
    // lieu — la preuve d'un fil visible, pas seulement d'un DOM rendu.
    mesure.tiroirFerme = tiroirFerme.ferme;
    // Sur téléphone, la capture montre le défilement : le cadre est décalé
    // quelque part au milieu, la barre horizontale n'étant pas parlante tête
    // nulle sur une machine sans interface.
    if (ecran === "telephone") {
      await evaluer(`(() => { const c = document.querySelector("#tache .tableau-md"); if (c) c.scrollLeft = 80; })()`);
    }
    // La preuve : le tableau rendu, dans le fil de l'écran mesuré.
    await capturer(`${ecran}-tableau-markdown`);
    // Le fil reprend son contenu : la page reste celle de l'ouverture.
    await evaluer(`(() => { document.getElementById("tache").innerHTML = ${JSON.stringify(initial)}; })()`);
    emettre({ scenario: `${ecran}:fil`, ...mesure });
  }
} finally {
  fermer();
}
