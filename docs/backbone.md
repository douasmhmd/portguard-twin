# Backbone PortGuard Twin, v0.3

> **Ce document et `config/port_config.json` sont la source unique de vérité.**
> Avant de coder, chaque membre lit ce document en entier. En cas de doute, on ne devine pas : on ouvre une issue.
> Ordre de priorité en cas de contradiction : `port_config.json` > `backbone.md` > `contrat_mqtt.md` > PDF de cadrage.
> Version à figer en v1 lors de la réunion du jour 1.
> v0.3 (14/12/2026) : corrections des constats d'intégration n° 1, 3, 4, 5, 7 et 8 (`tests/constats_integration.md`). Les passages modifiés portent la mention « v0.3 ».

## 1. Le port type en une vue

```mermaid
flowchart LR
  subgraph Mer
    M[Chenal d'accès]
  end
  subgraph Quais
    Z1["Z1 · Terminal énergie<br/>criticité 0,95 · automatique"]
    Z2["Z2 · Terminal céréalier<br/>criticité 0,9"]
    Z3["Z3 · Terminal à conteneurs<br/>criticité 0,6"]
  end
  subgraph Terre
    Z4["Z4 · Gare passagers<br/>criticité 0,8 · sans sirène"]
    Z5["Z5 · PC sûreté et base drones<br/>criticité 0,5"]
  end
  M --- Quais
  Quais --- Terre
```

## 2. Les 5 zones

| Zone | Nom | Menace principale | Criticité | Capteurs | Mode si intrus | Réponse « intrus » | Réponse « suspect » | Interdit |
|---|---|---|---|---|---|---|---|---|
| Z1 | Terminal énergie (carburant, GNL) | Sabotage, explosion (zone ATEX) | 0,95 | ESP32 (Wokwi) | **automatique** | servo, sirène, projecteur, alerte PC, suspendre transfert | servo, alerte PC | — |
| Z2 | Terminal céréalier (silos) | Atteinte à l'approvisionnement alimentaire | 0,9 | ESP32 (Wokwi) | validation | servo, sirène, projecteur, alerte PC | servo, alerte PC | — |
| Z3 | Terminal à conteneurs | Contrebande par largage, collision portiques | 0,6 | Nœud virtuel | validation | alerte PC, suspendre levage | alerte PC | — |
| Z4 | Gare maritime passagers | Atteinte aux personnes, panique | 0,8 | ESP32 (Wokwi) | validation | servo, LED, alerte agents | servo, alerte agents | **sirène** |
| Z5 | PC sûreté et base des drones | Reconnaissance, espionnage | 0,5 | Nœud virtuel | validation | alerte PC | alerte PC | — |

## 3. La flotte du port : 1 ou 2 drones par zone

| Drone | Mission | Base | Zones autorisées | Créneau |
|---|---|---|---|---|
| D1 | Inspection des réservoirs | Z1 | Z1, Z5 | — |
| D2 | Inspection des silos | Z2 | Z2, Z5 | — |
| D3 | Inventaire du terre-plein | Z3 | Z3, Z5 | — |
| D4 | Inspection des portiques | Z3 | Z3, Z5 | Z3 : 06:00 à 22:00 |
| D5 | Surveillance des flux passagers | Z4 | Z4, Z5 | — |
| D6 | Patrouille de sûreté 1 | Z5 | Z2, Z3, Z4, Z5 | — |
| D7 | Patrouille de sûreté 2 | Z5 | Z2, Z3, Z4, Z5 | — |

Règle métier : **aucun drone n'entre dans Z1 (zone ATEX) sauf D1**, conçu pour y voler. Une patrouille de sûreté au-dessus de Z1 est donc une violation.

## 4. Le pipeline : qui fait quoi

```mermaid
flowchart LR
  A["Source<br/>ESP32 ou simulateur"] -->|telemetry, rid| B["Moteur<br/>validation"]
  B --> C["État de zone<br/>+ décision"]
  C --> D["Incident<br/>+ recommandation"]
  D -->|WebSocket etat| E["Digital twin"]
  E -->|executer, arreter| F["Commande<br/>cmd MQTT"]
  D -->|mode automatique| F
  F --> A
  A -->|ack| B
```

