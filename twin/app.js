// PortGuard Twin — logique de la page (P4 · Mohamed).
//
// Règle : la page n'applique AUCUNE règle de décision. Couleurs, statuts, risques et
// actions viennent du moteur (message d'état, docs/backbone.md section 10).
// Les tables ci-dessous ne servent qu'à l'affichage (libellés lisibles) ; elles reprennent
// les noms de config/port_config.json et doivent rester alignées avec lui.
//
// Sécurité : tout le texte reçu est inséré avec textContent, jamais avec innerHTML.
"use strict";

const NOMS_ZONES = {
  Z1: "Terminal énergie", Z2: "Terminal céréalier", Z3: "Terminal à conteneurs",
  Z4: "Gare passagers", Z5: "PC sûreté et base des drones",
};
const ACTIONS = {
  servo: ["Orienter la caméra vers la zone", "terrain"],
  sirene: ["Déclencher la sirène", "terrain"],
  projecteur: ["Allumer le projecteur de dissuasion", "terrain"],
  led: ["Signal lumineux local", "terrain"],
  stop: ["Arrêter la sirène et le projecteur", "terrain"],
  alerte_pc: ["Alerter le PC sûreté", "opérateur"],
  alerte_agents: ["Alerte discrète aux agents de la zone", "opérateur"],
  retour_base: ["Ordonner au drone de rentrer à sa base", "opérateur"],
  suspendre_transfert: ["Suspendre le transfert de carburant", "opérateur"],
  suspendre_levage: ["Suspendre le levage des portiques", "opérateur"],
  journaliser: ["Journaliser le passage", "opérateur"],
};
const STATUTS = { calme: "Calme", ami: "Drone ami", violation: "Violation d'accès", suspect: "Suspect", intrus: "Intrus" };
const COULEUR_DU_STATUT = { calme: "VERT", ami: "BLEU", violation: "ORANGE", suspect: "ORANGE", intrus: "ROUGE" };
// Couleur de l'icône du drone, et couleur plus claire de son étiquette (lisible sur le fond coloré de la zone).
const COULEURS_CSS = { BLEU: "#6aa9f0", ORANGE: "var(--orange)", ROUGE: "var(--rouge)", VERT: "var(--vert)" };
const COULEURS_ETIQUETTE = { BLEU: "#bcd9fb", ORANGE: "#ffd9a0", ROUGE: "#ffbdb7", VERT: "#b4f2cc" };
const COULEUR_EVENEMENT = {
  INTRUS: "ROUGE", ACK_ECHEC: "ROUGE", NOEUD_HORS_LIGNE: "ROUGE", VIOLATION: "ORANGE", SUSPECT: "ORANGE",
  RECOMMANDATION: "ORANGE", DRONE_AMI: "BLEU", COMMANDE_ENVOYEE: "BLEU", ACK_OK: "VERT",
  NOEUD_EN_LIGNE: "VERT", INCIDENT_CLOS: "VERT",
};
const NOEUDS = { esp01: "ESP32 Wokwi · Z1, Z2, Z4", virt01: "Nœuds virtuels · Z3, Z5" };
// Capteur de chaque zone (champ « source » de port_config.json), pour l'affichage seulement.
const NOEUD_DE_ZONE = { Z1: "esp01", Z2: "esp01", Z4: "esp01", Z3: "virt01", Z5: "virt01" };
const horsLigne = (etat, zone) => (etat.noeuds || {})[NOEUD_DE_ZONE[zone]] === "offline";

let ws = null;
let modeExemple = false;
let dernierEtat = null;
let recuA = 0;                       // heure locale de réception du dernier état
let delaiReconnexion = 1000;
const depuis = {};                  // zone -> {couleur, ts} : depuis quand la zone est dans son état
const recosVues = new Map();         // id -> recommandation (pour décrire les commandes après exécution)

// ------------------------------------------------------------------ petits outils DOM

const $ = (id) => document.getElementById(id);
const SVG_NS = "http://www.w3.org/2000/svg";

