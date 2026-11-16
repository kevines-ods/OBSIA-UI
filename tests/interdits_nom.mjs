// Un sous-agent ne lance pas de sous-agent (2026-11-16) : les MCP interdits
// (proposer-un-sous-agent, modele-local) arrivent grisés dans le formulaire de
// création d'un sous-agent, et un nom déjà pris s'affiche près du champ nom,
// formulaire ouvert — mesuré dans un vrai Chromium, grand écran puis téléphone.

import fs from "node:fs";
import { attendre, emettre, ouvrirNavigateur } from "./chromium.mjs";

// Les preuves : une capture par écran et par moment, dans le dossier demandé
// (OBSIA_CAPTURES=<dossier>), au lieu d'un dump sans nom.
const capturer = async (nom) => {
  const dossier = process.env.OBSIA_CAPTURES;
  if (!dossier) return;
  fs.mkdirSync(dossier, { recursive: true });
  const rep = await s("Page.captureScreenshot", { format: "png" });
  fs.writeFileSync(`${dossier}/${nom}.png`, Buffer.from(rep.data, "base64"));
};

const url = process.argv[2];
const { s, evaluer, fermer } = await ouvrirNavigateur();

// Les premiers chargements de la page peuvent passer par la sonde d'un pont
// ACP : plutôt qu'un compte de tours fixe, on attend polling l'état voulu.
const attendreQue = async (expression, seule = false) => {
  for (let i = 0; i < 90; i++) {
    const vu = await evaluer(expression);
    if (vu) return seule ? true : vu;
    if (!seule && i > 20) return vu; // 3 s sans l'état espéré : garder l'état
    await attendre(150);
  }
  return seule ? false : await evaluer(expression);
};

