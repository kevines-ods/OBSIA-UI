// La carte d'accord, au téléphone (2026-12-27) : ce qui se voit sans déplier,
// la commande repliée, et rien de l'agent rendu en HTML.
// Usage : node tests/carte_lisible.mjs <url> ; OBSIA_CAPTURES=<dossier> garde les images.
import fs from "node:fs";
import path from "node:path";
import { attendre, attendreQue, emettre, ouvrirNavigateur } from "./chromium.mjs";

const [url] = process.argv.slice(2);
const douze = ["cd /srv/site", ...Array.from({ length: 10 }, (_, i) => `echo "étape ${i + 1} MARQUE_DE_COMMANDE"`), "ssh pve systemctl restart web"].join("\n");
const attente = (plus) => ({ agent: "batisseur", instruction: "vas-y", reponse: "Je m'en occupe.", termine: false,
  permission: { id: "p", statut: "en_attente", genre: "execute", chemins: [], niveau: "autonome", motif: "", explication: "", consequences: [], ...plus } });
const CARTES = {
  commande: attente({ titre: douze, commande: douze, explication: "Redémarrer le service web",
    motif: "la commande agit sur une autre machine, « pve »", consequences: ["Un service ou une machine peut changer ou s'arrêter."] }),
  hostile: attente({ titre: "x", commande: "echo a", commande_longueur: 60000, explication: "<img src=x onerror=alert(1)> rien de grave",
    motif: "la commande supprime « <img src=y> »", consequences: ["<img src=z>"] }),
  "sans-explication": attente({ titre: "ls", commande: "ls", niveau: "confiance" }),
  fichier: attente({ titre: "Écrire une note", genre: "edit", chemins: ["EN-VRAC/note.md"], apercu: "ligne 1\nligne 2", niveau: "prudent" }),
  "sous-agent": { agent: "batisseur", instruction: "délègue", reponse: "…", termine: false,
    sous_agent: { id: "sa", statut: "en_cours", appelant: "batisseur", tache: "pousser", niveau: "autonome", evenements: [],
      ecritures: [{ id: "cmd-1", genre: "commande", chemin: douze, explication: "Pousser la branche", zone: "terminal", etat: "attente",
        motif: "la commande agit sur une autre machine, « <img src=q> »", consequences: ["Un service peut s'arrêter."] },
        { id: "cmd-2", genre: "commande", chemin: "ls", explication: "Lister", zone: "terminal", etat: "accordee",
          motif: "", consequences: ["CONSEQUENCE_PASSEE"] }] } },
  "sous-agent-version": { agent: "batisseur", instruction: "délègue", reponse: "…", termine: false,
    sous_agent: { id: "sv", statut: "proposee", appelant: "batisseur", tache: "relire", version_id: "v2",
      origine_version: "Version réglée pour « contradicteur » <img src=v>", evenements: [], ecritures: [],
      versions: [{ id: "v1", nom: "un", agent: "contradicteur", outil: "openai_compat", mcp: [], niveau: "confiance", lancable: true, raison: "" },
        { id: "v2", nom: "deux", agent: "contradicteur", outil: "openai_compat", mcp: [], niveau: "confiance", lancable: true, raison: "" }] } },
};
// Le bouton se touche-t-il vraiment, la carte amenée à l'écran ?
const TOUCHER = `(() => {
  const b = document.querySelector('#tache .action-card [data-decision="accepter"]');
  if (!b) return null;
  b.closest(".action-card").scrollIntoView({ block: "center" });
  const r = b.getBoundingClientRect();
  return b.contains(document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2));
})()`;
const MESURE = `(() => {
  const carte = document.querySelector("#tache .action-card");
  if (!carte) return { texte: "" };
  const pli = [...carte.querySelectorAll("details")].find((d) => d.querySelector("summary").textContent.includes("commande"));
  return { texte: carte.innerText, images: carte.querySelectorAll("img").length, version: carte.querySelector("select")?.value ?? null, hauteur: Math.round(carte.getBoundingClientRect().height),
    pli: pli ? { ouvert: pli.open, libelle: pli.querySelector("summary").textContent } : null,
    boutons: [...carte.querySelectorAll("button")].filter((b) => !b.closest("details")).map((b) => b.textContent.trim()) };
})()`;

const n = await ouvrirNavigateur();
try {
  await n.s("Emulation.setDeviceMetricsOverride", { width: 390, height: 844, deviceScaleFactor: 2, mobile: true });
  await n.s("Emulation.setTouchEmulationEnabled", { enabled: true, maxTouchPoints: 5 });
  await n.s("Emulation.setEmulatedMedia", { features: [{ name: "prefers-color-scheme", value: "dark" }] });
  await n.s("Page.navigate", { url });
  if (!await attendreQue(n.evaluer, `typeof rendreTache === "function" && !!document.getElementById("tache")`)) throw new Error("la page ne s'est pas amorcée");
  await attendre(1200);
  await n.evaluer(`document.getElementById("onglet-fil").click()`);
  await attendre(400);
  const capturer = async (nom) => {
    if (!process.env.OBSIA_CAPTURES) return;
    await n.evaluer(`document.querySelector("#tache .action-card").scrollIntoView({ block: "center" })`);
    await attendre(200);
    const { data } = await n.s("Page.captureScreenshot", { format: "png" });
    fs.writeFileSync(path.join(process.env.OBSIA_CAPTURES, `carte-${nom}.png`), Buffer.from(data, "base64"));
  };
  for (const [nom, tour] of Object.entries(CARTES)) {
    const etat = JSON.stringify({ id: "s", agent: "batisseur", niveau: tour.permission?.niveau || "autonome", tours: [{ id: "t", ...tour }] });
    await n.evaluer(`dernierEtat = ${etat}; rendreTache(dernierEtat)`);
    emettre({ scenario: nom, touchable: await n.evaluer(TOUCHER), ...(await n.evaluer(MESURE)) });
    await capturer(nom);
    if (nom === "sous-agent-version") {
      await n.evaluer(`(() => { const s = document.querySelector("#tache [data-sous-agent-version]"); s.value = "v1"; s.dispatchEvent(new Event("change", { bubbles: true })); })()`);
      await attendre(100);
      emettre({ scenario: "sous-agent-autre-version", ...(await n.evaluer(MESURE)) });
    }
    if (nom !== "commande") continue;
    const pli = `[...document.querySelectorAll("#tache .action-card details")].find((d) => d.querySelector("summary").textContent.includes("commande"))`;
    if (await n.evaluer(`!${pli}`)) continue;
    await n.evaluer(`${pli}.querySelector("summary").click()`);
    await attendre(100);
    const lignes = await n.evaluer(`${pli}.querySelector("pre").innerText.trim().split("\\n").length`);
    await capturer("commande-depliee");
    await n.evaluer(`rendreTache(dernierEtat)`);
    emettre({ scenario: "depliee", lignes, resteOuvert: await n.evaluer(`${pli}.open`) });
    await n.evaluer(`${pli}.querySelector("summary").click()`);
  }
} finally {
  n.fermer();
}