function el(tag, classe, texte) {
  const e = document.createElement(tag);
  if (classe) e.className = classe;
  if (texte !== undefined) e.textContent = texte;
  return e;
}
function svg(tag, attributs) {
  const e = document.createElementNS(SVG_NS, tag);
  for (const [k, v] of Object.entries(attributs)) e.setAttribute(k, v);
  return e;
}
const pourcent = (r) => `${Math.round((r || 0) * 100)} %`;
const heure = (ts) => new Date(ts * 1000).toLocaleTimeString("fr-FR");
function vider(noeud) { while (noeud.firstChild) noeud.removeChild(noeud.firstChild); }
// Écrit la première variante qui tient dans la largeur de la zone (évite qu'un texte déborde sur la zone voisine).
function ajusterTexte(texteSvg, variantes, largeurMax) {
  for (const v of variantes) {
    texteSvg.textContent = v;
    if (!v || texteSvg.getComputedTextLength() <= largeurMax) return;
  }
}

// ------------------------------------------------------------------ affichage de l'état

function afficher(etat) {
  if (!etat || etat.type !== "etat") return;
  dernierEtat = etat;
  recuA = Date.now();
  for (const r of etat.recommandations || []) recosVues.set(r.id, r);
  afficherZones(etat);
  afficherDrones(etat);
  afficherNoeuds(etat);
  afficherRecommandations(etat);
  afficherCommandes(etat);
  afficherIndicateurs(etat);
  afficherJournal(etat);
  afficherFlotte(etat);
}

function afficherZones(etat) {
  for (const [zone, s] of Object.entries(etat.zones || {})) {
    const groupe = $(`zone-${zone}`);
    if (!groupe) continue;
    groupe.classList.remove("etat-VERT", "etat-BLEU", "etat-ORANGE", "etat-ROUGE");
    groupe.classList.add(`etat-${s.couleur}`);
    const libelle = STATUTS[s.statut] || s.statut;
    const texte = s.risque > 0 ? `${libelle} · risque ${pourcent(s.risque)}` : libelle;
    const figee = horsLigne(etat, zone);
    groupe.classList.toggle("figee", figee);
    $(`statut-${zone}`).textContent = (s.couleur === "ROUGE" ? `⚠ ${texte}` : texte) + (figee ? " (donnée figée)" : "");
    // Ligne du dessous : capteur hors ligne, sinon valeurs des capteurs si le moteur les envoie (champ optionnel « mesures »).
    const m = (etat.mesures || {})[zone];
    // Dimension temporelle : heure du dernier changement d'état de la zone (horloge du moteur).
    if (!depuis[zone] || depuis[zone].couleur !== s.couleur) depuis[zone] = { couleur: s.couleur, ts: etat.ts };
    const quand = s.couleur !== "VERT" ? `depuis ${heure(depuis[zone].ts)}` : "";
    const principal = figee
      ? `Capteur ${NOEUD_DE_ZONE[zone]} hors ligne : dernier état connu`
      : m ? `Son ${pourcent(m.son)} · RF ${pourcent(m.rf)} · score ${String(m.score).replace(".", ",")}` : "";
    const largeur = Number(groupe.querySelector(".zone-fond").getAttribute("width")) - 32;
    ajusterTexte($(`mesure-${zone}`), [[principal, quand].filter(Boolean).join(" · "), principal || quand], largeur);
  }
}

function dessinerDrone(groupe, x, y, couleur, couleurTexte, etiquette, alerte, discret) {
  // Les drones amis restent visibles mais discrets : l'œil va d'abord à l'intrus.
  const g = svg("g", { transform: `translate(${x} ${y})${discret ? " scale(0.85)" : ""}`, opacity: discret ? 0.9 : 1 });
  if (alerte) g.appendChild(svg("circle", { class: "halo", cx: 0, cy: 0, r: 22, stroke: couleur }));
  g.appendChild(svg("line", { x1: -15, y1: -15, x2: 15, y2: 15, stroke: couleur, "stroke-width": 3 }));
  g.appendChild(svg("line", { x1: -15, y1: 15, x2: 15, y2: -15, stroke: couleur, "stroke-width": 3 }));
  for (const [dx, dy] of [[-15, -15], [15, -15], [-15, 15], [15, 15]]) {
    g.appendChild(svg("circle", { cx: dx, cy: dy, r: 7, fill: "var(--fond)", stroke: couleur, "stroke-width": 2.5 }));
  }
  g.appendChild(svg("circle", { cx: 0, cy: 0, r: 5, fill: couleur }));
  const t = svg("text", { class: "drone-etiquette", x: 0, y: 46, fill: couleurTexte });
  t.textContent = etiquette;
  g.appendChild(t);
  groupe.appendChild(g);
}

