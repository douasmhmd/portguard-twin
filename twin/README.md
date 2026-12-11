# Digital twin et dashboard (P4)

Page web servie par le moteur sur http://localhost:8000. Elle **ne calcule rien** : elle affiche l'état reçu du moteur par WebSocket (`ws://localhost:8000/ws`) et lui transmet le clic de l'opérateur.

## Organisation de la page

| Zone de la page | Contenu |
|---|---|
| Gauche : carte du port | Plan SVG des 5 zones colorées, nœuds capteurs, drones bleu / orange / rouge |
| Droite : panneau de décision | Recommandation et justification, bouton « Exécuter », statut de l'accusé de réception |
| Bas : supervision | État des nœuds (en ligne / hors ligne), journal des événements, indicateurs |

## À faire

- [ ] Plan SVG du port type (voir la note de cadrage, page 2)
- [ ] Connexion WebSocket et mise à jour de la carte à chaque message `etat`
- [ ] Panneau de décision et envoi de `{"type": "executer", "reco_id": ...}`
- [ ] Commencer avec `etat_exemple.json` sans attendre le moteur : il suit exactement le format de [`docs/backbone.md`](../docs/backbone.md), section 10
- [ ] Afficher aussi la flotte (dernière position connue des drones D1 à D7)
- [ ] Ne recoder **aucune** règle de décision dans la page : couleurs, statuts et actions viennent du moteur
