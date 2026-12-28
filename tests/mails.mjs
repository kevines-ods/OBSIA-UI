// La carte d'un mail, au téléphone (P4, 2026-12-28) : à qui et quoi se lisent sans
// déplier, le texte est replié, et rien du mail ne devient du HTML.
// Usage : node tests/mails.mjs <url> <cartes.json> ; OBSIA_CAPTURES=<dossier> garde les images.
import fs from "node:fs";
import path from "node:path";
import { attendre, attendreQue, emettre, ouvrirNavigateur } from "./chromium.mjs";

const [url, fichier] = process.argv.slice(2);
const cartes = JSON.parse(fs.readFileSync(fichier, "utf-8"));
const MESURE = `(() => {
  const carte = document.querySelector("#tache .action-card");
  if (!carte) return { texte: "" };
  carte.scrollIntoView({ block: "center" });
  const b = carte.querySelector('[data-decision="accepter"]'), r = b.getBoundingClientRect(), pli = carte.querySelector("details");
  const vu = { texte: carte.innerText, images: carte.querySelectorAll("img").length, hauteur: Math.round(carte.getBoundingClientRect().height),
    touchable: b.contains(document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2)), ouvert: pli ? pli.open : null };
  return { ...vu, deplie: pli ? pli.querySelector("pre").textContent : "" };
})()`;

const n = await ouvrirNavigateur();
try {
  await n.s("Emulation.setDeviceMetricsOverride", { width: 390, height: 844, deviceScaleFactor: 2, mobile: true });
  await n.s("Emulation.setEmulatedMedia", { features: [{ name: "prefers-color-scheme", value: "dark" }] });
  await n.s("Page.navigate", { url });
  if (!await attendreQue(n.evaluer, `typeof rendreTache === "function" && !!document.getElementById("tache")`)) throw new Error("la page ne s'est pas amorcée");
  await attendre(1200);
  await n.evaluer(`document.getElementById("onglet-fil").click()`);
  await attendre(400);
  for (const [nom, permission] of Object.entries(cartes)) {
    const etat = JSON.stringify({ id: "s", agent: "assistant", niveau: permission.niveau, tours: [{ id: "t", agent: "assistant",
      instruction: "envoie le devis", reponse: "Voici.", termine: false, permission }] });
    await n.evaluer(`dernierEtat = ${etat}; rendreTache(dernierEtat)`);
    emettre({ scenario: nom, ...(await n.evaluer(MESURE)) });
    if (process.env.OBSIA_CAPTURES) {
      await attendre(200);
      const { data } = await n.s("Page.captureScreenshot", { format: "png" });
      fs.writeFileSync(path.join(process.env.OBSIA_CAPTURES, `mail-${nom}.png`), Buffer.from(data, "base64"));
    }
  }
} finally {
  n.fermer();
}
