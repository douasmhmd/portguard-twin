# Contrat de messages PortGuard Twin, v0.5

> Fichier partagé. Toute modification passe par une pull request validée par **P2, P3 et P4**.
> Les règles métier (zones, drones, décisions) sont dans [`backbone.md`](backbone.md) et `config/port_config.json`.
> À figer en version v1 lors de la réunion du jour 1.

## 1. MQTT (broker EMQX Cloud, TLS, port 8883)

Préfixe de tous les topics : `portguard/` (variable `TOPIC_PREFIX` du `.env`, la même pour le moteur, les nœuds virtuels et le firmware). Horodatage `ts` en secondes Unix. Mise en place du broker : [`emqx.md`](emqx.md).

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
- **Boutons de l'ESP32** : B1 = `D1` (drone des réservoirs), B2 = `D6` (patrouille de sûreté), B3 = `UNKNOWN`. Chaque bouton est **en bascule** (constat d'intégration n° 2) : un appui lance la diffusion du Remote ID, republiée toutes les 3 s, un second appui l'arrête, un appui sur un autre bouton change de drone. La zone envoyée est celle qui a le score le plus élevé, recalculée à chaque publication (un drone suit la zone qu'on monte ; sous le seuil de détection il garde sa dernière zone). Le Remote ID part avant la télémétrie confirmée du même changement. B4 acquitte l'alarme locale et ne publie rien.

### Statut (LWT)

```json
{"node": "esp01", "etat": "online"}
```

À la connexion, la source publie `online` (retenu). Le LWT publie `offline` si la connexion est perdue.

### Commande

```json
{"id": "C1", "type": "action", "zone": "Z2", "actions": ["servo", "sirene", "projecteur"], "ts": 1765480003}
{"id": "C2", "type": "config", "seuil_orange": 0.4, "seuil_rouge": 0.7, "ts": 1765480010}
{"id": "C3", "type": "action", "zone": "Z2", "actions": ["stop"], "ts": 1765480030}
```

- Seules les actions **physiques** sont envoyées : `servo`, `sirene`, `projecteur`, `led`, `stop`. Les actions opérateur (`alerte_pc`, `retour_base`…) restent dans le moteur et le twin.
- `zone` : `Z1`, `Z2` ou `Z4`. C'est **la zone de la recommandation exécutée** : servo et LED la visent (v0.5, constat n° 4 ; backbone, section 6). La sirène et le projecteur ne dépendent pas de la zone.
- `stop` (v0.5, constat n° 5) : envoyé seul, à la demande de l'opérateur ou à la clôture d'un incident qui avait déclenché sirène ou projecteur. `zone` est celle de l'incident ; l'ESP32 arrête sirène, projecteur et LED.
- Le moteur n'envoie jamais une action interdite dans la zone visée (par exemple pas de `sirene` quand la zone est Z4).
- Le moteur ne met **jamais une commande en file d'attente** : si le broker est injoignable, la commande est marquée en échec et l'opérateur réessaie. Une commande qui arrive de la file est donc toujours récente.
- Règles de rejet : [`backbone.md`, section 8](backbone.md#8-validation-des-données-et-des-commandes).

### Accusé de réception

```json
{"id": "C1", "ok": true,  "detail": "execute", "ts": 1765480003}
{"id": "C3", "ok": false, "detail": "zone inconnue", "ts": 1765480020}
```

Sans `ack` après 3 s, le moteur marque la commande en échec. Un `ack` tardif `ok: true` est tout de même accepté (la commande passe à exécutée). Le moteur ignore un `ack` en double.

### Règles de réception côté moteur

- Le champ `node` doit être celui du topic (`esp01` pour `portguard/esp01/...`, `virt01` pour `portguard/virt/...`), et la zone doit appartenir à ce nœud (`port_config.json`).
- Le champ `ts` est informatif : le moteur date les messages à leur **réception**. Une source dont l'horloge est fausse ne perturbe donc ni les délais ni le « capteur figé ».
- Un message de plus de 2 Ko, qui n'est pas un objet JSON, ou qui contient un nombre non fini est rejeté (`DONNEE_REJETEE`).
- Pour garder un drone présent, la source republie son Remote ID toutes les 3 s (il expire après 5 s).

## 2. WebSocket (moteur ↔ digital twin, en local)

Adresse : `ws://localhost:8000/ws`. Le format complet du message d'état est défini dans [`backbone.md`, section 10](backbone.md#10-le-message-détat-envoyé-au-twin), avec un exemple réel dans `twin/etat_exemple.json`.

Le twin envoie deux types de message (backbone, section 10) : `{"type": "executer", "reco_id": "R1"}` et, depuis v0.5, `{"type": "arreter", "zone": "Z2"}`.

## Historique des versions

| Version | Date | Changement | Validé par |
|---|---|---|---|
| v0.1 | 11/12/2026 | Proposition initiale | |
| v0.2 | 11/12/2026 | Flotte D1 à D7, boutons B1 à B4, actions physiques seulement, renvoi au backbone | |
| v0.3 (proposition P3) | 11/12/2026 | Précisions issues du codage du moteur : sens de `zone` dans `cmd`, pas de file d'attente des commandes, `ack` tardif et doublon, règles de réception. Aucun champ ajouté ni retiré. | P2 (firmware conforme) ; à valider par P4 |
| v0.4 (proposition P2) | 13/12/2026 | Boutons B1 à B3 en bascule, Remote ID republié toutes les 3 s, zone recalculée à chaque publication (constat n° 2). Aucun champ ajouté ni retiré. | à valider par P3 et P4 |
| v0.5 (proposition P4, partie moteur reprise) | 14/12/2026 | Broker EMQX Cloud. `zone` de `cmd` = zone de la recommandation (constat n° 4). Commande `stop` envoyée par le moteur et message twin `arreter` (constat n° 5). Aucun changement côté firmware : `stop` et les zones Z1, Z2, Z4 sont déjà acceptés. | à valider par P2 |
