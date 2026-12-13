// Les pièces jointes, dans la page (2026-12-13) : le « + » porte « Joindre ▾ »,
// le fichier choisi s'affiche en étiquette au-dessus de la saisie, part avec
// le message (son chemin y est ajouté), et un type refusé le dit sans rien
// envoyer. Usage : node tests/pieces_jointes_page.mjs <url avec jeton> <id session>
import { attendre, emettre, ouvrirNavigateur } from "./chromium.mjs";

const [url, idSession] = process.argv.slice(2);
const ETAT = `(() => {
  const e = document.getElementById("piece-jointe");
  const visible = (x) => !!x && x.getClientRects().length > 0;
  return {
    ligne: (() => { const l = document.getElementById("titre-joindre"); return l ? { texte: l.textContent.trim(), deplie: l.getAttribute("aria-expanded"), visible: visible(l) } : null; })(),
    // 2026-12-13, second retour de test Android : une seule entrée, dont le
    // champ natif est lui-même la zone touchée (posé, invisible, par-dessus).
    entree: (() => { const z = document.getElementById("zone-joindre"); const c = document.getElementById("champ-piece-jointe");
      if (!z || !c) return null; const rz = z.getBoundingClientRect(), rc = c.getBoundingClientRect();
      const centre = document.elementFromPoint(rz.left + rz.width / 2, rz.top + rz.height / 2);
      return { texte: z.textContent.trim(), visible: visible(z), hauteur: Math.round(rz.height),
               couvre: rc.width >= rz.width - 1 && rc.height >= rz.height - 1, auDoigt: centre === c,
               accept: c.getAttribute("accept"), cache: c.hidden }; })(),
    etiquette: visible(e) ? e.textContent.replace(/\\s+/g, " ").trim() : null,
    refus: (() => { const r = document.getElementById("refus"); return r && getComputedStyle(r).display !== "none" ? r.textContent.trim() : null; })(),
    saisie: document.getElementById("instruction").value,
  };
})()`;
const choisir = (nom, type, octets, champId = "champ-piece-jointe") => `(() => {
  const f = new File([new Uint8Array(${JSON.stringify(octets)})], ${JSON.stringify(nom)}, { type: ${JSON.stringify(type)} });
  const d = new DataTransfer(); d.items.add(f);
  const champ = document.getElementById(${JSON.stringify(champId)});
  champ.files = d.files; champ.dispatchEvent(new Event("change", { bubbles: true }));
})()`;
const PNG = [0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a, 0, 0, 0, 0];
const n = await ouvrirNavigateur();
try {
  await n.s("Emulation.setDeviceMetricsOverride", { width: 390, height: 844, deviceScaleFactor: 2, mobile: true });
  await n.s("Page.navigate", { url });
  await attendre(1800);
  await n.evaluer(`choisirSession(${JSON.stringify(idSession)})`);
  await attendre(1000);
  await n.evaluer(`document.getElementById("bouton-options").click()`);
  await attendre(300);
  emettre({ scenario: "ouvert", ...(await n.evaluer(ETAT)) });
  await n.evaluer(`document.getElementById("titre-joindre").click()`);
  await attendre(200);
  emettre({ scenario: "deplie", ...(await n.evaluer(ETAT)) });
  // Un type refusé : dit tout de suite, rien ne s'attache.
  await n.evaluer(choisir("outil.exe", "application/octet-stream", [0x4d, 0x5a]));
  await attendre(300);
  emettre({ scenario: "refuse", ...(await n.evaluer(ETAT)) });
  // Une capture : l'étiquette s'affiche ; ✕ l'ôte ; on la remet.
  await n.evaluer(choisir("capture.png", "image/png", PNG));
  await attendre(300);
  emettre({ scenario: "attachee", ...(await n.evaluer(ETAT)) });
  await n.evaluer(`document.getElementById("piece-jointe-oter").click()`);
  await attendre(200);
  emettre({ scenario: "otee", ...(await n.evaluer(ETAT)) });
  await n.evaluer(choisir("capture.png", "image/png", PNG));
  await attendre(200);
  await n.evaluer(`(() => { document.getElementById("instruction").value = "Regarde ça"; document.getElementById("bouton-lancer").click(); })()`);
  await attendre(2000);
  emettre({ scenario: "envoyee", ...(await n.evaluer(ETAT)) });
} finally {
  n.fermer();
}
