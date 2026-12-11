// PortGuard Twin — logique de la page (P4 · Mohamed).
// La page n'applique aucune règle : elle affiche l'état reçu du moteur.
// Format du message d'état : docs/backbone.md, section 10.

function afficher(etat) {
  // TODO P4 : colorer les 5 zones, placer les drones, remplir le panneau et le journal
  console.log("état reçu", etat);
}

// Étape 1 : travailler avec l'exemple, cohérent avec la table de décision
fetch("etat_exemple.json")
  .then((r) => r.json())
  .then(afficher);

// Étape 2 : passer au vrai moteur quand il est prêt (décommenter)
// const ws = new WebSocket(`ws://${location.host}/ws`);
// ws.onmessage = (e) => afficher(JSON.parse(e.data));
// function executer(recoId) { ws.send(JSON.stringify({ type: "executer", reco_id: recoId })); }
