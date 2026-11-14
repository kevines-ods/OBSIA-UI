// Retour du 2026-11-14 — le formulaire des versions, dans un vrai Chromium.
// Ne juge rien : une ligne JSON par mesure, `test_versions_formulaire_page.py`
// compare.
//
// Usage : node tests/versions_formulaire.mjs <url avec jeton>

import { attendre, emettre, ouvrirNavigateur } from "./chromium.mjs";

const url = process.argv[2];
if (!url) {
  console.error("usage : node tests/versions_formulaire.mjs <url avec jeton>");
  process.exit(2);
}

let navigateur;
async function main() {
  navigateur = await ouvrirNavigateur();
  const { s, evaluer } = navigateur;
  await s("Emulation.setDeviceMetricsOverride", { width: 1280, height: 800, deviceScaleFactor: 1, mobile: false });
  await s("Page.navigate", { url });
  await attendre(1500);
  // La sonde des modèles d'un outil, ralentie à 3 s : un pont ACP lent.
  await evaluer(`(() => {
    const avant = window.fetch;
    window.__sondes = 0;
    window.fetch = async (chemin, ...reste) => {
      if (String(chemin).includes("/outils/modeles")) {
        window.__sondes += 1;
        await new Promise((r) => setTimeout(r, 3000));
      }
      return avant(chemin, ...reste);
    };
  })()`);
  await evaluer(`document.getElementById("bouton-configuration").click()`);
  await attendre(200);
  await evaluer(`document.getElementById("bouton-agents").click()`);
  await attendre(1000);

  // 0. Une version créée par l'API, ouverte au premier clic : le formulaire
  //    est visible avant la fin de la sonde (3 s) ; la rouvrir ne resonde pas.
  const api = await evaluer(`(async () => {
    const rep = await fetch("/versions", { method: "POST",
      headers: { "Authorization": "Bearer " + localStorage.getItem("obsia_ui_token"), "Content-Type": "application/json" },
      body: JSON.stringify({ nom: "assistant (api)", agent: "assistant", outil: "openai_compat", modele: "" }) });
    return (await rep.json()).id;
  })()`);
  await evaluer(`chargerVersions()`);
  await attendre(500);
  await evaluer(`document.querySelector('#liste-versions [data-groupe-agent="assistant"]').click()`);
  await attendre(100);
  await evaluer(`document.querySelector('[data-ouvrir-version="${api}"]').click()`);
  await attendre(300);
  emettre({ scenario: "premier-clic", visible: await evaluer(`!document.getElementById("formulaire-version").hidden`),
    nom: await evaluer(`document.getElementById("version-nom").value`) });
  await attendre(3500);
  await evaluer(`document.getElementById("bouton-annuler-version").click()`);
  const sondesAvant = await evaluer(`window.__sondes`);
  await evaluer(`document.querySelector('[data-ouvrir-version="${api}"]').click()`);
  await attendre(300);
  emettre({ scenario: "reouverture", sondesAvant, sondesApres: await evaluer(`window.__sondes`),
    visible: await evaluer(`!document.getElementById("formulaire-version").hidden`) });
  await evaluer(`document.getElementById("bouton-annuler-version").click()`);

  const cases = `[...document.querySelectorAll("#bloc-version-mcp input[type=checkbox]")].map((c) => ({ nom: c.value, coche: c.checked, actif: !c.disabled }))`;
  const choisir = (id, valeur) => `(() => { const e = document.getElementById(${JSON.stringify(id)}); e.value = ${JSON.stringify(valeur)}; e.dispatchEvent(new Event("change", { bubbles: true })); })()`;

  // 1. Création : les MCP de l'agent sont proposés sans enregistrer.
  await evaluer(`document.getElementById("bouton-creer-version-deplier").click()`);
  await evaluer(choisir("version-agent", "assistant"));
  await evaluer(choisir("version-outil", "acp:opencode"));
  await attendre(800);
  emettre({ scenario: "creation", cases: await evaluer(cases),
    blocVisible: await evaluer(`!document.getElementById("bloc-version-mcp").hidden`) });

  // 2. Changer d'agent recharge la liste.
  await evaluer(choisir("version-agent", "contradicteur"));
  await attendre(800);
  emettre({ scenario: "autre-agent", cases: await evaluer(cases),
    texte: await evaluer(`document.getElementById("bloc-version-mcp").innerText`) });

  // 3. Revenir, cocher alpha, créer : la version naît avec alpha.
  await evaluer(choisir("version-agent", "assistant"));
  await attendre(800);
  await evaluer(`document.querySelector('#bloc-version-mcp input[value="alpha"]').click()`);
  await evaluer(`document.getElementById("version-nom").value = "assistant (oc)"`);
  await attendre(3500);
  await evaluer(`document.getElementById("bouton-creer-version").click()`);
  await attendre(1500);
  const versions = await evaluer(`(async () => {
    const rep = await fetch("/versions", { headers: { "Authorization": "Bearer " + localStorage.getItem("obsia_ui_token") } });
    return (await rep.json()).versions.map((v) => ({ id: v.id, nom: v.nom, mcp: v.mcp }));
  })()`);
  emettre({ scenario: "creee", versions });

  // 3b. L'envoi des MCP échoue une fois après la création : un second clic
  //     ne crée pas de doublon, il réenvoie les MCP sur la même version.
  await evaluer(`(() => {
    const avant = window.fetch;
    let rate = false;
    window.fetch = async (chemin, init, ...reste) => {
      if (!rate && String(chemin).split("?")[0].endsWith("/mcp") && String(chemin).includes("/versions/") && init && init.method === "POST") {
        rate = true;
        return new Response(JSON.stringify({ erreur: "panne simulée" }), { status: 500, headers: { "Content-Type": "application/json" } });
      }
      return avant(chemin, init, ...reste);
    };
  })()`);
  await evaluer(`document.getElementById("bouton-creer-version-deplier").click()`);
  await evaluer(choisir("version-agent", "assistant"));
  await evaluer(choisir("version-outil", "acp:opencode"));
  await attendre(800);
  await evaluer(`document.querySelector('#bloc-version-mcp input[value="beta"]').click()`);
  await evaluer(`document.getElementById("version-nom").value = "assistant (panne)"`);
  await attendre(300);
  await evaluer(`document.getElementById("bouton-creer-version").click()`);
  await attendre(1200);
  await evaluer(`document.getElementById("bouton-creer-version").click()`);
  await attendre(1500);
  emettre({ scenario: "panne-mcp", versions: await evaluer(`(async () => {
    const rep = await fetch("/versions", { headers: { "Authorization": "Bearer " + localStorage.getItem("obsia_ui_token") } });
    return (await rep.json()).versions.filter((v) => v.nom.startsWith("assistant (panne)")).map((v) => ({ nom: v.nom, mcp: v.mcp }));
  })()`) });

  // 4. Le menu « Version par défaut » : ses entrées sont atteignables (rien
  //    ne les recouvre), et le bouton dit la version choisie.
  await evaluer(`document.getElementById("bouton-version-defaut").click()`);
  await attendre(300);
  const entrees = await evaluer(`[...document.querySelectorAll("#menu-version-defaut button")].map((b) => {
    const r = b.getBoundingClientRect(); const e = document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2);
    return { texte: b.textContent.trim(), atteignable: e === b || b.contains(e) };
  })`);
  await evaluer(`document.querySelector('#menu-version-defaut [data-version-defaut="${api}"]').click()`);
  await attendre(800);
  emettre({ scenario: "defaut", entrees, bouton: await evaluer(`document.getElementById("bouton-version-defaut").textContent`) });
  emettre({ scenario: "fin" });
}

main()
  .catch((err) => { console.error(err); process.exitCode = 1; })
  .finally(() => navigateur && navigateur.fermer && navigateur.fermer());
