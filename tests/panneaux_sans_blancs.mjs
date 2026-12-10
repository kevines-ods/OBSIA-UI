// Les panneaux sans lignes vides (2026-12-10) : `.panel-body` garde les retours
// à la ligne (pre-wrap) ; l'indentation du gabarit HTML y devenait des lignes
// vides — ~54 px sous « Options » de Nouvelle session, ~430 px dans
// Fournisseurs, ~70 px dans Voix. Chaque panneau est ouvert au téléphone, ses
// <details> dépliés, et l'on additionne la hauteur rendue des nœuds texte faits
// seulement de blancs et d'au moins un retour à la ligne, là où ils comptent (pre).
// Usage : node tests/panneaux_sans_blancs.mjs <url>
import { attendre, emettre, ouvrirNavigateur } from "./chromium.mjs";

const [url] = process.argv.slice(2);
const n = await ouvrirNavigateur();
try {
  await n.s("Emulation.setDeviceMetricsOverride", { width: 390, height: 844, deviceScaleFactor: 1, mobile: true });
  await n.s("Page.navigate", { url });
  await attendre(1800);
  const ids = await n.evaluer(`[...document.querySelectorAll(".panel[id]")].map((e) => e.id)`);
  for (const id of ids) {
    emettre(await n.evaluer(`(async () => {
      const id = ${JSON.stringify(id)};
      const m = MODULES.find((x) => x.element === id);
      const ouvrir = () => {
        if (id === "nouvelle-session") return document.getElementById("bouton-nouvelle").click();
        if (m && m.entree) { const b = document.getElementById(m.bouton || "bouton-" + m.id); if (b) b.click(); return undefined; }
        if (m) basculerModule(m.id);
        return undefined;
      };
      ouvrir();
      await new Promise((r) => setTimeout(r, 1500));
      const el = document.getElementById(id);
      const ouvert = !!el && getComputedStyle(el).display !== "none";
      let blanc = 0; const ou = [];
      if (ouvert) {
        el.querySelectorAll("details").forEach((d) => { d.open = true; });
        const w = document.createTreeWalker(el, NodeFilter.SHOW_TEXT);
        while (w.nextNode()) {
          const t = w.currentNode;
          if (!/^\\s*$/.test(t.data) || !t.data.includes("\\n")) continue;
          // Hors pre, les blancs se fondent en une espace sur la ligne : rien à compter.
          if (!/pre/.test(getComputedStyle(t.parentElement).whiteSpace)) continue;
          const rg = document.createRange(); rg.selectNodeContents(t);
          const h = [...rg.getClientRects()].reduce((a, c) => a + c.height, 0);
          if (h > 0) { blanc += h; ou.push(t.parentElement.tagName + "#" + t.parentElement.id + "." + String(t.parentElement.className).split(" ")[0]); }
        }
      }
      // Fournisseurs : l'écart entre les favoris et la partie suivante venait
      // de ces lignes vides ; il doit rester, en marge.
      let ecart = null;
      if (ouvert && id === "fournisseurs") {
        const f = document.getElementById("favoris");
        ecart = Math.round(f.nextElementSibling.getBoundingClientRect().top - document.getElementById("bouton-ajouter-favori").getBoundingClientRect().bottom);
      }
      if (id === "nouvelle-session") document.getElementById("bouton-nouvelle").click();
      else if (ouvert && m && m.entree) document.getElementById("fermer-tiroir")?.click();
      await new Promise((r) => setTimeout(r, 300));
      return { panneau: id, ouvert, blanc: Math.round(blanc), ou: [...new Set(ou)].slice(0, 5), ecart };
    })()`));
  }
} finally {
  n.fermer();
}
