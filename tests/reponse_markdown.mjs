// La réponse d'un agent rendue depuis son Markdown (2026-12-11) : mesurée
// dans un vrai Chromium, fonctions du fil appelées telles quelles. Les
// charges passent par JSON.stringify, retours à la ligne compris.

import fs from "node:fs";
import { attendre, emettre, ouvrirNavigateur } from "./chromium.mjs";

const url = process.argv[2];
const { s, evaluer, fermer } = await ouvrirNavigateur();
const passer = (texte) => JSON.stringify(texte);
const capturer = async (nom) => {
  const dossier = process.env.OBSIA_CAPTURES;
  if (!dossier) return;
  fs.mkdirSync(dossier, { recursive: true });
  const rep = await s("Page.captureScreenshot", { format: "png" });
  fs.writeFileSync(`${dossier}/${nom}.png`, Buffer.from(rep.data, "base64"));
};

const REPONSE = [
  "## Plan",
  "C'est **important**, *vraiment*, et ~~ancien~~ est retiré.",
  "Lance `npm test` d'abord.",
  "Une ligne,",
  "puis la suivante.",
  "",
  "- un",
  "- deux",
  "  - deux bis",
  "",
  "3. troisième",
  "4. quatrième",
  "",
  "- [ ] à faire",
  "- [x] fait",
  "",
  "> Une citation.",
  "",
  "---",
  "",
  "### Détail",
  "Voir [la doc](https://exemple.org/doc) ou https://exemple.org/a.",
  "",
  "```bash",
  "$ ls -la",
  "$ echo **pas gras**",
  "```",
].join("\n");

