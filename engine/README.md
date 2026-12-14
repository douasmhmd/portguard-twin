# Moteur de décision (P3)

Le moteur lit les messages MQTT, tient l'état de chaque zone, classe les drones, calcule le risque, produit la recommandation, pousse l'état au digital twin par WebSocket et publie les commandes. Il sert aussi la page du twin (dossier `twin/`).

## Lancer

```bash
cd engine
pip install -r requirements.txt
uvicorn app.main:app --reload
```

Puis ouvrir http://localhost:8000. Les identifiants sont lus dans le `.env` à la racine du dépôt (voir [`docs/emqx.md`](../docs/emqx.md)). Sans identifiants, le moteur démarre quand même, sans MQTT, avec un avertissement dans le log : utile pour développer le twin.
`http://localhost:8000/api/sante` indique si le broker est joignable. Le serveur n'écoute que sur 127.0.0.1 : ne pas ajouter `--host 0.0.0.0`.

## Tester

```bash
pip install -r engine/requirements.txt
pytest tests/                       # 15 cas de référence + tests du moteur et des constats
python engine/outils/faux_esp32.py --scenario intrus_z2    # sans Wokwi, avec le broker EMQX
```

## Fichiers

| Fichier | Rôle |
|---|---|
| `app/decision.py` | `decider()` : la table de décision (backbone, section 5). Fonction pure, rien en dur |
| `app/moteur.py` | État des zones, incidents, recommandations, commandes, accusés, message d'état. Sans réseau : testable |
| `app/validation.py` | Validation des messages reçus (backbone, section 8) et détection du capteur figé |
| `app/journal.py` | Journal SQLite : événements, commandes, accusés de réception |
| `app/mqtt_client.py` | Connexion TLS au broker EMQX Cloud, abonnements du contrat, publication |
| `app/configuration.py` | Chargement et vérification de `config/port_config.json` au démarrage |
| `app/main.py` | Application FastAPI, WebSocket `/ws`, page du twin |
| `outils/faux_esp32.py` | Faux ESP32 pour tester la chaîne sans Wokwi |
| `requirements.txt` | Dépendances Python |

## Comment le moteur décide (résumé)

1. Un message MQTT arrive : il est validé (type, plage, cohérence, nœud émetteur). Sinon : événement `DONNEE_REJETEE`, l'état ne change pas.
2. Pour chaque zone, `decider()` est appelée (une fois par Remote ID valide, 5 s) ; la sortie la plus grave donne la couleur de la zone.
3. Zone ORANGE ou ROUGE : un incident s'ouvre et une recommandation est créée. En mode `automatique` (Z1, intrus), la commande part sans clic, après un **délai de grâce** de 3 s si aucun Remote ID n'est encore arrivé (un drone ami peut s'annoncer juste après la télémétrie).
4. « Exécuter » : seules les actions physiques partent en `cmd`, vers **la zone de la recommandation** (servo compris) ; une action interdite dans la zone est retirée. Les actions opérateur restent dans le twin.
5. L'`ack` de l'ESP32 passe la commande en `executee`, ou en `echec` (refus, ou 3 s sans réponse). Un nouvel essai est possible depuis la même recommandation.
6. Sirène ou projecteur déclenchés : la zone apparaît dans `dissuasion` et le twin propose « Arrêter la sirène et le projecteur » (commande `stop`).
7. Zone revenue en VERT ou BLEU : l'incident se clôt (`INCIDENT_CLOS`) et le moteur envoie `stop` si l'incident avait déclenché la dissuasion (sauf si une autre zone en a encore besoin).
8. Capteur hors ligne : ses zones gardent leur dernier état, sans nouvelle décision ; « Exécuter » est refusé jusqu'à son retour. Une zone sans télémétrie depuis 30 s perd sa mesure.

Le détail et les choix de sécurité sont dans `docs/rapport/chapitre_architecture_logicielle.tex`.

## Limites assumées

- Après une perte du nœud, la zone garde son dernier état (le twin la grise et indique « capteur hors ligne ») : on ne cache pas une alerte parce que le capteur s'est tu. En contrepartie, aucune action n'est possible sur cette zone tant que le capteur est absent.
- Une commande qui échoue n'est jamais retentée toute seule (une sirène en retard n'a pas de sens) : l'opérateur relance.
- Le délai de grâce de Z1 retarde de 3 s la dissuasion contre un vrai intrus sans Remote ID. C'est le prix de l'absence de fausse alarme pour un drone ami ; la valeur est dans `port_config.json` (`delai_grace_auto_s`).
- Le moteur ne sait pas si l'alarme a été acquittée localement (bouton B4) : la zone reste dans `dissuasion` jusqu'à un `stop`, qui est sans effet si tout est déjà éteint.

## À faire

- [x] Coder `decider()` dans `app/decision.py` : `pytest tests/` passe les 15 cas de référence (backbone.md, section 5)
- [x] Rejet des données incohérentes (valeurs hors de 0 à 1, score incohérent, zone du mauvais nœud, capteur figé)
- [x] Plusieurs Remote ID dans une zone : garder la sortie la plus grave
- [x] Cycle de vie des incidents et événements du journal (backbone.md, sections 7 et 9)
- [x] Message d'état complet vers le twin (backbone.md, section 10)
- [x] « Exécuter » → commande → attente de l'`ack` (échec après `ack_timeout_s`)
- [x] Journal SQLite des événements, commandes et accusés de réception
- [x] Connexion MQTT en TLS et abonnement aux topics du contrat (code prêt, testé sur un broker local sans TLS)
- [x] Corrections des constats d'intégration n° 1, 3, 4, 5, 6, 7 et 8 (`tests/constats_integration.md`, `tests/test_constats.py`)
- [x] Broker : EMQX Cloud, un identifiant par client (`esp01`, `moteur`, `virt`), créé par Omar
- [ ] Restreindre les droits par topic (liste blanche) : voir `docs/emqx.md`, section 3
- [ ] Faire valider en v1 `docs/backbone.md`, `docs/contrat_mqtt.md` et `config/port_config.json` (jour 1, avec P2 et P4)
- [ ] Tester la connexion TLS réelle à EMQX et le scénario de la règle d'or avec le firmware de P2
- [ ] Preuves : captures et journaux dans `tests/preuves/` pour T2 à T7 et T10
