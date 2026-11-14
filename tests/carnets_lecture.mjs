// Les carnets depuis les chantiers — tranche T2, la lecture (US-86, US-87),
// dans un vrai Chromium. Ne juge rien : une ligne JSON par mesure,
// `test_carnet_lecture_page.py` compare.
//
// Usage : node tests/carnets_lecture.mjs <url avec jeton> [dossier des captures]

import fs from "node:fs";
import path from "node:path";
import { attendre, emettre, ouvrirNavigateur } from "./chromium.mjs";

const [url, captures] = process.argv.slice(2);
if (!url) {
  console.error("usage : node tests/carnets_lecture.mjs <url avec jeton> [dossier des captures]");
  process.exit(2);
}

let navigateur;
async function main() {
  navigateur = await ouvrirNavigateur();
  const { s, evaluer, surEvenement } = navigateur;
  const erreurs = [];
  surEvenement((m) => {
    if (m.method === "Runtime.exceptionThrown") erreurs.push(m.params.exceptionDetails.text);
    if (m.method === "Runtime.consoleAPICalled" && m.params.type === "error") {
      erreurs.push((m.params.args || []).map((a) => a.value || a.description).join(" "));
    }
  });
  await s("Runtime.enable", {});
  const capturer = async (nom) => {
    if (!captures) return;
    const { data } = await s("Page.captureScreenshot", { format: "png" });
    fs.writeFileSync(path.join(captures, nom), Buffer.from(data, "base64"));
  };

  for (const [largeur, hauteur, mobile] of [[1920, 1080, false], [390, 844, true]]) {
    const suffixe = String(largeur);
    await s("Emulation.setDeviceMetricsOverride", { width: largeur, height: hauteur, deviceScaleFactor: 1, mobile });
    await s("Page.navigate", { url });
    await attendre(1800);
    if (mobile) {
      await evaluer(`document.getElementById("bouton-conversations").click()`);
      await attendre(300);
    }

    emettre({ scenario: `debord-${suffixe}`, ...(await evaluer(`(() => {
      const p = document.getElementById("panneau-gauche");
      const r = p.getBoundingClientRect();
      const hors = [...document.querySelectorAll("button[data-carnets]")].filter((b) => {
        const x = b.getBoundingClientRect(); return x.right > Math.min(r.right, innerWidth) + 1 || x.left < r.left - 1;
      }).length;
      return { deborde: p.scrollWidth > p.clientWidth + 1, iconesHors: hors, largeurPanneau: Math.round(r.width), viewport: innerWidth };
    })()`)) });
    emettre({ scenario: `boutons-${suffixe}`, ...(await evaluer(`(() => {
      const b = [...document.querySelectorAll("button[data-carnets]")];
      return { boutons: b.map((x) => ({ dossier: x.dataset.carnets, compte: x.querySelector(".compte").textContent, deplie: x.getAttribute("aria-expanded") })) };
    })()`)) });

    await evaluer(`document.querySelector('button[data-carnets="0-PROJETS/alpha"]').click()`);
    await attendre(200);
    emettre({ scenario: `liste-${suffixe}`, ...(await evaluer(`(() => {
      const ul = document.querySelector("ul.sous-carnets");
      return {
        deplie: document.querySelector('button[data-carnets="0-PROJETS/alpha"]').getAttribute("aria-expanded"),
        titres: ul ? [...ul.querySelectorAll("button[data-lire-carnet]")].map((x) => x.textContent) : [],
        carnets: ul ? [...ul.querySelectorAll("button[data-lire-carnet]")].map((x) => x.dataset.lireCarnet) : [],
      };
    })()`)) });
    // Ce qui est réellement au premier plan, au centre de la liste dépliée :
    // sur téléphone, ☰ doit passer au-dessus du tiroir.
    emettre({ scenario: `premier-plan-${suffixe}`, ...(await evaluer(`(() => {
      const b = document.querySelector("button[data-lire-carnet]").getBoundingClientRect();
      const el = document.elementFromPoint(b.left + b.width / 2, b.top + b.height / 2);
      return { atteignable: !!(el && el.closest("button[data-lire-carnet]")) };
    })()`)) });
    await capturer(`2026-11-14-carnets-t2-menu-${suffixe}.png`);

    for (const [nom, carnet] of [
      ["ligne", "0-PROJETS/alpha/carnets/2026-11-02-alpha-cadrage.md"],
      ["absente", "0-PROJETS/alpha/carnets/2026-11-01-alpha-libre.md"],
    ]) {
      await evaluer(`document.querySelector('button[data-carnets="0-PROJETS/alpha"]').getAttribute("aria-expanded") === "true" || document.querySelector('button[data-carnets="0-PROJETS/alpha"]').click()`);
      if (mobile) {
        await evaluer(`document.getElementById("panneau-gauche").classList.contains("ouvert-mobile") || document.getElementById("bouton-conversations").click()`);
        await attendre(200);
      }
      await evaluer(`document.querySelector('button[data-lire-carnet="${carnet}"]').click()`);
      await attendre(600);
      emettre({ scenario: `carnet-${nom}-${suffixe}`, ...(await evaluer(`(() => {
        const c = document.getElementById("carnet");
        const r = document.getElementById("tiroirs").getBoundingClientRect();
        const fil = document.getElementById("instruction").getBoundingClientRect();
        const bouton = document.getElementById("lancer-discussion-carnet");
        const etape = c.querySelector(".etape-en-cours");
        return {
          visible: c.style.display === "block" && r.width > 0,
          titre: (c.querySelector(".panel-head") || {}).textContent,
          etape: etape ? etape.textContent : null,
          absente: !!c.querySelector(".etape-absente"),
          corps: !!c.querySelector(".carnet-corps"),
          bouton: bouton ? { texte: bouton.textContent.trim(), inactif: bouton.disabled } : null,
          largeur: Math.round(r.width), gauche: Math.round(r.left), viewport: innerWidth,
          listeChantiersAussi: document.getElementById("chantiers").style.display === "block",
          filVisibleACote: fil.width > 0 && fil.right <= r.left + 2,
        };
      })()`)) });
      if (nom === "ligne") await capturer(`2026-11-14-carnets-t2-carnet-${suffixe}.png`);
    }

    await s("Input.dispatchKeyEvent", { type: "keyDown", key: "Escape", code: "Escape", windowsVirtualKeyCode: 27 });
    await attendre(300);
    emettre({ scenario: `echap-${suffixe}`, ferme: await evaluer(`document.getElementById("carnet").style.display === "none"`) });
  }
  emettre({ scenario: "console", erreurs });
}

main().then(() => navigateur.fermer()).catch((e) => {
  console.error(e);
  if (navigateur) navigateur.fermer();
  process.exit(1);
});