try {
  for (const ecran of ["bureau", "telephone"]) {
    if (ecran === "telephone") {
      await s("Emulation.setDeviceMetricsOverride", { width: 390, height: 844, deviceScaleFactor: 1, mobile: true });
    }
    await s("Page.navigate", { url });
    await attendre(2000);
    await evaluer(`(() => { const f = document.getElementById("fermer-tiroir"); if (f && f.offsetParent) f.click(); })()`);
    // La page Sous-agents, par le menu Configuration.
    await evaluer(`document.getElementById("bouton-configuration").click()`);
    await evaluer(`(() => { const b = document.getElementById("bouton-sous-agents"); if (b) b.click(); })()`);
    await attendreQue(`document.getElementById("sous-agents").style.display === "block"`, true);

    // Le formulaire de création d'un sous-agent, attendant qu'il soit prêt.
    await evaluer(`(() => { const b = document.getElementById("bouton-creer-sous-agent"); if (b) b.click(); })()`);
    await attendreQue(`!document.getElementById("formulaire-version").hidden
      && document.getElementById("version-catalogue").value === "sous-agent"`, true);
    // L'agent et l'outil : leurs changements rechargent les modèles et les MCP.
    await evaluer(`(() => {
      document.getElementById("version-agent").value = "assistant";
      document.getElementById("version-agent").dispatchEvent(new Event("change"));
      document.getElementById("version-outil").value = "acp:opencode";
      document.getElementById("version-outil").dispatchEvent(new Event("change"));
    })()`);
    await attendreQue(`(() => { const b = document.getElementById("bloc-version-mcp");
      return !b.hidden && (b.textContent || "").includes("modele-local"); })()`, true);
    // Le geste d'une personne qui veut voir la ligne : on la fait entrer à
    // l'écran, puis on mesure ce qu'elle y voit.
    await evaluer(`(() => { document.getElementById("bloc-version-mcp").scrollIntoView({ block: "center" }); })()`);
    const grises = await evaluer(`(() => {
      const bloc = document.getElementById("bloc-version-mcp");
      const caseDe = (nom) => [...(bloc.querySelectorAll("input[type=checkbox]") || [])].find((c) => c.value === nom);
      const interdite = caseDe("modele-local");
      const ordinaire = caseDe("searxng");
      const r = interdite ? interdite.closest("label").getBoundingClientRect() : null;
      const champ = document.getElementById("version-nom").getBoundingClientRect();
      return {
        blocVisible: !bloc.hidden && bloc.offsetWidth > 0,
        catalogue: document.getElementById("version-catalogue").value,
        interditGrise: !!interdite && interdite.disabled,
        interditDit: !!interdite && (interdite.closest("label").textContent || "").includes("ne le porte pas"),
        ordinaireCochable: !!ordinaire && !ordinaire.disabled,
        alerteVideAuDepart: document.getElementById("version-nom-erreur").hidden,
        champNomVisible: champ.top >= 0 && champ.bottom <= innerHeight,
        interditVisible: !!r && r.top >= 0 && r.bottom <= innerHeight,
        // 2026-11-16, correctif : le nom d'un MCP reste sur une ligne à côté
        // de sa case, la raison en dessous — petite et en retrait —, et la
        // case tient dans le panneau.
        alignementCase: (() => {
          if (!interdite) return {};
          const label = interdite.closest("label").getBoundingClientRect();
          const nom = interdite.closest("label").querySelector(".case-mcp-nom").getBoundingClientRect();
          const raison = interdite.closest("label").querySelector(".case-mcp-raison");
          const rr = raison ? raison.getBoundingClientRect() : null;
          const panneau = document.getElementById("bloc-version-mcp").getBoundingClientRect();
          return {
            nomUneLigne: nom.height <= 2 * Math.ceil(parseFloat(getComputedStyle(document.getElementById("version-nom")).fontSize)),
            caseEtNomMemeLigne: Math.abs(nom.top - label.top) < 4,
            raisonDessous: !!rr && rr.top >= nom.bottom - 2,
            raisonEnRetrait: !!rr && rr.left - label.left >= 20,
            raisonPetite: !!rr && parseFloat(getComputedStyle(raison).fontSize) < parseFloat(getComputedStyle(document.getElementById("version-nom")).fontSize),
            dansLePanneau: label.right <= panneau.right + 1 && panneau.right <= Math.ceil(innerWidth) + 1,
          };
        })(),
      };
    })()`);
    await capturer(`${ecran}-mcp-interdits-grises`);
    emettre({ scenario: `${ecran}:grises`, ...grises });

    // Un nom déjà pris : l'alerte près du champ, le formulaire qui reste ouvert.
    await evaluer(`(() => { document.getElementById("version-nom").value = "doublon"; })()`);
    await evaluer(`document.getElementById("bouton-creer-version").click()`);
    await attendreQue(`!document.getElementById("version-nom-erreur").hidden`, true);
    const alerte = await evaluer(`(() => {
      const zone = document.getElementById("version-nom-erreur");
      const r = zone.getBoundingClientRect();
      return {
        visible: !zone.hidden && r.width > 0,
        // Les bords horizontaux se lisent contre le champ : le panneau
        // Sous-agents lui-même déborde de quelques px sur téléphone
        // (préexistant), l'alerte ne doit pas en ajouter.
        dansLaVue: r.top >= 0 && r.bottom <= innerHeight,
        // Le formulaire est en flex et le champ garde sa largeur propre :
        // l'alerte commence au plus près du champ et ne dépasse pas le panneau
        // (mesuré à part) — sa largeur est celle du formulaire, pas du champ.
        aligneeAuChamp: Math.abs(r.left - document.getElementById("version-nom").getBoundingClientRect().left) < 12,
        // 2026-11-16, correctif : le champ et l'alerte restent dans le
        // panneau, bord droit compris — rien de coupé au bord du téléphone.
        champEtAlerteDansLePanneau: (() => {
          const panneau = document.getElementById("sous-agents").getBoundingClientRect();
          const c = document.getElementById("version-nom").getBoundingClientRect();
          return r.right <= panneau.right + 1 && r.left >= panneau.left - 1
            && c.right <= panneau.right + 1 && c.left >= panneau.left - 1
            && panneau.right <= Math.ceil(innerWidth) + 1;
        })(),
        presDuChamp: Math.abs(r.left - document.getElementById("version-nom").getBoundingClientRect().left) < 8,
        ditDejaPris: zone.textContent.includes("s'appelle déjà"),
        formulaireOuvert: !document.getElementById("formulaire-version").hidden,
        focusAuChamp: document.activeElement && document.activeElement.id === "version-nom",
        nomGarde: document.getElementById("version-nom").value === "doublon",
      };
    })()`);
    await capturer(`${ecran}-nom-deja-pris`);
    emettre({ scenario: `${ecran}:alerte`, ...alerte });

    // La frappe efface l'alerte.
    const effacee = await evaluer(`(() => {
      const champ = document.getElementById("version-nom");
      champ.value = "doublon-b";
      champ.dispatchEvent(new Event("input"));
      return document.getElementById("version-nom-erreur").hidden;
    })()`);
    emettre({ scenario: `${ecran}:effacee`, effaceeALaFrappe: effacee });
    // Fermer : l'état suivant part d'un formulaire replié.
    await evaluer(`document.getElementById("bouton-annuler-version").click()`);
  }

  // L'édition d'une version existante vers un nom déjà pris : même alerte.
  await evaluer(`(() => {
    // La version « doublon » précisément : la renommer en « autre » doit se
    // heurter au nom déjà pris.
    const boutons = [...document.querySelectorAll('#liste-sous-agents [data-ouvrir-version]')];
    const bouton = boutons.find((b) => (b.textContent || "").includes("doublon"));
    if (bouton) bouton.click();
  })()`);
  await attendreQue(`!document.getElementById("formulaire-version").hidden`, true);
  await evaluer(`(() => {
    document.getElementById("version-nom").value = "autre";
    document.getElementById("bouton-creer-version").click();
  })()`);
  await attendreQue(`!document.getElementById("version-nom-erreur").hidden`, true);
  emettre({ scenario: "edition:alerte", ...(await evaluer(`(() => {
    const zone = document.getElementById("version-nom-erreur");
    const r = zone.getBoundingClientRect();
    return { visible: !zone.hidden && r.width > 0 && r.top >= 0 && r.bottom <= innerHeight,
             ditDejaPris: zone.textContent.includes("s'appelle déjà"),
             formulaireOuvert: !document.getElementById("formulaire-version").hidden };
  })()`)) });
} finally {
  fermer();
}
