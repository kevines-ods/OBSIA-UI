// Régénère les icônes PNG de l'application installée depuis
// obsia_ui/static/icone.svg (DESIGN §1 bis, étape 4). À relancer quand le SVG
// change : node outils/generer-icones.mjs [dossier de sortie]
// Il demande le Chromium des épreuves (tests/chromium.mjs).
import { attendre, ouvrirNavigateur } from "../tests/chromium.mjs";
import { readFileSync, writeFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const ICI = dirname(fileURLToPath(import.meta.url));
const STATIQUE = join(ICI, "..", "obsia_ui", "static");
const sortie = process.argv[2] || STATIQUE;
const svg = readFileSync(join(STATIQUE, "icone.svg"), "utf8");
// Plein bord (masquable, iOS) : le carré arrondi du SVG est retiré et son
// dégradé passe au fond, jusqu'aux coins ; le logo tient dans les 80 % sûrs.
const FOND = /<rect x="0" y="0" width="240" height="240" rx="54" fill="url\(#fC\)"\/>/;
if (!FOND.test(svg)) throw new Error("icone.svg a changé : revoir le fond retiré pour les icônes plein bord");
const enDonnee = (texte) => "data:image/svg+xml;base64," + Buffer.from(texte).toString("base64");
const ICONES = [["icone-192.png", 192, false], ["icone-512.png", 512, false],
                ["icone-masquable-512.png", 512, true], ["apple-touch-icon.png", 180, true]];
const n = await ouvrirNavigateur();
try {
  for (const [nom, t, plein] of ICONES) {
    await n.s("Emulation.setDeviceMetricsOverride", { width: t, height: t, deviceScaleFactor: 1, mobile: false });
    await n.s("Emulation.setDefaultBackgroundColorOverride", { color: { r: 0, g: 0, b: 0, a: 0 } });
    const taille = plein ? Math.round(t * 0.8) : t;
    const src = enDonnee(plein ? svg.replace(FOND, "") : svg);
    const fond = plein ? "linear-gradient(135deg,#0e1f1a,#1e3d31)" : "transparent";
    const html = `<html><body style="margin:0;width:${t}px;height:${t}px;display:grid;place-items:center;background:${fond}"><img src="${src}" width="${taille}" height="${taille}"></body></html>`;
    await n.s("Page.navigate", { url: "data:text/html;base64," + Buffer.from(html).toString("base64") });
    await attendre(400);
    const r = await n.s("Page.captureScreenshot", { format: "png", clip: { x: 0, y: 0, width: t, height: t, scale: 1 } });
    writeFileSync(join(sortie, nom), Buffer.from(r.data, "base64"));
    console.log(`${nom} : ${t} × ${t}`);
  }
} finally {
  n.fermer();
}