| Étape | Où | Responsable | Règle |
|---|---|---|---|
| Mesure son + RF | Source | Omar (ESP32), Mohamed (virtuel) | Valeurs entre 0 et 1 |
| Score | Source | Omar, Mohamed | `score = 0,5 × son + 0,5 × rf` |
| Confirmation | Source | Omar, Mohamed | Un changement de niveau est confirmé après **3 lectures** consécutives |
| Publication | Source | Omar, Mohamed | Quand le niveau change + signal de vie toutes les 10 s |
| Validation | Moteur | Ziyad | Section 8 |
| Décision | Moteur | Ziyad | Section 5, fonction pure `decider()` |
| Incident, commande, ack | Moteur | Ziyad | Sections 6 et 7 |
| Affichage, clic | Twin | Mohamed | Section 10 : le twin ne calcule rien |

## 5. La table de décision

Fonction pure, sans état : `decider(entree, config) -> sortie`, dans `engine/app/decision.py`.

**Entrée** : `{"zone": "Z2", "score": 0.72 | null, "rid": "D6" | "UNKNOWN" | null, "heure": "14:00"}`
`rid` vaut `null` si aucun Remote ID valide (moins de 5 s) n'est associé à la zone.

**Règles, appliquées dans cet ordre (la première qui s'applique gagne) :**

| # | Condition | Statut | Couleur | Risque | Actions | Mode |
|---|---|---|---|---|---|---|
| R1 | Pas de présence : `score < 0,4` (ou `null`) **et** `rid` nul | `calme` | VERT | 0 | aucune | `aucun` |
| R2 | `rid` dans la flotte, zone autorisée, créneau respecté | `ami` | BLEU | 0 | `journaliser` | `journal` |
| R3 | `rid` dans la flotte, mais zone non autorisée **ou** hors créneau | `violation` | ORANGE | score × criticité | `reponse_violation` | `validation` |
| R4 | Sinon (`rid` = `UNKNOWN` ou nul) et risque ≥ 0,5 | `intrus` | ROUGE | score × criticité | `reponse_intrus` de la zone | `mode` de la zone |
| R5 | Sinon | `suspect` | ORANGE | score × criticité | `reponse_suspect` de la zone | `validation` |

Précisions :
- **Risque** = `score × criticité`, arrondi à 2 décimales **avant** la comparaison au seuil. Si `score` est `null`, il vaut 0.
- Un drone de la flotte présent seulement par son Remote ID (score faible) est bien détecté : c'est le cas d'un drone posé à sa base.
- Plusieurs Remote ID valides dans une même zone : le moteur appelle `decider()` pour chacun et garde la sortie la plus grave pour la couleur de la zone (ROUGE > ORANGE > BLEU > VERT). Chaque drone garde son propre statut dans la liste `drones`.
- Limite assumée de la maquette : les capteurs ne séparent pas deux drones dans une même zone. Un drone sans Remote ID qui vole à côté d'un drone ami n'est pas distingué.
- Une action listée dans `actions_interdites` de la zone ne doit **jamais** sortir du moteur.
- **v0.3 · Mesure périmée** (constat n° 3) : une zone qui ne reçoit plus de télémétrie depuis `hors_ligne_apres_s` (30 s) perd sa mesure ; son `score` vaut alors `null`. Les sources envoient un signal de vie par zone toutes les 10 s, donc une zone vivante ne périme jamais.
- **v0.3 · Capteur hors ligne** (constat n° 7) : quand le nœud d'une zone est `offline` (LWT ou 30 s sans message), la zone garde son **dernier état connu** (on ne masque pas une alerte parce que le capteur s'est tu), mais le moteur ne prend **aucune nouvelle décision** sur ces données figées : pas de nouvelle recommandation, pas de commande automatique, et « Exécuter » est refusé (`DONNEE_REJETEE`, « exécution suspendue »). Tout reprend au retour du nœud.

**Sortie** : `{"zone", "statut", "couleur", "risque", "actions", "mode", "justification"}`.
La justification est une phrase lisible par l'opérateur, par exemple : `score 0,72 · sans Remote ID · zone silos (criticité 0,9)`.

**Contrôle** : `pytest tests/` exécute les **15 cas de référence** de `tests/cas_reference.json`. Le moteur est conforme quand les 15 passent.

