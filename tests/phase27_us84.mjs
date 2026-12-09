// US-84 (phase 27) : le fil en bulles, mesuré dans Chromium.
// Usage : node tests/phase27_us84.mjs <url avec jeton> <id session> <largeur>
import { attendre, emettre, ouvrirNavigateur } from "./chromium.mjs";

const [url, idSession, largeur] = process.argv.slice(2);
const n = await ouvrirNavigateur();
try {
  await n.s("Emulation.setDeviceMetricsOverride", { width: +largeur, height: 900, deviceScaleFactor: 1, mobile: +largeur < 600 });
  await n.s("Page.navigate", { url });
  await attendre(1500);
  await n.evaluer(`choisirSession(${JSON.stringify(idSession)})`);
  await attendre(1500);
  emettre({ scenario: `${largeur}`, ...(await n.evaluer(`(() => {
    const tache = document.getElementById("tache").getBoundingClientRect();
    const r = (e) => { const b = e.getBoundingClientRect(); return { g: Math.round(b.left), d: Math.round(b.right), h: Math.round(b.top) }; };
    const vous = [...document.querySelectorAll("#tache .bulle-vous")];
    const agent = [...document.querySelectorAll("#tache .bulle-agent")];
    return {
      fil: { g: Math.round(tache.left), d: Math.round(tache.right) },
      vous: vous.map((e) => ({ ...r(e), texte: e.querySelector(".bulle-texte").textContent, qui: e.querySelector(".qui").textContent })),
      agent: agent.map((e) => ({ ...r(e), qui: e.querySelector(".panel-head").textContent, texte: e.querySelector(".panel-body").textContent })),
      largeurPage: document.documentElement.scrollWidth,
      // Relecture PR #102 : l'échappement et le tour délégué, rendus par
      // rendreTour lui-même.
      echappe: (() => { const d = document.createElement("div");
        d.innerHTML = rendreTour({ instruction: "a < b & c <b>gras</b>", reponse: "x", termine: true, horodatage: 0 }, 0, "assistant");
        return { texte: d.querySelector(".bulle-vous .bulle-texte").textContent, balise: !!d.querySelector(".bulle-vous b") }; })(),
      delegue: (() => { const d = document.createElement("div");
        d.innerHTML = rendreTour({ instruction: "compte les fichiers", agent: "aide", reponse: "3", termine: true, horodatage: 0 }, 0, "assistant");
        return { vous: !!d.querySelector(".bulle-vous"), demande: (d.querySelector(".demande-deleguee .qui") || {}).textContent || "",
                 texte: (d.querySelector(".demande-deleguee .bulle-texte") || {}).textContent || "" }; })(),
      groupes: [...document.querySelectorAll('#tache [role="group"]')].map((e) => e.getAttribute("aria-label")),
      // DESIGN §1 bis (2026-12-08) : où tombe, dans le fil réel, ce qui n'est
      // pas votre parole — la consigne d'un tour délégué, un compte rendu.
      horsVous: (() => { const zone = document.getElementById("tache");
        const d = document.createElement("div"); d.style.display = "contents";
        d.innerHTML = rendreTour({ instruction: "compte les fichiers", agent: "aide", reponse: "3", termine: true, horodatage: 0 }, 0, "assistant")
          + rendreTour({ instruction: "compte rendu", reveil: { tache: "lire" }, reponse: "ok", termine: true, horodatage: 0 }, 1, "assistant");
        zone.appendChild(d);
        const mesure = (sel) => { const e = d.querySelector(sel); return e ? r(e) : null; };
        const out = { delegue: mesure(".demande-deleguee"), reveil: mesure(".bulle-reveil") };
        d.remove(); return out; })(),
    };
  })()`)) });
} finally {
  n.fermer();
}
