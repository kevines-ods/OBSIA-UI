// Le fil sur téléphone (2026-11-16) : catalogue retiré du formulaire, menu « + »
// à gauche d'Envoyer (version et niveau), micro entre Envoyer et Arrêter —
// grisé avec son explication quand la dictée ne peut pas marcher —, texte du
// fil réduit, et la page Configuration → Voix. Mesuré dans un vrai Chromium.

import { attendre, emettre, ouvrirNavigateur } from "./chromium.mjs";

const url = process.argv[2];
const { s, evaluer, fermer } = await ouvrirNavigateur();
const touche = async (key, code) => {
  for (const type of ["keyDown", "keyUp"]) await s("Input.dispatchKeyEvent", { type, key, code, windowsVirtualKeyCode: code === "Escape" ? 27 : code === "ArrowDown" ? 40 : 0 });
};
try {
  await s("Emulation.setDeviceMetricsOverride", { width: 390, height: 844, deviceScaleFactor: 1, mobile: true });
  await s("Page.navigate", { url });
  await attendre(1500);
  await evaluer(`fetch("/sessions?token=j", {method:"POST", headers:{"Content-Type":"application/json"}, body: JSON.stringify({agent:"assistant"})}).then(() => 1)`);
  await s("Page.navigate", { url });
  await attendre(2500);
  await evaluer(`(() => { const f = document.getElementById("fermer-tiroir"); if (f && f.offsetParent) f.click(); })()`);
  await attendre(300);

  emettre({ scenario: "catalogue", ...(await evaluer(`(() => {
    const c = document.getElementById("version-catalogue");
    return { present: !!c, cache: !!c && !!c.closest("[hidden]") };
  })()`)) });

  emettre({ scenario: "rangee", ...(await evaluer(`(() => {
    const r = (id) => { const e = document.getElementById(id); return e ? e.getBoundingClientRect() : null; };
    const plus = r("bouton-options"), env = r("bouton-lancer"), mic = r("bouton-dicter"), stop = r("bouton-arreter");
    const menu = document.getElementById("menu-options");
    return {
      plusAGauche: !!plus && plus.width > 0 && plus.right <= env.left + 0.5 && Math.abs(plus.top - env.top) < 4,
      microEntre: !!mic && mic.width > 0 && mic.left >= env.right - 0.5 && mic.right <= stop.left + 0.5 && Math.abs(mic.top - env.top) < 4,
      menuFerme: !!menu && menu.hidden,
      expanded: document.getElementById("bouton-options")?.getAttribute("aria-expanded"),
      controls: document.getElementById("bouton-options")?.getAttribute("aria-controls"),
      niveauDansMenu: !!menu && menu.contains(document.getElementById("choix-niveau")),
      versionDansMenu: !!menu && menu.contains(document.getElementById("menu-versions-session")),
    };
  })()`)) });

  await evaluer(`document.getElementById("bouton-options").click()`);
  await attendre(100);
  const ouvert = await evaluer(`(() => { const m = document.getElementById("menu-options"); const r = m.getBoundingClientRect();
    return { visible: !m.hidden && r.width > 0, dansLaVue: r.top >= 0 && r.bottom <= innerHeight && r.left >= 0 && r.right <= innerWidth,
      expanded: document.getElementById("bouton-options").getAttribute("aria-expanded") }; })()`);
  await evaluer(`document.getElementById("menu-options").querySelector(".ligne-plus").focus()  // 2026-12-13 : le niveau n'est plus une liste visible`);
  await touche("ArrowDown", "ArrowDown");
  ouvert.flecheGardeLeMenu = await evaluer(`!document.getElementById("menu-options").hidden`);
  await touche("Escape", "Escape");
  await attendre(50);
  ouvert.echapFerme = await evaluer(`document.getElementById("menu-options").hidden && document.activeElement.id === "bouton-options"`);
  await evaluer(`document.getElementById("bouton-options").click()`);
  await evaluer(`document.getElementById("tache").click()`);
  ouvert.clicDehorsFerme = await evaluer(`document.getElementById("menu-options").hidden`);
  emettre({ scenario: "menu", ...ouvert });

  // Le micro : 127.0.0.1 est un contexte sûr ; aucun STT configuré.
  const micro = async () => evaluer(`(async () => { await chargerVoix(); const b = document.getElementById("bouton-dicter");
    b.click(); await new Promise((r) => setTimeout(r, 50));
    return { visible: !b.hidden && b.getBoundingClientRect().width > 0, grise: b.getAttribute("aria-disabled") === "true",
      titre: b.title, etat: document.getElementById("voix-etat").textContent,
      lienConfig: !!document.querySelector("#voix-etat [data-ouvrir-voix]") }; })()`);
  emettre({ scenario: "micro-non-configure", ...(await micro()) });
  await evaluer(`fetch("/voix/reglages?token=j", {method:"POST", headers:{"Content-Type":"application/json"}, body: JSON.stringify({stt_url:"http://127.0.0.1:9/v1"})}).then(() => 1)`);
  await attendre(200);
  await evaluer(`Object.defineProperty(window, "isSecureContext", { value: false, configurable: true }) && 1`);
  emettre({ scenario: "micro-http", ...(await micro()) });
  await evaluer(`Object.defineProperty(window, "isSecureContext", { value: true, configurable: true }) && 1`);
  emettre({ scenario: "micro-actif", ...(await evaluer(`(async () => { await chargerVoix(); const b = document.getElementById("bouton-dicter");
    return { visible: !b.hidden, grise: b.getAttribute("aria-disabled") === "true", label: b.getAttribute("aria-label") }; })()`)) });

  emettre({ scenario: "police", ...(await evaluer(`(() => {
    const b = document.createElement("div"); b.className = "panel bulle-agent"; b.innerHTML = '<div class="panel-body">x</div>';
    document.getElementById("tache").appendChild(b);
    const px = parseFloat(getComputedStyle(b.querySelector(".panel-body")).fontSize); b.remove(); return { px };
  })()`)) });

  // La page Voix.
  await evaluer(`document.getElementById("bouton-configuration").click()`);
  await evaluer(`document.getElementById("bouton-voix").click()`);
  await attendre(800);
  const page = await evaluer(`(() => { const v = (id) => document.getElementById(id)?.value;
    return { ouverte: document.getElementById("voix-reglages")?.style.display === "block",
      stt: v("voix-stt-url"), modele: v("voix-stt-modele"), tts: v("voix-tts-url") }; })()`);
  await evaluer(`(() => { document.getElementById("voix-stt-modele").value = "large-v3"; document.getElementById("bouton-enregistrer-voix").click(); })()`);
  await attendre(500);
  page.enregistre = await evaluer(`fetch("/voix/reglages?token=j").then((r) => r.json()).then((d) => d.stt_modele)`);
  await evaluer(`document.getElementById("bouton-tester-voix").click()`);
  await attendre(4000);
  page.resultat = await evaluer(`document.getElementById("voix-test-resultat").textContent`);
  page.sansCle = await evaluer(`!document.querySelector("#voix-reglages input[type=password]")`);
  emettre({ scenario: "page-voix", ...page });
} finally {
  fermer();
}
