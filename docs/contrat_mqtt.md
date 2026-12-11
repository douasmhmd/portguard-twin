# Contrat de messages PortGuard Twin, v0.2

> Fichier partagé. Toute modification passe par une pull request validée par **P2, P3 et P4**.
> Les règles métier (zones, drones, décisions) sont dans [`backbone.md`](backbone.md) et `config/port_config.json`.
> À figer en version v1 lors de la réunion du jour 1.

## 1. MQTT (broker HiveMQ Cloud, TLS, port 8883)

Préfixe de tous les topics : `portguard/`. Horodatage `ts` en secondes Unix.

| Topic | Émetteur → récepteur | QoS | Retenu |
|---|---|---|---|
| `portguard/esp01/telemetry` | ESP32 → moteur | 0 | non |
| `portguard/esp01/rid` | ESP32 → moteur | 1 | non |
| `portguard/esp01/status` | ESP32 → moteur (LWT) | 1 | **oui** |
| `portguard/esp01/cmd` | moteur → ESP32 | 1 | non |
| `portguard/esp01/ack` | ESP32 → moteur | 1 | non |
| `portguard/virt/telemetry` | nœuds virtuels → moteur | 0 | non |
| `portguard/virt/rid` | nœuds virtuels → moteur | 1 | non |
| `portguard/virt/status` | nœuds virtuels → moteur (LWT) | 1 | **oui** |

Zones par nœud : `esp01` → Z1, Z2, Z4 · `virt01` → Z3, Z5.

### Télémétrie (une zone par message)

Envoyée quand le niveau local change (après 3 lectures de confirmation), plus un signal de vie toutes les 10 s.

```json
{"node": "esp01", "zone": "Z2", "son": 0.78, "rf": 0.66, "score": 0.72, "niveau_local": "ROUGE", "ts": 1765480000}
```

- `score = 0,5 × son + 0,5 × rf`, toutes les valeurs entre 0 et 1.
- `niveau_local` : `VERT`, `ORANGE` ou `ROUGE`, calculé par la source avec ses seuils locaux. Il sert à l'alarme de repli.

### Remote ID

```json
{"node": "esp01", "rid": "D6", "zone": "Z2", "ts": 1765480001}
```

- `rid` : un drone de la flotte (`D1` à `D7`) ou `UNKNOWN`. Sans Remote ID, aucun message n'est envoyé.
- Le Remote ID reste valable 5 s pour la zone indiquée.
- **Boutons de l'ESP32** : B1 = `D1` (drone des réservoirs), B2 = `D6` (patrouille de sûreté), B3 = `UNKNOWN`. La zone envoyée est celle qui a le score le plus élevé au moment de l'appui. B4 acquitte l'alarme locale et ne publie rien.

### Statut (LWT)

```json
{"node": "esp01", "etat": "online"}
```

À la connexion, la source publie `online` (retenu). Le LWT publie `offline` si la connexion est perdue.

### Commande

```json
{"id": "C1", "type": "action", "zone": "Z2", "actions": ["servo", "sirene", "projecteur"], "ts": 1765480003}
{"id": "C2", "type": "config", "seuil_orange": 0.4, "seuil_rouge": 0.7, "ts": 1765480010}
```

- Seules les actions **physiques** sont envoyées : `servo`, `sirene`, `projecteur`, `led`, `stop`. Les actions opérateur (`alerte_pc`, `retour_base`…) restent dans le moteur et le twin.
- `zone` : `Z1`, `Z2` ou `Z4`.
- Règles de rejet : [`backbone.md`, section 8](backbone.md#8-validation-des-données-et-des-commandes).

### Accusé de réception

```json
{"id": "C1", "ok": true,  "detail": "execute", "ts": 1765480003}
{"id": "C3", "ok": false, "detail": "zone inconnue", "ts": 1765480020}
```

Sans `ack` après 3 s, le moteur marque la commande en échec.

## 2. WebSocket (moteur ↔ digital twin, en local)

Adresse : `ws://localhost:8000/ws`. Le format complet du message d'état est défini dans [`backbone.md`, section 10](backbone.md#10-le-message-détat-envoyé-au-twin), avec un exemple réel dans `twin/etat_exemple.json`.

Le twin envoie un seul type de message : `{"type": "executer", "reco_id": "R1"}`.

## Historique des versions

| Version | Date | Changement | Validé par |
|---|---|---|---|
| v0.1 | 11/12/2026 | Proposition initiale | |
| v0.2 | 11/12/2026 | Flotte D1 à D7, boutons B1 à B4, actions physiques seulement, renvoi au backbone | |
