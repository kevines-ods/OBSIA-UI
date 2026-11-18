// Les plis d'information du fil (2026-11-17) : Commande du harnais, outils
// appelés, aperçu d'une demande, suivi d'un sous-agent, diffs d'écriture — et
// la passe du même soir : avis et erreurs longs, aperçu d'un message à
// envoyer (courrier), et les « où vit ce sous-agent » de la carte proposée.
// Repliables d'un clic, repliés par défaut quand ils sont longs, ouverts quand
// ils sont courts, et leur état survit aux rendus.
// Usage : node tests/plis_information.mjs <url> <id de conversation>
import { attendre, emettre, ouvrirNavigateur } from "./chromium.mjs";

const [url, idSession] = process.argv.slice(2);

// Quatre tours. Le premier porte ce qui prend le plus de place sur un fil :
// une commande et sa sortie (longues), huit appels d'outils (longs), et une
// demande d'action dont l'aperçu est court. Le deuxième porte un sous-agent en
// cours, son suivi de deux événements (court) et une écriture constatée avec
// son diff — le diff est un pli depuis la T3b, il ne doit pas régresser. Le
// troisième porte un avis long (<b> inclus : le libellé du pli doit être
// échappé — dette relevée par le contradicteur), une erreur longue, et une
// carte de courrier dont l'aperçu du fichier dépasse l'écran. Le quatrième
// porte la carte d'un sous-agent proposé, dont les lignes MCP/droit/bac
// forment un pli — Valider/Refuser restent hors du pli.
const sortieLongue = Array.from({ length: 12 }, (_, i) => `ligne ${i + 1} de la sortie`).join("\n");
const appels = Array.from({ length: 8 }, (_, i) => ({ nom: `outil ${i + 1}`, cible: `chemin/${i}`, issue: "fait" }));
const avisLong = `MCP « coffre-parent » non envoyé : <b>ceci n'est pas du gras</b> — ` + Array.from({ length: 40 }, (_, i) => `raison ${i + 1}`).join(", ");
const etat = JSON.stringify({
  id: idSession, agent: "assistant", tours: [
    { agent: "assistant", instruction: "lance", reponse: "voilà", termine: true,
      terminal: { en_cours: false, code: 0, commande: "gcc --version", sortie: sortieLongue },
      appels_harnais: appels,
      permission: { id: "p1", statut: "en_attente", genre: "ecriture_zone", titre: "Écrire une note",
        chemins: ["0-EN-VRAC/note.md"], niveau: "prudent", apercu: "ligne 1\nligne 2" },
      avis: ["tour terminé sans erreur"] },
    { agent: "assistant", instruction: "délègue", reponse: "…", termine: false,
      sous_agent: { id: "sa1", statut: "en_cours", appelant: "assistant", tache: "lire pour moi", niveau: "prudent",
        evenements: [{ title: "lecture", chemin: "0-SAVOIRS/note.md", status: "completed" },
                     { title: "outil", chemin: "0-EN-VRAC/note.md", status: "completed" }],
        ecritures: [{ id: "e1", chemin: "0-EN-VRAC/note.md", zone: "0-EN-VRAC", plus: 2, moins: 1,
                      diff: "> du texte ajouté", etat: "constatee" }] } },
    { agent: "assistant", instruction: "envoie", reponse: "voilà", termine: true,
      avis: [avisLong],
      erreur: Array.from({ length: 10 }, (_, i) => `trace ${i + 1} de l'erreur`).join("\n"),
      courrier: { statut: "en_attente", de: "assistant", pour: "contradicteur", projet: "OBSIA-UI",
        sujet: "Relecture", date: "2026-11-17", chemin: "0-MEMOIRES/courrier/message.md",
        apercu: Array.from({ length: 20 }, (_, i) => `ligne ${i + 1} du message à envoyer`).join("\n") } },
    { agent: "assistant", instruction: "lance seul", reponse: "voilà", termine: true,
      permission: { id: "p2", statut: "acceptee_auto", genre: "commande", titre: "Livrer la consigne",
        niveau: "autonome", commande: `bash <<'EOF'\ngit add -A && git commit -m "Consigne"\ngh pr comment 236 --body-file /srv/mon-coffre/0-PROJETS/OBSIA-UI/carnets/carnet.md\nEOF` } },
    { agent: "assistant", instruction: "propose", reponse: "…", termine: false,
      sous_agent: { id: "sa2", statut: "proposee", appelant: "assistant",
        tache: "lire le contrat pour moi", chemins: ["OBSIA/IA/system/VAULT-CONTRACT.md"], version_id: "v9",
        versions: [{ id: "v9", nom: "lecture (claude)", outil: "acp:claude", modele: "claude",
                     mcp: ["coffre-parent", "searxng", "modele-local", "gmail", "obsidian", "chrome-devtools", "proposer-un-sous-agent"], niveau: "autonome", bac: true, lancable: true }] } },
  ],
});

const MESURE = `(() => {
  const resume = (texte) => [...document.querySelectorAll("#tache .pli-info")].find((p) => p.querySelector("summary")?.textContent.includes(texte));
  return {
    commande: (() => { const d = resume("La commande et sa sortie"); return d ? { ouvert: d.open } : null; })(),
    appels: (() => { const d = resume("Outils du harnais"); return d ? { ouvert: d.open, resume: d.querySelector("summary").textContent } : null; })(),
    apercuDemande: (() => { const d = resume("Aperçu de la demande"); return d ? { ouvert: d.open } : null; })(),
    suivi: (() => { const d = resume("Suivi du sous-agent"); return d ? { ouvert: d.open, resume: d.querySelector("summary").textContent } : null; })(),
    avisCourt: (() => { const d = [...document.querySelectorAll("#tache .avis-tour")].find((a) => !a.closest(".pli-info")); return d ? d.textContent : null; })(),
    avisLong: (() => { const d = [...document.querySelectorAll("#tache .pli-info")].filter((p) => p.querySelector(".avis-tour")); return d.length ? { ouvert: d[0].open, libelle: d[0].querySelector("summary").textContent, corps: d[0].querySelector("summary").innerHTML } : null; })(),
    erreur: (() => { const d = resume("Erreur"); return d ? { ouvert: d.open } : null; })(),
    courrier: (() => { const d = resume("Aperçu du message"); return d ? { ouvert: d.open } : null; })(),
    ouIlVit: (() => { const d = resume("Où vit ce sous-agent"); return d ? { ouvert: d.open, bac: !!d.querySelector("[data-sous-agent-bac]") } : null; })(),
    boutonsSousAgentPropose: (() => { const d = [...document.querySelectorAll("#tache .action-card.sous-agent")].pop(); return d ? [...d.querySelectorAll(":scope > div > button, :scope > div button")].map((b) => b.textContent) : null; })(),
    autorisee: (() => {
      const d = resume("La commande autorisée");
      const p = [...document.querySelectorAll("#tache .action-decidee")].find((a) => a.textContent.includes("Accordée automatiquement"));
      return d && p ? { ouvert: d.open, visibleSansDeplier: d.querySelector("pre").textContent.length > 0 } : null;
    })(),
    grasiDansLePli: (() => { const d = resume("Où vit ce sous-agent"); return d ? d.innerHTML.includes("<b") : null; })(),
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