## 6. Le catalogue des actions

| Action | Cible | Effet |
|---|---|---|
| `servo` | ESP32 | Oriente la caméra vers la zone (Z1 0°, Z2 90°, Z4 180°) |
| `sirene` | ESP32 | Déclenche la sirène |
| `projecteur` | ESP32 | Allume le projecteur de dissuasion (relais) |
| `led` | ESP32 | Signal lumineux local |
| `stop` | ESP32 | Arrête la sirène et le projecteur |
| `alerte_pc`, `alerte_agents`, `retour_base`, `suspendre_transfert`, `suspendre_levage`, `journaliser` | Opérateur | Affichées dans le twin et journalisées, **jamais envoyées à l'ESP32** |

Quand une commande est envoyée, le moteur ne met dans le message MQTT `cmd` que les actions dont la cible est le nœud de la zone (`esp01`).

**v0.3 · Zone visée** (constat n° 4) : la commande vise **la zone de la recommandation exécutée**, servo compris. L'opérateur obtient ce que la carte affiche ; une autre zone en alerte a sa propre recommandation. (v0.2 : le servo visait la zone au risque le plus élevé et emportait toute la commande, donc la LED de Z4 pouvait partir vers Z1.)

**v0.3 · Arrêt de la dissuasion** (constat n° 5) : sirène et projecteur sont uniques sur l'ESP32. Le moteur retient les zones où une commande avec `sirene` ou `projecteur` a été exécutée (champ `dissuasion` de l'état) et envoie `{"type": "action", "zone": "Z2", "actions": ["stop"]}` :
- quand l'opérateur clique sur « Arrêter la sirène et le projecteur » dans le twin (message `arreter`, section 10) ;
- automatiquement à la clôture de l'incident, **sauf** si une autre zone du même nœud a encore sa dissuasion active.
La zone reste dans `dissuasion` jusqu'à l'accusé du `stop` : si l'arrêt échoue, le bouton reste pour réessayer.

## 7. Le cycle de vie d'un incident

```mermaid
stateDiagram-v2
  [*] --> OUVERT: zone passe en ORANGE ou ROUGE
  OUVERT --> RECOMMANDE: recommandation affichée
  RECOMMANDE --> ENVOYE: clic Exécuter (ou mode automatique)
  ENVOYE --> EXECUTE: ack ok
  ENVOYE --> ECHEC: ack false ou délai > 3 s
  ECHEC --> ENVOYE: nouvel essai
  EXECUTE --> CLOS: zone revient en VERT ou BLEU
  RECOMMANDE --> CLOS: zone revient en VERT ou BLEU
  CLOS --> [*]
```

Identifiants : incidents `I1, I2…`, recommandations `R1, R2…`, commandes `C1, C2…` (attribués par le moteur). Une commande d'arrêt n'a pas de recommandation (`recommandation: null`).

**v0.3 · Délai de grâce du mode automatique** (constat n° 1) : la télémétrie peut arriver avant le Remote ID d'un drone ami. Quand une recommandation en mode `automatique` est créée et qu'**aucun** Remote ID n'est associé à la zone, le moteur attend `delai_grace_auto_s` (3 s dans `port_config.json`, la période de republication du Remote ID) avant d'envoyer la commande. Si un Remote ID de la flotte arrive pendant ce délai, la situation devient « ami » ou « violation » et rien ne part. Si un Remote ID `UNKNOWN` est déjà là, l'intrus est confirmé et la réponse part tout de suite. L'opérateur peut aussi cliquer « Exécuter » pendant le délai (une seule commande part). Au retour d'un nœud hors ligne, le délai repart à zéro.

## 8. Validation des données et des commandes

**Données rejetées par le moteur** (événement `DONNEE_REJETEE`) :
- `son`, `rf` ou `score` hors de [0, 1] ;
- `score` différent de `0,5 × son + 0,5 × rf` de plus de 0,05 ;
- zone inconnue, ou zone qui n'appartient pas au nœud émetteur (`source` dans `port_config.json`) ;
- `rid` qui n'est ni un drone de la flotte, ni `UNKNOWN` ;
- capteur figé : mêmes valeurs `son` et `rf` exactes pendant plus de 60 s alors que le score dépasse le seuil.

