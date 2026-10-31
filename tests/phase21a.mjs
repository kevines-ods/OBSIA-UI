// Phase 21, tranche A, dans un vrai Chromium : les cases MCP d'une version, le
// refus à la coche, la version par défaut, la version sous le fil, et le module
// MCP qui ne fait plus que contrôler. Ne juge rien : une ligne JSON par état,
// `test_mcp_par_version.py` compare.
//
// Tranche E2 (US-66/67) : les cases MCP et le réglage d'effort vivent dans le
// formulaire d'édition (ouvert par un clic sur le nom de la version), et la
// version par défaut se choisit dans le sous-menu « Version par défaut ▾ ».
//
// Usage : node tests/phase21a.mjs <url avec jeton> <id de session> <id de version ACP> [id de version à fournisseur direct]

import { attendre, emettre, ouvrirNavigateur } from "./chromium.mjs";

const [url, session, version, versionDirect] = process.argv.slice(2);
if (!url || !session || !version) {
  console.error("usage : node tests/phase21a.mjs <url> <session> <version> [version-direct]");
  process.exit(2);
}

let navigateur;
async function main() {
  navigateur = await ouvrirNavigateur();
  const { s, evaluer } = navigateur;
  await s("Page.navigate", { url });
  await attendre(1500);

  await evaluer(`choisirSession(${JSON.stringify(session)})`);
  await attendre(800);
  emettre({ scenario: "fil", version: await evaluer(`document.getElementById("instruction").placeholder`) });

  const ouvrir = async (bouton) => {
    await evaluer(`document.getElementById("bouton-configuration").click()`);
    await attendre(200);
    await evaluer(`document.getElementById(${JSON.stringify(bouton)}).click()`);
    await attendre(1500);
  };
  const cases = () => evaluer(`Object.fromEntries([...document.querySelectorAll("[data-mcp-de]")].map((b) => [b.dataset.mcpDe, {
    texte: b.innerText,
    cases: [...b.querySelectorAll("input[type=checkbox]")].map((c) => ({ nom: c.value, coche: c.checked, inactif: c.disabled })),
  }]))`);
  // Tranche E2 (US-66) : les cases MCP d'une version se lisent dans son
  // formulaire d'édition — un clic sur son nom l'ouvre, pré-rempli.
  const ouvrirEdition = async (id) => {
    await evaluer(`document.querySelector('[data-ouvrir-version="${id}"]').click()`);
    // L'ouverture sonde les modèles de l'outil avant de pré-remplir le
    // formulaire, et celui-ci peut déjà être ouvert sur une autre version :
    // on attend le marqueur de fin posé sur l'édition visée, pas un délai.
    for (let i = 0; i < 40; i += 1) {
      if (await evaluer(`document.getElementById("formulaire-version").dataset.versionEdition === "${id}"`)) break;
      await attendre(100);
    }
    // L'attente doit échouer bruyamment : un marqueur qui n'arrive jamais est
    // un formulaire ouvert sans preuve, pas un succès (relecture #91, FAIBLE 2).
    if (await evaluer(`document.getElementById("formulaire-version").dataset.versionEdition === "${id}"`) !== true) {
      throw new Error("marqueur data-version-edition absent pour l'édition de " + id);
    }
  };

  await ouvrir("bouton-agents");
  // La version à fournisseur direct d'abord (son bloc MCP dit pourquoi il est
  // grisé), puis la version ACP : les deux mesures sont fondues dans « agents ».
  const mesures = {};
  if (versionDirect) {
    await ouvrirEdition(versionDirect);
    Object.assign(mesures, await cases());
  }
  await ouvrirEdition(version);
  Object.assign(mesures, await cases());
  emettre({ scenario: "agents", versions: mesures,
    defaut: await evaluer(`[...document.querySelectorAll("#menu-version-defaut button")].map((b) => b.dataset.versionDefaut)`) });

  // Cocher beta au clic, comme une personne.
  await evaluer(`document.querySelector('[data-version-mcp="${version}"][value="beta"]').click()`);
  await attendre(1500);
  emettre({ scenario: "coche", versions: await cases() });

  // Une case inactive ne se coche pas ; on force la main pour voir le refus du
  // serveur arriver à l'écran, et la case revenir à ce qui est enregistré.
  await evaluer(`(() => { const c = document.querySelector('[data-version-mcp="${version}"][value="gamma"]'); c.disabled = false; c.click(); })()`);
  await attendre(1500);
  emettre({ scenario: "refus", versions: await cases(), ecran: await evaluer(`document.body.innerText`) });

  // Tranche E2 (US-67) : la version par défaut se choisit dans le sous-menu.
  await evaluer(`document.getElementById("bouton-version-defaut").click()`);
  await attendre(300);
  await evaluer(`document.querySelector('#menu-version-defaut [data-version-defaut="${version}"]').click()`);
  await attendre(1200);
  // Le menu est fermé par le choix : on le rouvre pour lire la coche.
  await evaluer(`document.getElementById("bouton-version-defaut").click()`);
  await attendre(300);
  emettre({ scenario: "defaut",
    choisi: await evaluer(`(() => { const b = document.querySelector('#menu-version-defaut button[aria-pressed="true"]'); return b ? b.dataset.versionDefaut : null; })()`) });

  await ouvrir("bouton-mcp");
  emettre({ scenario: "mcp",
    boutons: await evaluer(`document.querySelectorAll("#mcp button").length`),
    texte: await evaluer(`document.getElementById("mcp").innerText`) });

  emettre({ scenario: "fin" });
}

main()
  .catch((e) => { console.error(e); process.exitCode = 1; })
  .finally(() => navigateur && navigateur.fermer());
