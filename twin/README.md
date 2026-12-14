# Digital twin et dashboard (P4 · Mohamed)

Une seule page web, servie par le moteur sur **http://localhost:8000** :
- **le digital twin** : le plan du port, avec les 5 zones colorées en temps réel, les drones (bleu ami, orange suspect ou violation, rouge intrus) et les capteurs (● Wokwi, ○ virtuels, gris si hors ligne) ;
- **l'aide à la décision** : chaque recommandation avec sa zone, son risque, sa justification et ses actions (terrain ou opérateur), le bouton **Exécuter**, puis le suivi de la commande (en attente, exécutée en … ms, échec avec « Réessayer ») ; tant que sirène ou projecteur tournent, le bouton **Arrêter la sirène et le projecteur** ;
- **le dashboard** : indicateurs (zones en alerte, recommandations en attente, délai moyen commande → accusé), état des capteurs, journal des 20 derniers événements, flotte D1 à D7 avec sa dernière position.

## Lancer

```bash
cd engine
uvicorn app.main:app
```

Puis ouvrir http://localhost:8000. Sans moteur, la page charge `etat_exemple.json` et l'indique en haut à droite. Pour forcer ce mode : http://localhost:8000/?exemple=1.

## Principes

- **La page ne décide rien.** Couleurs, statuts, risques et actions viennent du moteur (`docs/backbone.md`, section 10). Les tables de `app.js` (noms des zones, libellés des actions) ne servent qu'à l'affichage et reprennent `config/port_config.json`.
- **Deux messages envoyés au moteur** : `{"type": "executer", "reco_id": "R1"}` et `{"type": "arreter", "zone": "Z2"}` (arrêt de la dissuasion, constat n° 5).
- **Reconnexion automatique** au WebSocket (1 s, puis jusqu'à 10 s entre deux essais). Si la connexion tombe, la page garde le dernier état et indique depuis quand il est figé.
- **Sécurité** : tout texte reçu est inséré avec `textContent`, jamais avec `innerHTML`.
- **Capteur hors ligne** : les zones du capteur sont grisées et marquées « capteur hors ligne » (dernier état connu), et le bouton de leurs recommandations passe à « Exécution suspendue » : le moteur refuse d'agir sur des données figées (constat n° 7).
- **Valeurs des capteurs** : le champ `mesures` de l'état (constat n° 8) affiche « Son · RF · score » dans chaque zone.
- **Dissuasion** : le champ `dissuasion` de l'état liste les zones où sirène ou projecteur ont été déclenchés ; le bouton d'arrêt y est proposé, et le moteur envoie aussi `stop` tout seul à la clôture de l'incident.
- **Hiérarchie visuelle** : zone en intrusion avec contour pulsant et ⚠, drones amis plus discrets que l'intrus.
- **Dimension temporelle** : chaque zone affiche depuis quand elle est dans son état actuel (horloge du moteur).
- **Explicabilité** : chaque recommandation rappelle la méthode (risque = score de détection × criticité de la zone) avant la justification du moteur.
- **Indicateurs** : zones sous menace active (dont déjà traitées), recommandations en attente, capteurs disponibles, commandes en échec, drones amis identifiés, délai moyen commande → accusé.

## Fichiers

| Fichier | Rôle |
|---|---|
| `index.html` | Mise en page, plan SVG du port, styles |
| `app.js` | Connexion au moteur, affichage de l'état, bouton Exécuter |
| `etat_exemple.json` | État d'exemple cohérent avec la table de décision |

## Tester sans Wokwi

```bash
python simulator/virtual_nodes.py --scenario flotte --interactif
python engine/outils/faux_esp32.py --scenario intrus_z2
```

Les scénarios de démo et les plans de secours sont dans `tests/scenarios_demo.md`.
