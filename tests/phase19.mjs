// Phase 19 — retours de test, série 2, dans un vrai Chromium.
// Ne juge rien : une ligne JSON par état, `test_phase19.py` compare.
//
// Usage : node tests/phase19.mjs <url avec jeton>

import { attendre, emettre, ouvrirNavigateur } from "./chromium.mjs";

const [url] = process.argv.slice(2);
if (!url) {
  console.error("usage : node tests/phase19.mjs <url>");
  process.exit(2);
}

let navigateur;
async function main() {
  navigateur = await ouvrirNavigateur();
  const { s, evaluer } = navigateur;

  // Ce qui part au serveur, relevé dans la page : c'est la seule façon de savoir
  // si « Annuler » a vraiment empêché la réinitialisation.
  const espion = `(() => {
    window.__envois = [];
    const vrai = window.fetch;
    window.fetch = (u, o) => { if (o && o.method === "POST") window.__envois.push(String(u)); return vrai(u, o); };
  })()`;

  for (const [largeur, hauteur, mobile] of [[390, 844, true], [1280, 800, false]]) {
    await s("Emulation.setDeviceMetricsOverride", { width: largeur, height: hauteur, deviceScaleFactor: 1, mobile });
    await s("Page.navigate", { url });
    await attendre(1500);
    const cle = mobile ? "telephone" : "bureau";

    // n°12, n°13, n°10, n°11 : ce que porte la page à l'ouverture.
    emettre({ scenario: `${cle}:page`,
      titre: await evaluer(`document.querySelector(".topbar h1").textContent.trim()`),
      corbeilleHaut: await evaluer(`!!document.querySelector(".topbar-actions #bouton-supprimer")`),
      crayonHaut: await evaluer(`!!document.querySelector(".topbar-actions #bouton-renommer")`),
      phraseEnvoi: await evaluer(`document.body.innerText.includes("Entrée ajoute une ligne")`),
      barre: await evaluer(`[...document.querySelectorAll("#barre-etat > *")].filter((e) => e.getBoundingClientRect().height > 0).map((e) => e.id || e.className)`),
      boutonRaz: await evaluer(`(() => { const b = document.getElementById("bouton-reinitialiser"); return b ? { texte: b.textContent.trim(), etiquette: b.getAttribute("aria-label") || "" } : null; })()`),
    });

    // n°9 : chaque panneau long se lit jusqu'en bas.
    for (const [bouton, panneau] of [["bouton-mcp", "mcp"], ["bouton-agents", "agents"], ["bouton-contexte", "contexte"]]) {
      await evaluer(`document.getElementById(${JSON.stringify(bouton)})?.click()`);
      await attendre(1500);
      const mesure = await evaluer(`(() => {
        const p = document.getElementById(${JSON.stringify(panneau)});
        if (!p) return null;
        const t = document.getElementById("tiroirs");
        // Le panneau est-il coupé ? Sa hauteur rendue doit couvrir son contenu.
        const coupe = p.scrollHeight - p.clientHeight;
        // Défiler jusqu'au bas du panneau, puis regarder si son dernier élément
        // est à l'écran.
        p.lastElementChild.scrollIntoView({ block: "end" });
        const r = p.lastElementChild.getBoundingClientRect();
        // Un panneau caché mesure 0 : il ne serait « jamais coupé » et son dernier
        // élément « à l'écran ». On exige donc qu'il soit réellement affiché.
        return { affiche: p.offsetHeight > 0 && r.height > 0, coupe, tiroirsDefile: t.scrollHeight > t.clientHeight, dernierVisible: r.bottom <= innerHeight + 1 && r.top >= 0 };
      })()`);
      emettre({ scenario: `${cle}:panneau:${panneau}`, mesure });
      await evaluer(`document.getElementById(${JSON.stringify(bouton)})?.click()`);
      await attendre(300);
    }

    // n°11 : la section Contexte de Configuration porte la bascule et le seuil.
    await evaluer(`document.getElementById("bouton-configuration").click()`);
    await attendre(200);
    emettre({ scenario: `${cle}:menu`,
      entrees: await evaluer(`[...document.querySelectorAll("#menu-configuration button")].filter((b) => b.getBoundingClientRect().height > 0).map((b) => b.textContent.trim())`) });
    await evaluer(`document.getElementById("bouton-contexte").click()`);
    await attendre(500);
    emettre({ scenario: `${cle}:contexte`,
      ouvert: await evaluer(`document.getElementById("contexte").offsetHeight > 0`),
      dedans: await evaluer(`["mode-complet", "mode-simple", "seuil", "bouton-seuil"].filter((id) => document.getElementById("contexte")?.contains(document.getElementById(id)))`) });

    // La bascule en simple, puis le retour en complet, par la même section.
    await evaluer(`document.getElementById("mode-simple").click()`);
    await attendre(400);
    await evaluer(`document.getElementById("bouton-configuration").click()`);
    await attendre(200);
    emettre({ scenario: `${cle}:menu-simple`,
      entrees: await evaluer(`[...document.querySelectorAll("#menu-configuration button")].filter((b) => b.getBoundingClientRect().height > 0).map((b) => b.textContent.trim())`) });
    await evaluer(`document.getElementById("bouton-contexte").click()`);
    await attendre(400);
    await evaluer(`document.getElementById("mode-complet").click()`);
    await attendre(400);
    emettre({ scenario: `${cle}:retour-complet`, mode: await evaluer(`document.body.dataset.mode`) });
    await evaluer(`document.getElementById("bouton-contexte").click()`);
    await attendre(300);

    // n°11 : la réinitialisation demande confirmation.
    await evaluer(espion);
    await evaluer(`(() => { window.__questions = []; window.confirm = (q) => { window.__questions.push(q); return false; }; document.getElementById("bouton-reinitialiser").click(); })()`);
    await attendre(800);
    emettre({ scenario: `${cle}:raz-annulee`,
      questions: await evaluer(`window.__questions`),
      envois: await evaluer(`window.__envois.filter((u) => u.includes("reinitialisation"))`) });
    await evaluer(`(() => { window.confirm = (q) => { window.__questions.push(q); return true; }; document.getElementById("bouton-reinitialiser").click(); })()`);
    await attendre(800);
    emettre({ scenario: `${cle}:raz-confirmee`,
      envois: await evaluer(`window.__envois.filter((u) => u.includes("reinitialisation"))`) });
  }
}

main()
  .catch((e) => { console.error(e.message); process.exitCode = 1; })
  .finally(() => navigateur?.fermer());
