# Contrat de messages PortGuard Twin, v0.1

> Fichier partagé. Toute modification passe par une pull request validée par **P2, P3 et P4**.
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

### Télémétrie (une zone par message)

Envoyée quand le niveau local change, plus un signal de vie toutes les 10 s.

```json
{"node": "esp01", "zone": "Z2", "son": 0.78, "rf": 0.66, "score": 0.72, "niveau_local": "ROUGE", "ts": 1765480000}
```

- `son`, `rf`, `score` : valeurs entre 0 et 1. Une valeur hors plage est une **donnée incohérente** : le moteur la rejette.
- `niveau_local` : `VERT`, `ORANGE` ou `ROUGE`, calculé par l'ESP32 avec les seuils locaux. Il sert à l'alarme de repli.

### Remote ID

```json
{"node": "esp01", "rid": "D1", "zone": "Z3", "ts": 1765480001}
```

- `rid` : `D1`, `D2`, `D3` ou `UNKNOWN`. Si aucun Remote ID n'est reçu, aucun message n'est envoyé : le drone est considéré **sans Remote ID**.
- Un Remote ID reste valable `rid_validite_s` secondes pour la zone indiquée (voir `port_config.json`).

### Statut (LWT)

```json
{"node": "esp01", "etat": "online"}
```

À la connexion, l'ESP32 publie `online` (retenu). Le LWT publie `offline` si la connexion est perdue.

### Commande

Deux types de commande :

```json
{"id": "C0042", "type": "action", "zone": "Z2", "actions": ["servo", "sirene", "projecteur"], "ts": 1765480003}
{"id": "C0043", "type": "config", "seuil_orange": 0.4, "seuil_rouge": 0.7, "ts": 1765480010}
```

- `actions` autorisées : `servo`, `sirene`, `projecteur`, `led`, `stop`.
- `zone` autorisées sur l'ESP32 : `Z1`, `Z2`, `Z4`.
- Seuils autorisés : entre 0 et 1, avec `seuil_orange` < `seuil_rouge`.
- Tout le reste est une **commande invalide** : elle est rejetée, avec un `ack` à `false`.

### Accusé de réception

```json
{"id": "C0042", "ok": true,  "detail": "execute", "ts": 1765480003}
{"id": "C0044", "ok": false, "detail": "zone inconnue", "ts": 1765480020}
```

Le moteur affiche l'échec d'une commande si aucun `ack` n'arrive après `ack_timeout_s` secondes.

## 2. WebSocket (moteur ↔ digital twin, en local)

Adresse : `ws://localhost:8000/ws`.

**Moteur → twin** : l'état complet, envoyé à chaque changement.

```json
{
  "type": "etat",
  "zones": {"Z2": {"couleur": "ROUGE", "risque": 0.65, "statut": "intrus"}},
  "drones": [{"rid": "D1", "zone": "Z3", "statut": "ami"}],
  "noeuds": {"esp01": "online", "virt01": "online"},
  "recommandation": {"id": "R12", "zone": "Z2", "actions": ["servo", "sirene", "projecteur"],
                     "justification": "son 0,78 · RF 0,66 · sans Remote ID · zone silos (criticité 0,9)"},
  "commande": {"id": "C0042", "statut": "ack_ok"}
}
```

**Twin → moteur** : le clic de l'opérateur.

```json
{"type": "executer", "reco_id": "R12"}
```

## Historique des versions

| Version | Date | Changement | Validé par |
|---|---|---|---|
| v0.1 | | Proposition initiale | |