**Commandes rejetées par l'ESP32** (`ack` avec `ok: false`) :
- JSON invalide, `type` différent de `action` ou `config` ;
- zone différente de Z1, Z2, Z4 ;
- action hors de `servo`, `sirene`, `projecteur`, `led`, `stop` ;
- seuils hors de [0, 1], ou `seuil_orange` ≥ `seuil_rouge`.

## 9. Le catalogue des événements du journal

| Événement | Quand |
|---|---|
| `DRONE_AMI` | Une zone passe en BLEU |
| `VIOLATION` | Statut `violation` |
| `SUSPECT` | Statut `suspect` |
| `INTRUS` | Statut `intrus` |
| `RECOMMANDATION` | Une recommandation est créée |
| `COMMANDE_ENVOYEE` | Une commande part vers l'ESP32 |
| `ACK_OK`, `ACK_ECHEC` | Réponse de l'ESP32, ou délai dépassé |
| `NOEUD_EN_LIGNE`, `NOEUD_HORS_LIGNE` | Changement du statut d'un nœud |
| `DONNEE_REJETEE` | Section 8 |
| `INCIDENT_CLOS` | Fin d'un incident |

Chaque événement : `{"ts", "type", "zone", "texte"}`. Le moteur l'enregistre en SQLite et l'envoie au twin.

## 10. Le message d'état envoyé au twin

Le moteur envoie l'**état complet** à chaque changement, sur `ws://localhost:8000/ws`. Exemple complet : `twin/etat_exemple.json`.

| Champ | Contenu |
|---|---|
| `type` | `"etat"` |
| `ts` | Horodatage du message |
| `zones` | Les 5 zones : `{couleur, statut, risque}` |
| `drones` | Drones présents : `{id, zone, statut}` (`id` vaut `null` pour un drone sans Remote ID) |
| `flotte` | Dernière position connue de chaque drone de la flotte : `{zone, vu_a}` |
| `noeuds` | `{esp01: "online" ou "offline", virt01: ...}` |
| `recommandations` | Recommandations en attente : `{id, incident, zone, statut, risque, actions, mode, justification}` |
| `commandes` | Dernières commandes : `{id, recommandation, statut, delai_ms}` avec statut `envoyee`, `executee` ou `echec` |
| `journal` | Les 20 derniers événements |
| `mesures` (v0.3) | Valeurs des capteurs des zones qui ont une mesure valide : `{"Z2": {"son": 0.8, "rf": 0.64, "score": 0.72}}`, arrondies à 2 décimales (constat n° 8) |
| `dissuasion` (v0.3) | Zones où sirène ou projecteur ont été déclenchés et pas encore arrêtés : `["Z2"]` (constat n° 5) |

Le twin envoie deux types de message :
- `{"type": "executer", "reco_id": "R1"}` : clic sur « Exécuter » ;
- `{"type": "arreter", "zone": "Z2"}` (v0.3) : clic sur « Arrêter la sirène et le projecteur ». Refusé si la zone n'a pas de dissuasion physique (Z3, Z5) ou si son nœud est hors ligne.

## 11. Conventions

- Identifiants : zones `Z1`–`Z5`, drones `D1`–`D7`, nœuds `esp01` et `virt01`.
- Couleurs : `VERT`, `BLEU`, `ORANGE`, `ROUGE`. Statuts : `calme`, `ami`, `violation`, `suspect`, `intrus`.
- Clés JSON en français, en minuscules avec des `_`. Heures au format `HH:MM`. Horodatages `ts` en secondes Unix.
- Aucune valeur métier (seuil, criticité, droit d'accès) n'est écrite en dur dans le code : tout vient de `port_config.json`.

## 12. Qui utilise quoi

| Membre | Utilise | Doit garantir |
|---|---|---|
| Omar (ESP32) | Sections 4, 6, 8 et le contrat MQTT | Score, confirmation, publication, validation et exécution des commandes |
| Ziyad (moteur) | Tout le document | Les 15 cas de référence passent, sections 7 à 10 respectées |
| Mohamed (twin, simulateur) | Sections 2, 3, 4, 9, 10 | Affichage fidèle de l'état, aucune règle recodée côté twin |
| Salma (rapport) | Tout le document | Le chapitre conception reprend exactement ces règles |
