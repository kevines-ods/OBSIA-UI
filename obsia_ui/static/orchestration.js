// O4a (US-123) : l'interrupteur de l'orchestration, une entrée du menu
// Configuration. Un vrai interrupteur, pas un panneau : un toucher suffit, le
// menu reste ouvert et le dit. Il se relit à chaque ouverture du menu, un autre
// appareil a pu le changer.
const boutonOrchestration = document.createElement("button");
boutonOrchestration.id = "bouton-orchestration";
boutonOrchestration.type = "button";
boutonOrchestration.setAttribute("role", "switch");
document.getElementById("groupe-reglages").appendChild(boutonOrchestration);
// `null` : pas encore lue, ou illisible par le réseau. On ne prétend alors rien.
let orchestrationConnue = null;
let demandeOrchestration = null;
let ecritureOrchestration = false;

function montrerOrchestration({ active, erreur }) {
  orchestrationConnue = active;
  boutonOrchestration.setAttribute("aria-checked", String(active));
  boutonOrchestration.removeAttribute("aria-disabled");
  // Le nom reste fixe : l'état est dit par `aria-checked`, pas deux fois.
  boutonOrchestration.setAttribute("aria-label", "Orchestration" + (erreur ? " (réglage illisible)" : ""));
  boutonOrchestration.textContent = `Orchestration : ${active ? "activée" : "éteinte"}${erreur ? " (réglage illisible)" : ""}`;
  boutonOrchestration.title = erreur || (active
    ? "Éteindre l'orchestration de tous les projets. Leurs réglages restent."
    : "Rallumer l'orchestration. Les réglages des projets reprennent.");
}

function orchestrationInconnue(texte) {
  orchestrationConnue = null;
  boutonOrchestration.setAttribute("aria-checked", "false");
  boutonOrchestration.setAttribute("aria-disabled", "true");
  boutonOrchestration.removeAttribute("aria-label");
  boutonOrchestration.textContent = texte;
  boutonOrchestration.title = "";
}
orchestrationInconnue("Orchestration : lecture…");

// Une demande à la fois, dans l'ordre : un toucher pendant une lecture attend
// sa réponse au lieu de se perdre.
function demanderOrchestration(methode, corps) {
  const precedente = demandeOrchestration;
  const demande = tenter(async () => {
    await precedente;
    try {
      montrerOrchestration(await appel(methode, "/orchestration", corps));
    } catch (e) {
      // Une écriture sans réponse a pu passer : son effet n'est pas connu non plus.
      orchestrationInconnue("Orchestration : état inconnu");
      throw e;
    }
  });
  demandeOrchestration = demande;
  return demande;
}

document.getElementById("bouton-configuration").addEventListener("click", () => {
  if (!document.getElementById("menu-configuration").hidden) demanderOrchestration("GET");
});
boutonOrchestration.addEventListener("click", (e) => {
  e.stopPropagation();
  // État inconnu : le toucher relit, il ne bascule pas à l'aveugle.
  if (orchestrationConnue === null) return demanderOrchestration("GET");
  // Un double toucher ne vaut qu'un geste.
  if (ecritureOrchestration) return undefined;
  ecritureOrchestration = true;
  return demanderOrchestration("POST", { active: !orchestrationConnue })
    .finally(() => { ecritureOrchestration = false; });
});
