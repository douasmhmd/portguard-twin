# Moteur de décision (P3)

Le moteur lit les messages MQTT, tient l'état de chaque zone, classe les drones, calcule le risque, produit la recommandation, pousse l'état au digital twin par WebSocket et publie les commandes. Il sert aussi la page du twin (dossier `twin/`).

## Lancer

```bash
cd engine
pip install -r requirements.txt
uvicorn app.main:app --reload
```

Puis ouvrir http://localhost:8000. Les identifiants sont lus dans le `.env` à la racine du dépôt.

## Fichiers

| Fichier | Rôle |
|---|---|
| `app/main.py` | Application FastAPI, WebSocket `/ws`, page du twin |
| `app/decision.py` | Règles : classification, risque, recommandation |
| `requirements.txt` | Dépendances Python |

## À faire

- [ ] Créer le cluster HiveMQ Cloud et un identifiant par client (`esp01`, `moteur`, `virt`)
- [ ] Rédiger la v1 de `docs/contrat_mqtt.md` et de `config/port_config.json` (jour 1)
- [ ] Connexion MQTT en TLS et abonnement aux topics du contrat
- [ ] Rejet des données incohérentes (valeurs hors de 0 à 1, capteur figé)
- [ ] Classification ami / violation / intrus, risque, recommandation avec justification
- [ ] « Exécuter » → commande → attente de l'`ack` (échec après `ack_timeout_s`)
- [ ] Journal SQLite des événements, commandes et accusés de réception
