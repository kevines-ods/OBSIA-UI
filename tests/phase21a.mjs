// Phase 21, tranche A, dans un vrai Chromium : les cases MCP d'une version, le
// refus à la coche, la version par défaut, la version sous le fil, et le module
// MCP qui ne fait plus que contrôler. Ne juge rien : une ligne JSON par état,
// `test_phase21a.py` compare.
//
// Usage : node tests/phase21a.mjs <url avec jeton> <id de session> <id de version ACP>

import { attendre, emettre, ouvrirNavigateur } from "./chromium.mjs";

const [url, session, version] = process.argv.slice(2);
if (!url || !session || !version) {
  console.error("usage : node tests/phase21a.mjs <url> <session> <version>");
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

  await ouvrir("bouton-agents");
  emettre({ scenario: "agents", versions: await cases(),
    defaut: await evaluer(`[...document.querySelectorAll("#version-defaut option")].map((o) => o.value)`) });

  // Cocher beta au clic, comme une personne.
  await evaluer(`document.querySelector('[data-version-mcp="${version}"][value="beta"]').click()`);
  await attendre(1500);
  emettre({ scenario: "coche", versions: await cases() });

  // Une case inactive ne se coche pas ; on force la main pour voir le refus du
  // serveur arriver à l'écran, et la case revenir à ce qui est enregistré.
  await evaluer(`(() => { const c = document.querySelector('[data-version-mcp="${version}"][value="gamma"]'); c.disabled = false; c.click(); })()`);
  await attendre(1500);
  emettre({ scenario: "refus", versions: await cases(), ecran: await evaluer(`document.body.innerText`) });

  await evaluer(`(() => { const c = document.getElementById("version-defaut"); c.value = ${JSON.stringify(version)}; c.dispatchEvent(new Event("change", { bubbles: true })); })()`);
  await attendre(1200);
  emettre({ scenario: "defaut", choisi: await evaluer(`document.getElementById("version-defaut").value`) });

  await ouvrir("bouton-mcp");
  emettre({ scenario: "mcp",
    boutons: await evaluer(`document.querySelectorAll("#mcp button").length`),
    texte: await evaluer(`document.getElementById("mcp").innerText`) });

  emettre({ scenario: "fin" });
}

main()
  .catch((e) => { console.error(e); process.exitCode = 1; })
  .finally(() => navigateur && navigateur.fermer());
