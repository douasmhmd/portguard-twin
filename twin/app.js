// PortGuard Twin — logique de la page (P4).
// La page n'applique aucune règle : elle affiche l'état reçu du moteur.

// Faux message pour avancer sans attendre le moteur (format : docs/contrat_mqtt.md, section 2)
const etat_exemple = {
  type: "etat",
  zones: { Z2: { couleur: "ROUGE", risque: 0.65, statut: "intrus" } },
  drones: [{ rid: "D1", zone: "Z3", statut: "ami" }],
  noeuds: { esp01: "online", virt01: "online" },
  recommandation: {
    id: "R12", zone: "Z2", actions: ["servo", "sirene", "projecteur"],
    justification: "son 0,78 · RF 0,66 · sans Remote ID · zone silos (criticité 0,9)"
  },
  commande: null
};

function afficher(etat) {
  // TODO P4 : colorer les zones, placer les drones, remplir le panneau et le journal
  console.log("état reçu", etat);
}

// TODO P4 : remplacer par la connexion réelle quand le moteur est prêt
// const ws = new WebSocket(`ws://${location.host}/ws`);
// ws.onmessage = (e) => afficher(JSON.parse(e.data));
// function executer(recoId) { ws.send(JSON.stringify({ type: "executer", reco_id: recoId })); }

afficher(etat_exemple);
