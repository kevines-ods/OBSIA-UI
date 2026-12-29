// Phase 28 : un pli ouvert le reste quand le fil se redessine, pour son tour et
// sa conversation seulement ; une conversation réinitialisée oublie ses plis ;
// la carte d'un sous-agent, en cours ou finie, tient dans un écran de téléphone.
// Usage : node tests/phase28_replis_mobile.mjs <url> <id de conversation>
import { attendre, attendreQue, emettre, ouvrirNavigateur } from "./chromium.mjs";

const [url, idSession] = process.argv.slice(2);
const long = "un-chemin-tres-long-sans-espace-".repeat(4);
const etat = (id) => JSON.stringify({
  id, agent: "assistant", tours: [
    { agent: "assistant", prompt: "bonjour", raisonnement: "je réfléchis", reponse: "réponse", termine: true },
    { agent: "assistant", prompt: "encore", raisonnement: "je réfléchis encore", reponse: "réponse", termine: true },
    { agent: "assistant", prompt: "lance", reponse: "…", termine: false,
      sous_agent: { id: "s1", statut: "proposee", appelant: "assistant", tache: "Télécharger un modèle local " + long,
        chemins: [`/srv/${long}/fichier.md`],
        versions: [{ id: "v1", nom: "administrateur — deepseek très longue version " + long, lancable: true, mcp: [] },
                   { id: "v2", nom: "autre", lancable: false, raison: "pas de pont ACP pour cet outil " + long }] } },
    { agent: "assistant", prompt: "fini", reponse: "ok", termine: true,
      sous_agent: { id: "s2", statut: "termine", tache: "t", compte_rendu: "Lu : " + "/srv/coffre/OBSIA/IA/system/VAULT_CONTRACT.md".repeat(3) } },
  ],
});
const MESURE = `(() => {
  const droite = (sel) => { const e = document.querySelector(sel); return e ? Math.round(e.getBoundingClientRect().right) : null; };
  const zone = document.getElementById("zone-fil");
  const plis = [...document.querySelectorAll("#tache .reasoning-fold")].map((d) => d.open);
  return {
    carte: droite("#tache .action-card.sous-agent"), fini: droite("#tache .sous-agent-fini"),
    // Le compte rendu ne se mesure qu'ouvert : un pli fermé n'a pas de corps.
    finiDeborde: (() => {
      const d = document.querySelector("#tache .sous-agent-fini");
      if (!d) return null;
      const avant = d.open; d.open = true;
      const deborde = d.scrollWidth > d.clientWidth;
      d.open = avant; return deborde;
    })(),
    zoneDeborde: zone.scrollWidth > zone.clientWidth, largeurPage: document.documentElement.scrollWidth,
    plis, sousAgentOuvert: document.querySelector("#tache .sous-agent-fini")?.open ?? null,
  };
})()`;
const rendre = (id) => `dernierEtat = ${etat(id)}; rendreTache(dernierEtat)`;
const n = await ouvrirNavigateur();
try {
  for (const [largeur, mobile] of [[1280, false], [390, true]]) {
    await n.s("Emulation.setDeviceMetricsOverride", { width: largeur, height: 800, deviceScaleFactor: 1, mobile });
    await n.s("Page.navigate", { url });
    await attendre(2000);
    await n.evaluer(rendre(idSession));
    await attendre(200);
    emettre({ scenario: `${largeur}:carte`, ...(await n.evaluer(MESURE)) });
  }
  // Ouvrir le raisonnement du tour 0 (pas celui du tour 1) et le sous-agent
  // fini, comme d'un clic, puis redessiner — ce que fait chaque événement.
  await n.evaluer(`document.querySelector("#tache .reasoning-fold summary").click();
    document.querySelector("#tache .sous-agent-fini summary").click()`);
  await n.evaluer(rendre(idSession));
  emettre({ scenario: "redessine", ...(await n.evaluer(MESURE)) });
  // Une autre conversation au même index de tour : ses plis sont les siens.
  await n.evaluer(rendre("autre-conversation"));
  emettre({ scenario: "autre", ...(await n.evaluer(MESURE)) });
  await n.evaluer(rendre(idSession));
  // Refermer, puis redessiner aussitôt.
  await n.evaluer(`document.querySelector("#tache .reasoning-fold summary").click(); rendreTache(dernierEtat)`);
  emettre({ scenario: "referme", ...(await n.evaluer(MESURE)) });
  // Rouvrir, puis réinitialiser par le vrai bouton : le tour 0 neuf naît fermé.
  await n.evaluer(`idSessionCourante = ${JSON.stringify(idSession)};
    document.querySelector("#tache .reasoning-fold summary").click(); rendreTache(dernierEtat)`);
  emettre({ scenario: "rouvert", ...(await n.evaluer(MESURE)) });
  await n.evaluer(`window.confirm = () => true; document.getElementById("bouton-reinitialiser").click()`);
  // L'effet du bouton, pas une durée : sur une CI chargée, 1,2 s ne suffisait pas.
  await attendreQue(n.evaluer, `![...plisOuverts.keys()].some((c) => c.startsWith(${JSON.stringify(idSession + ":")}))`);
  // Rendu et mesure d'un seul trait : le bouton relit ensuite la conversation,
  // et ce fil vide pouvait s'intercaler entre les deux.
  emettre({ scenario: "reinitialise", ...(await n.evaluer(`${rendre(idSession)}; ${MESURE}`)) });
} finally {
  n.fermer();
}