function afficherDrones(etat) {
  const parZone = {};
  for (const d of etat.drones || []) (parZone[d.zone] ||= []).push(d);
  for (const zone of Object.keys(NOMS_ZONES)) {
    const groupe = $(`drones-${zone}`);
    if (!groupe) continue;
    vider(groupe);
    const fond = $(`zone-${zone}`).querySelector(".zone-fond");
    const x0 = Number(fond.getAttribute("x"));
    const y0 = Number(fond.getAttribute("y"));
    const h = Number(fond.getAttribute("height"));
    (parZone[zone] || []).forEach((d, i) => {
      const couleur = COULEURS_CSS[COULEUR_DU_STATUT[d.statut]] || "var(--doux)";
      const couleurTexte = COULEURS_ETIQUETTE[COULEUR_DU_STATUT[d.statut]] || "var(--texte)";
      const etiquette = d.id ? `${d.id} · ${STATUTS[d.statut] || d.statut}` : `Sans Remote ID · ${STATUTS[d.statut] || d.statut}`;
      dessinerDrone(groupe, x0 + 95 + i * 150, y0 + h - 80, couleur, couleurTexte, etiquette, d.statut === "intrus", d.statut === "ami");
    });
  }
}

function afficherNoeuds(etat) {
  const liste = $("noeuds");
  vider(liste);
  for (const [noeud, statut] of Object.entries(etat.noeuds || {})) {
    const enLigne = statut === "online";
    document.querySelectorAll(`[data-noeud="${noeud}"]`).forEach((c) => c.classList.toggle("hors-ligne", !enLigne));
    const li = el("li");
    li.appendChild(el("span", `badge ${enLigne ? "VERT" : "ROUGE"}`, enLigne ? "En ligne" : "Hors ligne"));
    li.appendChild(el("span", "", `${noeud} · ${NOEUDS[noeud] || ""}`));
    liste.appendChild(li);
  }
}

function derniereCommande(etat, recoId) {
  const liste = (etat.commandes || []).filter((c) => c.recommandation === recoId);
  return liste.length ? liste[liste.length - 1] : null;
}

