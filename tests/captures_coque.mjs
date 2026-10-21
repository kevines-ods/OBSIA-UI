// Captures de la coque (tranche F) pour docs/design/captures — produites depuis
// l'application réelle. Usage : node tests/captures_coque.mjs <url> <dossier>
import fs from "node:fs";
import path from "node:path";
import { attendre, ouvrirNavigateur } from "./chromium.mjs";

const [url, dossier] = process.argv.slice(2);
const n = await ouvrirNavigateur();
const capture = async (nom) => {
  const { data } = await n.s("Page.captureScreenshot", { format: "png" });
  fs.writeFileSync(path.join(dossier, nom), Buffer.from(data, "base64"));
};
try {
  for (const [largeur, hauteur, mobile] of [[2560, 1300, false], [1920, 1080, false], [1280, 800, false], [390, 844, true]]) {
    await n.s("Emulation.setDeviceMetricsOverride", { width: largeur, height: hauteur, deviceScaleFactor: mobile ? 2 : 1, mobile });
    await n.s("Page.navigate", { url });
    await attendre(1500);
    if (!mobile) {
      await n.evaluer(`document.getElementById("bouton-mcp").click()`);
      await attendre(500);
      await n.evaluer(`document.getElementById("bouton-fichiers").click()`);
      await attendre(800);
      await capture(`coque-${largeur}.png`);
    } else {
      await capture(`coque-${largeur}.png`);
      await n.evaluer(`document.getElementById("bouton-conversations").click()`);
      await attendre(400);
      await capture(`coque-${largeur}-tiroir.png`);
    }
  }
} finally {
  n.fermer();
}
