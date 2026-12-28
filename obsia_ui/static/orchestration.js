// O4a (US-123) : l'interrupteur de l'orchestration, une entrée du menu
// Configuration. Un vrai interrupteur, pas un panneau : un toucher suffit, le
// menu reste ouvert et le dit. Il se relit à chaque ouverture du menu, un autre
// appareil a pu le changer.
const boutonOrchestration = document.createElement("button");
boutonOrchestration.id = "bouton-orchestration";
boutonOrchestration.type = "button";
boutonOrchestration.setAttribute("role", "switch");
boutonOrchestration.setAttribute("aria-checked", "false");
boutonOrchestration.textContent = "Orchestration";
document.getElementById("groupe-reglages").appendChild(boutonOrchestration);
let orchestrationEnCours = false;

function montrerOrchestration({ active, erreur }) {
  boutonOrchestration.setAttribute("aria-checked", String(active));
  boutonOrchestration.textContent = `Orchestration : ${active ? "activée" : "éteinte"}${erreur ? " (réglage illisible)" : ""}`;
  boutonOrchestration.title = erreur || (active
    ? "Éteindre l'orchestration de tous les projets. Leurs réglages restent."
    : "Rallumer l'orchestration. Les réglages des projets reprennent.");
}

function demanderOrchestration(methode, corps) {
  if (orchestrationEnCours) return undefined;
  orchestrationEnCours = true;
  return tenter(async () => {
    try {
      montrerOrchestration(await appel(methode, "/orchestration", corps));
    } finally {
      orchestrationEnCours = false;
    }
  });
}

document.getElementById("bouton-configuration").addEventListener("click", () => {
  if (!document.getElementById("menu-configuration").hidden) demanderOrchestration("GET");
});
boutonOrchestration.addEventListener("click", (e) => {
  e.stopPropagation();
  return demanderOrchestration("POST", { active: boutonOrchestration.getAttribute("aria-checked") !== "true" });
});