function afficherRecommandations(etat) {
  const conteneur = $("recommandations");
  vider(conteneur);
  const recos = etat.recommandations || [];
  // Zones encore en alerte dont la réponse a déjà été exécutée : on le montre à l'opérateur
  // (simple lecture de l'état, aucune décision prise ici).
  const zonesAvecReco = new Set(recos.map((r) => r.zone));
  const suivies = Object.entries(etat.zones || {})
    .filter(([z, s]) => (s.couleur === "ORANGE" || s.couleur === "ROUGE") && !zonesAvecReco.has(z));
  // Zones où le moteur a déclenché sirène ou projecteur sans les avoir encore arrêtés (constat n° 5).
  const dissuasion = etat.dissuasion || [];
  const suiviesZones = new Set(suivies.map(([z]) => z));
  if (!recos.length && !suivies.length && !dissuasion.length) {
    conteneur.appendChild(el("p", "vide", "Aucune recommandation en attente."));
    return;
  }
  for (const [zone, s] of suivies) {
    const carte = el("article", `reco ${s.couleur}`);
    const titre = el("div", "reco-titre");
    titre.appendChild(el("span", "", `${zone} · ${NOMS_ZONES[zone] || ""}`));
    titre.appendChild(el("span", `badge ${s.couleur}`, STATUTS[s.statut] || s.statut));
    carte.appendChild(titre);
    carte.appendChild(el("p", "justification", "Réponse exécutée. La zone reste en alerte : surveillance en cours jusqu'au départ du drone."));
    if (dissuasion.includes(zone)) carte.appendChild(piedArret(etat, zone));
    conteneur.appendChild(carte);
  }
  for (const zone of dissuasion.filter((z) => !suiviesZones.has(z))) {
    const carte = el("article", "reco ORANGE");
    const titre = el("div", "reco-titre");
    titre.appendChild(el("span", "", `${zone} · ${NOMS_ZONES[zone] || ""}`));
    titre.appendChild(el("span", "badge ORANGE", "Dissuasion active"));
    carte.appendChild(titre);
    carte.appendChild(el("p", "justification", "La sirène ou le projecteur déclenchés pour cette zone n'ont pas encore été arrêtés."));
    carte.appendChild(piedArret(etat, zone));
    conteneur.appendChild(carte);
  }
  for (const reco of recos) {
    const couleur = COULEUR_DU_STATUT[reco.statut] || "ORANGE";
    const carte = el("article", `reco ${couleur}`);

    const titre = el("div", "reco-titre");
    titre.appendChild(el("span", "", `${reco.zone} · ${NOMS_ZONES[reco.zone] || ""}`));
    titre.appendChild(el("span", `badge ${couleur}`, STATUTS[reco.statut] || reco.statut));
    carte.appendChild(titre);

    carte.appendChild(el("div", "risque", `Risque ${pourcent(reco.risque)} · ${reco.id} · incident ${reco.incident}`));
    const jauge = el("div", "jauge");
    const barre = el("div");
    barre.style.width = pourcent(Math.min(reco.risque || 0, 1)).replace(" ", "");
    jauge.appendChild(barre);
    carte.appendChild(jauge);
    carte.appendChild(el("div", "methode", "Risque = score de détection (son + RF) × criticité de la zone"));
    carte.appendChild(el("p", "justification", reco.justification || ""));

    const actions = el("ul", "actions");
    for (const a of reco.actions || []) {
      const [libelle, cible] = ACTIONS[a] || [a, ""];
      const li = el("li");
      li.appendChild(el("span", "", libelle));
      li.appendChild(el("span", "cible", cible));
      actions.appendChild(li);
    }
    carte.appendChild(actions);

    const pied = el("div", "reco-pied");
    const commande = derniereCommande(etat, reco.id);
    if (commande && commande.statut === "envoyee") {
      pied.appendChild(el("span", "", `Commande ${commande.id} envoyée, en attente de l'accusé de réception…`));
    } else {
      const bouton = el("button", "executer", commande && commande.statut === "echec" ? "Réessayer" : "Exécuter");
      bouton.type = "button";
      bouton.addEventListener("click", () => executer(reco.id, bouton, pied));
      pied.appendChild(bouton);
      if (horsLigne(etat, reco.zone)) {
        // Le moteur refuse d'exécuter sur des données figées (constat n° 7) : le bouton l'annonce.
        bouton.disabled = true;
        bouton.textContent = "Exécution suspendue";
        pied.appendChild(el("span", "note", "Capteur hors ligne : exécution suspendue jusqu'à son retour (données figées)."));
      } else if (commande && commande.statut === "echec") {
        pied.appendChild(el("span", "badge ROUGE", `Échec de ${commande.id} (voir le journal)`));
      } else if (reco.mode === "automatique") {
        pied.appendChild(el("span", "note", "Réponse automatique : elle part seule si aucun Remote ID ami n'arrive dans les secondes qui suivent."));
      }
    }
    carte.appendChild(pied);
    conteneur.appendChild(carte);
  }
}