try {
  await s("Page.navigate", { url });
  await attendre(2500);

  const rendu = await evaluer(`(() => {
    const zone = document.createElement("div");
    zone.innerHTML = reponseEnHtml(${passer(REPONSE)});
    document.body.appendChild(zone);
    const tous = (q) => [...zone.querySelectorAll(q)];
    const horsCode = [...zone.querySelectorAll(".reponse-md > :not(.bloc-code)")].map((e) => e.textContent).join("\\n");
    const signes = ["**", "##", "\`\`\`", "~~", "](", "> ", "- [", "---"].filter((x) => horsCode.includes(x));
    const res = {
      signesRestants: signes,
      titres: tous(".titre-md").map((e) => e.textContent),
      gras: tous("p strong").map((e) => e.textContent),
      italique: tous("p em").map((e) => e.textContent),
      barre: tous("del").map((e) => e.textContent),
      codeEnLigne: tous("p code").map((e) => e.textContent),
      puces: tous("ul > li").filter((li) => !li.querySelector(".case-md")).length,
      imbriquee: tous("li > ul").length,
      olStart: (zone.querySelector("ol") || { getAttribute: () => null }).getAttribute("start"),
      cases: tous(".case-md").map((e) => e.textContent),
      citation: (zone.querySelector("blockquote") || {}).textContent,
      filets: tous("hr").length,
      paragraphes: tous("p").length,
      br: tous("p br").length,
      liens: tous("a").map((a) => [a.textContent, a.getAttribute("href")]),
      relsSurs: tous("a").every((a) => a.rel.includes("noopener") && a.rel.includes("noreferrer") && a.target === "_blank"),
      langue: (zone.querySelector(".bloc-code-langue") || {}).textContent,
      code: (zone.querySelector(".bloc-code code") || {}).textContent,
      boutonCopier: (zone.querySelector("[data-copier-code]") || {}).textContent,
    };
    zone.remove();
    return res;
  })()`);
  emettre({ scenario: "rendu", ...rendu });

  // Un lien dont le libellé ou l'adresse porte du code ou un caractère
  // échappé ; les derniers tentent de sortir de l'attribut par l'adresse.
  const LIENS = [
    "[`niveaux.py`](https://exemple.org/x)",
    "[le **`b`** de `a`](https://exemple.org/y)",
    "[mon\\_fichier](https://exemple.org/mon\\_fichier)",
    "[`<img src=x onerror=vol(5)>`](https://exemple.org/z)",
    "[piège](https://exemple.org/`\" onmouseover=\"vol(6)\" x=\"`)",
  ];
  const liensCode = await evaluer(`(() => {
    const zone = document.createElement("div");
    zone.innerHTML = reponseEnHtml(${passer(LIENS.join("\n\n"))});
    const res = {
      liens: [...zone.querySelectorAll("a")].map((a) => [a.innerHTML, a.getAttribute("href")]),
      attributs: [...new Set([...zone.querySelectorAll("a")].flatMap((a) => a.getAttributeNames()))].sort(),
      images: zone.querySelectorAll("img").length,
    };
    return res;
  })()`);
  emettre({ scenario: "liens-code", ...liensCode });

  const imbrique = await evaluer(`(() => {
    const zone = document.createElement("div");
    zone.innerHTML = reponseEnHtml(${passer("<https://exemple.org/a[x](https://exemple.org/b)>\n\n<https://exemple.org/c`d`>")});
    return { liens: [...zone.querySelectorAll("a")].map((a) => [a.innerHTML, a.getAttribute("href")]) };
  })()`);
  emettre({ scenario: "lien-dans-adresse", ...imbrique });

  const hostile = "**<img src=x onerror=vol(1)>** et <script>vol(2)</" + "script>\n[clic](javascript:vol(3))\n\`<b>x</b>\`\n\`\`\`\n<script>vol(4)</" + "script>\n\`\`\`";
  const injection = await evaluer(`(() => {
    window.vol = () => { window.vole = true; };
    const zone = document.createElement("div");
    zone.innerHTML = reponseEnHtml(${passer(hostile)});
    document.body.appendChild(zone);
    const res = {
      scripts: zone.querySelectorAll("script").length,
      images: zone.querySelectorAll("img").length,
      liensJs: [...zone.querySelectorAll("a")].filter((a) => /javascript/i.test(a.getAttribute("href") || "")).length,
      enClair: zone.textContent.includes("<img src=x onerror=vol(1)>") && zone.textContent.includes("<script>vol(2)"),
    };
    zone.remove();
    return res;
  })()`);
  emettre({ scenario: "injection", ...injection });

  const intact = await evaluer(`(() => {
    const zone = document.createElement("div");
    zone.innerHTML = reponseEnHtml("mon_fichier_test.py et 2 * 3 * 4 = 24");
    return { texte: zone.textContent, em: zone.querySelectorAll("em, strong").length };
  })()`);
  emettre({ scenario: "intact", ...intact });

  const streaming = await evaluer(`(() => {
    const zone = document.createElement("div");
    zone.innerHTML = reponseEnHtml("Tape :\\n\`\`\`sh\\ngit status");
    return { blocs: zone.querySelectorAll(".bloc-code").length, code: (zone.querySelector(".bloc-code code") || {}).textContent };
  })()`);
  emettre({ scenario: "streaming", ...streaming });

  // Copier, dans le fil : le presse-papiers est remplacé par un témoin.
  const copier = await evaluer(`(async () => {
    window.__copie = null;
    Object.defineProperty(navigator, "clipboard", { configurable: true, value: { writeText: (t) => { window.__copie = t; return Promise.resolve(); } } });
    const tache = document.getElementById("tache");
    tache.innerHTML = rendreTour(${passer({ reponse: REPONSE, termine: true, agent: "assistant" })}, 0, "assistant");
    const b = tache.querySelector("[data-copier-code]");
    b.click();
    await new Promise((r) => setTimeout(r, 100));
    return { copie: window.__copie, libelle: b.textContent };
  })()`);
  emettre({ scenario: "copier", ...copier });

  const question = "Quel thème veux-tu ?\n\n1. Garder le thème **Bleu**\n2. Passer au thème `OBSIA`\n3. Essayer Violet";
  const choix = await evaluer(`(async () => {
    const tache = document.getElementById("tache");
    let envois = 0;
    const fetchAvant = window.fetch;
    window.fetch = (...a) => { if (String(a[1] && a[1].method).toUpperCase() === "POST") envois += 1; return fetchAvant(...a); };
    const rendre = (tour, etat) => { const avant = dernierEtat; dernierEtat = etat; const h = rendreTour(tour, 0, "assistant"); dernierEtat = avant; return h; };
    tache.innerHTML = rendre({ reponse: ${passer(question)}, termine: true, agent: "assistant" }, { tours: [{}] });
    const boutons = [...tache.querySelectorAll("[data-choix]")];
    document.getElementById("instruction").value = "";
    boutons[1].click();
    await new Promise((r) => setTimeout(r, 100));
    const saisie = document.getElementById("instruction").value;
    window.fetch = fetchAvant;
    const compter = (h) => { const z = document.createElement("div"); z.innerHTML = h; return z.querySelectorAll("[data-choix]").length; };
    const res = {
      boutons: boutons.map((b) => b.textContent),
      saisie, envois,
      sansQuestion: compter(rendre({ reponse: "Les étapes :\\n\\n1. Lire\\n2. Écrire", termine: true }, { tours: [{}] })),
      enCours: compter(rendre({ reponse: ${passer(question)}, termine: false }, { tours: [{}] })),
      passe: compter(rendre({ reponse: ${passer(question)}, termine: true }, { tours: [{}, {}] })),
    };
    document.getElementById("instruction").value = "";
    return res;
  })()`);
  emettre({ scenario: "choix", ...choix });

  const voix = await evaluer(`(() => {
    const t = texteAEcouter(${passer(REPONSE + "\n\n| a | b |\n|---|---|\n| 1 | 2 |")});
    return { texte: t, signes: ["**", "##", "\`\`\`", "~~", "](", "|", "---"].filter((x) => t.includes(x)) };
  })()`);
  emettre({ scenario: "voix", ...voix });

  await s("Emulation.setDeviceMetricsOverride", { width: 390, height: 844, deviceScaleFactor: 1, mobile: true });
  await attendre(400);
  const longue = REPONSE + "\n\n```\n" + "docker compose -f /un/chemin/assez/long/docker-compose.yml up -d --remove-orphans --force-recreate" + "\n```\n\n" + question;
  const tel = await evaluer(`(async () => {
    const t = document.getElementById("tiroirs");
    if (t && t.classList.contains("ouvert")) { const f = document.getElementById("fermer-tiroir"); if (f) f.click(); }
    await new Promise((r) => setTimeout(r, 300));
    const tache = document.getElementById("tache");
    const avant = dernierEtat; dernierEtat = null;
    tache.innerHTML = rendreTour(${passer({ reponse: longue, termine: true, agent: "assistant" })}, 0, "assistant");
    dernierEtat = avant;
    const blocs = [...tache.querySelectorAll(".bloc-code pre")];
    const large = blocs[blocs.length - 1];
    const bulle = tache.querySelector(".bulle-agent");
    const choix = tache.querySelector("[data-choix]");
    const copier = tache.querySelector("[data-copier-code]");
    tache.querySelector(".titre-md").scrollIntoView({ block: "start" });
    return {
      blocDefile: !!large && large.scrollWidth > large.clientWidth,
      bulleDansLEcran: !!bulle && bulle.getBoundingClientRect().right <= innerWidth + 1 && document.documentElement.scrollWidth <= innerWidth + 1,
      copierHaut: copier ? Math.round(copier.getBoundingClientRect().height) : 0,
      choixHaut: choix ? Math.round(choix.getBoundingClientRect().height) : 0,
    };
  })()`);
  await capturer("telephone-reponse-markdown");
  await evaluer(`document.querySelector("#tache .choix-reponse").scrollIntoView({ block: "end" })`);
  await capturer("telephone-reponse-markdown-choix");
  emettre({ scenario: "telephone", ...tel });
} finally {
  await fermer();
}
