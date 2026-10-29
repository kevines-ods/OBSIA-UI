// Phase 28 : un pli ouvert le reste quand le fil se redessine ; la carte d'un
// sous-agent tient dans un écran de téléphone.
// Usage : node tests/phase28_replis_mobile.mjs <url>
import { attendre, emettre, ouvrirNavigateur } from "./chromium.mjs";

const [url] = process.argv.slice(2);
const long = "un-chemin-tres-long-sans-espace-".repeat(4);
const ETAT = JSON.stringify({
  agent: "assistant", tours: [
    { agent: "assistant", prompt: "bonjour", raisonnement: "je réfléchis", reponse: "réponse", termine: true },
    { agent: "assistant", prompt: "lance", reponse: "…", termine: false,
      sous_agent: { id: "s1", statut: "proposee", appelant: "assistant", tache: "Télécharger un modèle local " + long,
        chemins: [`/srv/${long}/fichier.md`],
        versions: [{ id: "v1", nom: "administrateur — deepseek très longue version " + long, lancable: true, mcp: [] },
                   { id: "v2", nom: "autre", lancable: false, raison: "pas de pont ACP pour cet outil " + long }] } },
    { agent: "assistant", prompt: "fini", reponse: "ok", termine: true,
      sous_agent: { id: "s2", statut: "termine", tache: "t", compte_rendu: "compte rendu" } },
  ],
});
const MESURE = `(() => {
  const carte = document.querySelector("#tache .action-card.sous-agent");
  const r = carte ? carte.getBoundingClientRect() : null;
  return {
    carte: !!carte, droite: r ? Math.round(r.right) : null, largeurPage: document.documentElement.scrollWidth,
    raisonnementOuvert: document.querySelector("#tache .reasoning-fold")?.open ?? null,
    sousAgentOuvert: document.querySelector("#tache .sous-agent-fini")?.open ?? null,
  };
})()`;
const n = await ouvrirNavigateur();
try {
  for (const [largeur, mobile] of [[1280, false], [390, true]]) {
    await n.s("Emulation.setDeviceMetricsOverride", { width: largeur, height: 800, deviceScaleFactor: 1, mobile });
    await n.s("Page.navigate", { url });
    await attendre(2000);
    await n.evaluer(`dernierEtat = ${ETAT}; rendreTache(dernierEtat)`);
    await attendre(200);
    emettre({ scenario: `${largeur}:carte`, ...(await n.evaluer(MESURE)) });
  }
  // On ouvre les deux plis comme le ferait un clic, puis le fil se redessine
  // (ce que fait chaque événement d'un tour en cours).
  await n.evaluer(`document.querySelector("#tache .reasoning-fold summary").click();
    document.querySelector("#tache .sous-agent-fini summary").click()`);
  await attendre(100);
  emettre({ scenario: "ouverts", ...(await n.evaluer(MESURE)) });
  await n.evaluer(`rendreTache(dernierEtat)`);
  await attendre(100);
  emettre({ scenario: "redessine", ...(await n.evaluer(MESURE)) });
  await n.evaluer(`document.querySelector("#tache .reasoning-fold summary").click(); rendreTache(dernierEtat)`);
  await attendre(100);
  emettre({ scenario: "referme", ...(await n.evaluer(MESURE)) });
} finally {
  n.fermer();
}