function afficherCommandes(etat) {
  const liste = $("commandes");
  vider(liste);
  const commandes = (etat.commandes || []).slice(-5).reverse();
  if (!commandes.length) {
    liste.appendChild(el("li", "vide", "Aucune commande pour l'instant."));
    return;
  }
  for (const c of commandes) {
    const reco = recosVues.get(c.recommandation);
    const li = el("li");
    if (c.statut === "executee") {
      li.appendChild(el("span", "badge VERT", c.delai_ms ? `Exécutée en ${c.delai_ms} ms` : "Actions opérateur"));
    } else if (c.statut === "echec") {
      li.appendChild(el("span", "badge ROUGE", "Échec"));
    } else {
      li.appendChild(el("span", "badge GRIS", "En attente"));
    }
    // Une commande sans recommandation est un arrêt de la dissuasion (constat n° 5).
    const cible = reco ? `${reco.zone} · ${NOMS_ZONES[reco.zone] || ""}`
      : c.recommandation === null ? "Arrêt de la sirène et du projecteur" : c.recommandation;
    li.appendChild(el("span", "", `${c.id} · ${cible}`));
    liste.appendChild(li);
  }
}

function afficherIndicateurs(etat) {
  const enAlerte = Object.entries(etat.zones || {}).filter(([, z]) => z.couleur === "ORANGE" || z.couleur === "ROUGE");
  const zonesAvecReco = new Set((etat.recommandations || []).map((r) => r.zone));
  const traitees = enAlerte.filter(([zone]) => !zonesAvecReco.has(zone)).length;
  $("ind-alerte").textContent = enAlerte.length;
  $("ind-alerte-detail").textContent = traitees ? `(dont ${traitees} traitée${traitees > 1 ? "s" : ""})` : "";
  $("ind-recos").textContent = (etat.recommandations || []).length;
  const noeuds = Object.values(etat.noeuds || {});
  $("ind-capteurs").textContent = noeuds.length ? `${noeuds.filter((n) => n === "online").length}/${noeuds.length}` : "–";
  $("ind-echecs").textContent = (etat.commandes || []).filter((c) => c.statut === "echec").length;
  $("ind-amis").textContent = (etat.drones || []).filter((d) => d.statut === "ami").length;
  const delais = (etat.commandes || []).filter((c) => c.statut === "executee" && c.delai_ms > 0).map((c) => c.delai_ms);
  $("ind-delai").textContent = delais.length ? `${Math.round(delais.reduce((a, b) => a + b, 0) / delais.length)} ms` : "–";
}

function afficherJournal(etat) {
  const liste = $("journal");
  vider(liste);
  const evenements = (etat.journal || []).slice().reverse();
  if (!evenements.length) {
    liste.appendChild(el("li", "vide", "Aucun événement pour l'instant."));
    return;
  }
  for (const e of evenements) {
    const li = el("li");
    li.appendChild(el("span", "heure", heure(e.ts)));
    li.appendChild(el("span", `badge ${COULEUR_EVENEMENT[e.type] || "GRIS"}`, e.type));
    li.appendChild(el("span", "", `${e.zone ? e.zone + " · " : ""}${e.texte}`));
    liste.appendChild(li);
  }
}

function age(secondes) {
  if (secondes < 60) return `${Math.max(0, Math.round(secondes))} s`;
  if (secondes < 3600) return `${Math.round(secondes / 60)} min`;
  return `${Math.round(secondes / 3600)} h`;
}

function afficherFlotte(etat) {
  const corps = $("flotte");
  vider(corps);
  const maintenantServeur = etat.ts + (Date.now() - recuA) / 1000;
  const statuts = {};
  for (const d of etat.drones || []) if (d.id) statuts[d.id] = d.statut;
  for (const id of Object.keys(etat.flotte || {}).sort()) {
    const p = etat.flotte[id];
    const tr = el("tr");
    tr.appendChild(el("td", "", id));
    tr.appendChild(el("td", "", p.zone || "—"));
    const td = el("td");
    if (statuts[id]) td.appendChild(el("span", `badge ${COULEUR_DU_STATUT[statuts[id]]}`, STATUTS[statuts[id]]));
    else td.textContent = "—";
    tr.appendChild(td);
    tr.appendChild(el("td", "", p.vu_a ? age(maintenantServeur - p.vu_a) : "jamais vu"));
    corps.appendChild(tr);
  }
}

