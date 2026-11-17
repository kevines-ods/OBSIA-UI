// Les plis d'information du fil (2026-11-17) : Commande du harnais, outils
// appelés, aperçu d'une demande, suivi d'un sous-agent et diffs d'écriture —
// repliables d'un clic, repliés par défaut quand ils sont longs, ouverts quand
// ils sont courts, et leur état survit aux rendus.
// Usage : node tests/plis_information.mjs <url> <id de conversation>
import { attendre, emettre, ouvrirNavigateur } from "./chromium.mjs";

const [url, idSession] = process.argv.slice(2);

// Deux tours. Le premier porte ce qui prend le plus de place sur un fil : une
// commande et sa sortie (longues), huit appels d'outils (longs), et une
// demande d'action dont l'aperçu est court. Le second porte un sous-agent en
// cours, son suivi de deux événements (court) et une écriture constatée avec
// son diff — le diff est un pli depuis la T3b, il ne doit pas régresser.
const sortieLongue = Array.from({ length: 12 }, (_, i) => `ligne ${i + 1} de la sortie`).join("\n");
const appels = Array.from({ length: 8 }, (_, i) => ({ nom: `outil ${i + 1}`, cible: `chemin/${i}`, issue: "fait" }));
const etat = JSON.stringify({
  id: idSession, agent: "assistant", tours: [
    { agent: "assistant", instruction: "lance", reponse: "voilà", termine: true,
      terminal: { en_cours: false, code: 0, commande: "gcc --version", sortie: sortieLongue },
      appels_harnais: appels,
      permission: { id: "p1", statut: "en_attente", genre: "ecriture_zone", titre: "Écrire une note",
        chemins: ["0-EN-VRAC/note.md"], niveau: "prudent", apercu: "ligne 1\nligne 2" } },
    { agent: "assistant", instruction: "délègue", reponse: "…", termine: false,
      sous_agent: { id: "sa1", statut: "en_cours", appelant: "assistant", tache: "lire pour moi", niveau: "prudent",
        evenements: [{ title: "lecture", chemin: "0-SAVOIRS/note.md", status: "completed" },
                     { title: "outil", chemin: "0-EN-VRAC/note.md", status: "completed" }],
        ecritures: [{ id: "e1", chemin: "0-EN-VRAC/note.md", zone: "0-EN-VRAC", plus: 2, moins: 1,
                      diff: "> du texte ajouté", etat: "constatee" }] } },
  ],
});

const MESURE = `(() => {
  const resume = (texte) => [...document.querySelectorAll("#tache .pli-info")].find((p) => p.querySelector("summary")?.textContent.includes(texte));
  return {
    commande: (() => { const d = resume("La commande et sa sortie"); return d ? { ouvert: d.open } : null; })(),
    appels: (() => { const d = resume("Outils du harnais"); return d ? { ouvert: d.open, resume: d.querySelector("summary").textContent } : null; })(),
    apercuDemande: (() => { const d = resume("Aperçu de la demande"); return d ? { ouvert: d.open } : null; })(),
    suivi: (() => { const d = resume("Suivi du sous-agent"); return d ? { ouvert: d.open, resume: d.querySelector("summary").textContent } : null; })(),
    diffEcriture: (() => { const s = document.querySelector("#tache .ecriture details summary"); return s ? s.textContent : null; })(),
    boutonsPermission: [...document.querySelectorAll("#tache .action-card button")].map((b) => b.textContent),
    plisInfo: document.querySelectorAll("#tache .pli-info").length,
  };
})()`;
const rendre = `dernierEtat = ${etat}; rendreTache(dernierEtat)`;

const n = await ouvrirNavigateur();
try {
  await n.s("Page.navigate", { url });
  await attendre(2000);
  await n.evaluer(rendre);
  await attendre(200);
  emettre({ scenario: "etat", ...(await n.evaluer(MESURE)) });
  // Déplier la commande (née repliée : elle est longue), refermer le suivi
  // (né ouvert : il est court) — puis redessiner, ce que fait chaque événement.
  await n.evaluer(`[...document.querySelectorAll("#tache .pli-info summary")].find((s) => s.textContent.includes("La commande")).click();
    [...document.querySelectorAll("#tache .pli-info summary")].find((s) => s.textContent.includes("Suivi")).click()`);
  await attendre(100);
  emettre({ scenario: "apres-clic", ...(await n.evaluer(MESURE)) });
  await n.evaluer(rendre);
  emettre({ scenario: "redessine", ...(await n.evaluer(MESURE)) });
  // Rouvrir le suivi, puis le refermer : fermé après un premier dépliage, il
  // ne se rouvre pas au rendu suivant — l'état explicite gagne sur le défaut.
  await n.evaluer(`[...document.querySelectorAll("#tache .pli-info summary")].find((s) => s.textContent.includes("Suivi")).click()`);
  await n.evaluer(`[...document.querySelectorAll("#tache .pli-info summary")].find((s) => s.textContent.includes("Suivi")).click(); rendreTache(dernierEtat)`);
  emettre({ scenario: "referme", ...(await n.evaluer(MESURE)) });
} finally {
  n.fermer();
}
