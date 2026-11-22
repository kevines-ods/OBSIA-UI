// Le cran « sorties assumées » à l'écran (2026-11-22) : l'option se propose
// dans le champ du niveau de la session — et pas dans celui d'une version —
// le mot exact se demande avant l'envoi, annuler n'envoie rien, et le temps
// restant s'affiche tant que l'échéance vit, puis disparaît.
// Usage : node tests/sorties_assumees.mjs <url de la page avec jeton>
import { attendre, emettre, ouvrirNavigateur } from "./chromium.mjs";

const [url] = process.argv.slice(2);

const dans = (id, valeur) => `!![...document.getElementById("${id}").options].find((o) => o.value === "${valeur}")`;

const n = await ouvrirNavigateur();
try {
  await n.s("Page.navigate", { url });
  await attendre(2500);

  const ecran = {
    scenario: "ecran",
    optionSession: await n.evaluer(`(()=>{return ${dans("choix-niveau", "sorties assumées")}})()`),
    optionVersion: await n.evaluer(`(()=>{const s=document.getElementById("version-niveau");return !!s && [...s.options].some((o)=>o.value==="sorties assumées")})()`),
  };
  // Le rendu du temps restant, éprouvé tel : une échéance future s'affiche,
  // une passée ou absente se cache.
  const future = await n.evaluer(`(()=>{const d=new Date(Date.now()+3540000);const e=d.toISOString();majSortiesAssumees(e);
    const el=document.getElementById("sorties-assumees");return {active: !el.hidden, texte: el.hidden ? null : el.textContent}})()`);
  ecran.active = future.active;
  ecran.texte = future.texte;
  ecran.expiree = await n.evaluer(`(()=>{majSortiesAssumees(new Date(Date.now()-1000).toISOString());
    return !document.getElementById("sorties-assumees").hidden})()`);
  ecran.sansCran = await n.evaluer(`(()=>{majSortiesAssumees("");return !document.getElementById("sorties-assumees").hidden})()`);
  emettre(ecran);

  // Le geste : choisir l'option demande le mot ; écrire « sorties assumées »
  // l'envoie avec sa confirmation, annuler n'envoie rien.
  const gesteJS = `
    var capt = null; var repondus = [];
    appel = async (methode, chemin, corps) => { if (methode === "POST") capt = { methode, chemin, corps }; return {}; };
    prompt = () => " sorties  assumées ";
    idSessionCourante = "0123456789abcdef0123456789abcdef";
    dernierEtat = { id: idSessionCourante, tours: [] };
    const sel = document.getElementById("choix-niveau");
    sel.value = "sorties assumées";
    sel.dispatchEvent(new Event("change"));
    (()=>{})()`;
  await n.evaluer(gesteJS);
  await attendre(300);
  const apresMot = await n.evaluer("({envoye: capt && capt.corps})");
  await n.evaluer("capt = null; prompt = () => null; sel.value = \"sorties assumées\"; sel.dispatchEvent(new Event(\"change\")); (()=>{})()");
  await attendre(300);
  const apresAnnulation = await n.evaluer("({rien: capt === null})");
  emettre({ scenario: "geste", envoye: apresMot.envoye, annuleEnvoieRien: apresAnnulation.rien });
} finally {
  n.fermer();
}