// ------------------------------------------------------------------ commande opérateur

function executer(recoId, bouton, pied) {
  envoyer({ type: "executer", reco_id: recoId }, bouton, pied);
}

// Deux messages possibles vers le moteur (backbone, section 10) : « executer » et « arreter ».
function envoyer(message, bouton, pied) {
  if (modeExemple || !ws || ws.readyState !== WebSocket.OPEN) {
    if (!pied.querySelector(".note")) {
      pied.appendChild(el("span", "note", "Mode exemple : le moteur n'est pas connecté, aucune commande n'est envoyée."));
    }
    return;
  }
  ws.send(JSON.stringify(message));
  bouton.disabled = true;
  bouton.textContent = "Envoi…";
}

// Pied de carte « Arrêter la sirène et le projecteur » : suit la dernière commande d'arrêt.
function piedArret(etat, zone) {
  const pied = el("div", "reco-pied");
  const arrets = (etat.commandes || []).filter((c) => c.recommandation === null);
  const dernier = arrets.length ? arrets[arrets.length - 1] : null;
  if (dernier && dernier.statut === "envoyee") {
    pied.appendChild(el("span", "", `Arrêt ${dernier.id} envoyé, en attente de l'accusé de réception…`));
    return pied;
  }
  const bouton = el("button", "executer arreter", dernier && dernier.statut === "echec" ? "Réessayer l'arrêt" : "Arrêter la sirène et le projecteur");
  bouton.type = "button";
  bouton.addEventListener("click", () => envoyer({ type: "arreter", zone }, bouton, pied));
  pied.appendChild(bouton);
  if (horsLigne(etat, zone)) {
    bouton.disabled = true;
    pied.appendChild(el("span", "note", "Capteur hors ligne : arrêt impossible jusqu'à son retour."));
  } else if (dernier && dernier.statut === "echec") {
    pied.appendChild(el("span", "badge ROUGE", `Échec de ${dernier.id} (voir le journal)`));
  }
  return pied;
}

// ------------------------------------------------------------------ connexion au moteur

function indiquerConnexion(classe, texte) {
  const badge = $("etat-connexion");
  badge.className = classe;
  badge.textContent = texte;
}

async function chargerExemple(raison) {
  modeExemple = true;
  indiquerConnexion("exemple", `Mode exemple · ${raison}`);
  try {
    const reponse = await fetch("etat_exemple.json", { cache: "no-store" });
    afficher(await reponse.json());
  } catch (err) {
    console.error("etat_exemple.json introuvable", err);
  }
}

function connecter() {
  const protocole = location.protocol === "https:" ? "wss" : "ws";
  ws = new WebSocket(`${protocole}://${location.host}/ws`);
  ws.addEventListener("open", () => {
    modeExemple = false;
    delaiReconnexion = 1000;
    indiquerConnexion("connecte", "Moteur connecté");
  });
  ws.addEventListener("message", (e) => {
    try { afficher(JSON.parse(e.data)); } catch (err) { console.error("message illisible", err); }
  });
  ws.addEventListener("close", () => {
    if (!dernierEtat || modeExemple) {
      chargerExemple("moteur non joignable");
    } else {
      indiquerConnexion("deconnecte", `Moteur déconnecté · données figées depuis ${new Date(recuA).toLocaleTimeString("fr-FR")}`);
    }
    setTimeout(connecter, delaiReconnexion);
    delaiReconnexion = Math.min(delaiReconnexion * 2, 10000);
  });
}

function demarrer() {
  setInterval(() => {
    $("horloge").textContent = new Date().toLocaleTimeString("fr-FR");
    if (dernierEtat) afficherFlotte(dernierEtat);
  }, 1000);
  const forcerExemple = new URLSearchParams(location.search).has("exemple");
  if (location.protocol === "file:" || forcerExemple) {
    chargerExemple(forcerExemple ? "demandé dans l'adresse" : "page ouverte sans serveur");
  } else {
    connecter();
  }
}

demarrer();
