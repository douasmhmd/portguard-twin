# Firmware ESP32 (P2)

Lien du projet Wokwi : **à compléter** (une fois le projet créé, voir « Mise en route »)

## Fichiers

| Fichier | Rôle |
|---|---|
| `sketch.ino` | Firmware : WiFi, MQTT TLS, capteurs, boutons, commandes, actionneurs, NVS, OLED |
| `logique.h` | Règles pures, sans Arduino : score, niveau local, confirmation sur 3 lectures, zone du Remote ID, validation des commandes, format des messages. Testé sur PC |
| `ca_cert.h` | Certificats racines publics : DigiCert Global Root G2 et Global Root CA (EMQX Cloud, broker de l'équipe), ISRG Root X1 (Let's Encrypt, en secours). Ce ne sont pas des secrets |
| `diagram.json` | Câblage Wokwi (tableau ci-dessous) |
| `libraries.txt` | Bibliothèques à déclarer dans Wokwi |
| `secrets.example.h` | Modèle d'identifiants. Le copier en `secrets.h`, qui n'est jamais commité. Facultatif : sans lui, mode démo |
| `tests/` | Tests sur PC de `logique.h`, et vérification des messages par le validateur du moteur |
| `outils/commandes_test.py` | Test T6 : envoie des commandes invalides à l'ESP32 et affiche ses `ack` |
| `outils/generer_diagramme.py` | Régénère `diagram.json` (positions, étiquettes, fils) |

## Mise en route dans Wokwi

1. Sur <https://wokwi.com>, créer un projet **ESP32** (Arduino).
2. Remplacer le contenu de `sketch.ino` et `diagram.json` par ceux de ce dossier.
3. Ajouter `logique.h` et `ca_cert.h` (petite flèche à droite des onglets → *New file...*, puis coller le contenu).
4. Bibliothèques : dans l'onglet *Library Manager*, ajouter celles de `libraries.txt` avec le bouton **+** (Wokwi crée alors un onglet `libraries.txt` où l'on peut aussi coller la liste).
5. Lancer la simulation (bouton vert). La première compilation prend environ une minute (file d'attente du compte gratuit).

**Deux modes, choisis automatiquement :**

| Mode | Quand | Ce qui se passe |
|---|---|---|
| **Démo** | pas de fichier `secrets.h` | Aucun réseau. Tout réagit en local : potentiomètres → score, LED, OLED ; zone `ROUGE` → alarme locale tout de suite ; B1 à B3 → Remote ID ; commandes tapées dans le moniteur série → servo, sirène, projecteur, LED. Les messages qui seraient publiés s'affichent avec le préfixe `[demo]`. |
| **Connecté** | `secrets.h` présent (copie de `secrets.example.h` avec l'adresse du broker, l'identifiant, son mot de passe et le préfixe des topics, partagés **en privé**) | WiFi `Wokwi-GUEST`, MQTT TLS (port 8883) vers EMQX Cloud, le broker de l'équipe. Le moniteur série affiche les messages publiés (`->`) et reçus (`<-`). |

**WiFi en mode connecté.** Au démarrage, le moniteur série affiche dans l'ordre :

```
WiFi Wokwi-GUEST...
WiFi connecté : IP 10.10.0.2, signal -74 dBm
Connexion MQTT à <cluster>:8883...
Heure NTP reçue (1797178478) : âge des commandes vérifié
```

Si le WiFi tombe, `WiFi perdu : reconnexion...` s'affiche. S'il reste absent 15 s (ou si la première connexion échoue), le firmware relance `WiFi.begin` et affiche `WiFi Wokwi-GUEST toujours absent : nouvelle tentative`. La reconnexion automatique de l'ESP32 ne couvre pas ce cas. L'heure NTP est demandée dès la connexion WiFi : sans elle, le `ts` des messages vaut 0 et l'âge des commandes n'est pas vérifié.

Si l'icône WiFi de Wokwi (en haut du simulateur) indique `WiFi Error: Connection to IoT Gateway wss://netwi.wokwi.com/ failed`, le problème vient de Wokwi et non du firmware : sa passerelle n'a pas répondu à temps. Redémarrer la simulation suffit en général. Garder l'onglet Wokwi visible : en arrière-plan, la simulation ralentit (jusqu'à 3 % de la vitesse réelle) et la connexion peut échouer.

Dans les deux modes, la simulation reste réactive : le réseau tourne dans sa propre tâche FreeRTOS (cœur 0). Une connexion TLS lente ou un broker injoignable ne bloque donc jamais les mesures, les LED, l'écran ni les boutons. Vérifié dans Wokwi avec un broker qui ne répond pas.

**Pour essayer (mode démo) :**
- Tourner `Z1 son` et `Z1 RF` (cliquer-glisser sur le bouton du potentiomètre) : la LED Z1 passe vert → orange → rouge en moins d'une seconde, l'OLED suit, puis la sirène d'alarme locale sonne et la LED clignote. **B4** l'arrête.
- Appuyer sur **B2** (ou touche **2** quand le schéma a le focus) : le Remote ID `D6` part toutes les 3 s avec la zone la plus haute ; l'OLED affiche `RID D6 > Z1`. Nouvel appui : arrêt.
- Dans le moniteur série : `action Z4 servo projecteur` (caméra à 180°, LED jaune allumée), `action Z4 sirene` (refusé : `sirene interdite en Z4`), `action Z1 stop`.

Les boutons répondent aussi au clavier quand le schéma a le focus : touches **1** à **4** pour B1 à B4.

## Câblage

| Élément | GPIO | Pièce dans `diagram.json` |
|---|---|---|
| Son / RF zone Z1 (terminal énergie) | 34 / 35 | `son_z1` / `rf_z1` |
| Son / RF zone Z2 (silos céréaliers) | 32 / 33 | `son_z2` / `rf_z2` |
| Son / RF zone Z4 (gare passagers) | 36 (VP) / 39 (VN) | `son_z4` / `rf_z4` |
| B1 Remote ID `D1` (drone des réservoirs) | 25 | `b1` |
| B2 Remote ID `D6` (patrouille de sûreté) | 26 | `b2` |
| B3 Remote ID `UNKNOWN` (drone non enregistré) | 27 | `b3` |
| B4 acquittement de l'alarme locale | 14 | `b4` |
| NeoPixel (1 LED par zone : Z1, Z2, Z4) | 16 (RX2) | `led_z1`, `led_z2`, `led_z4` |
| Buzzer (sirène) | 17 (TX2) | `sirene` |
| Servo caméra (Z1 0°, Z2 90°, Z4 180°) | 18 | `camera` |
| Relais projecteur (LED jaune derrière le relais) | 19 | `relais`, `projecteur` |
| OLED SSD1306 (SDA / SCL) | 21 / 22 | `oled` |

Avec le WiFi actif, seules les broches ADC1 (32 à 39) lisent l'analogique. Les potentiomètres sont donc tous sur ces broches. Les boutons sont câblés entre la broche et GND (`INPUT_PULLUP`). Dans le schéma, chaque pièce porte une étiquette (zone et rôle), et les alimentations des potentiomètres et la masse des boutons sont reliées en chaîne pour limiter les fils.

### Se connecter à EMQX Cloud

Le broker de l'équipe est un déploiement EMQX Cloud Serverless (géré par Omar, P2). Adresse, identifiants et mots de passe sont partagés **en privé**.

1. Console EMQX Cloud, page **Overview** du déploiement : l'adresse (*Connection Information*) et le port **8883** (MQTT over TLS). Serverless n'accepte ni le port 1883 ni les connexions anonymes.
2. **Access Control > Authentication** : un identifiant et un mot de passe par client (ESP32, moteur, nœuds virtuels, faux ESP32).
3. **Access Control > Authorization** : chaque identifiant a une règle **`portguard/#`**, publication et abonnement autorisés. Les topics restent ceux du contrat (`portguard/esp01/telemetry`, `portguard/esp01/cmd`…) : sans cette règle, EMQX ignore les messages sans erreur visible.
4. Dans Wokwi, `secrets.h` (copie de `secrets.example.h`) avec l'adresse, l'identifiant de l'ESP32, son mot de passe et `TOPIC_PREFIX "portguard"`. Le moniteur série doit afficher `MQTT connecté en tant que <identifiant>, topics portguard/esp01/...`.
5. Côté PC, le `.env` du moteur et du twin a le même `MQTT_HOST`, `MQTT_PORT=8883` et `TOPIC_PREFIX=portguard` (voir `.env.example`). Chaque programme se connecte avec un identifiant client (*client id*) différent : `esp01` pour l'ESP32.

En cas de refus, le moniteur série affiche le code et sa cause : `-2` (adresse, port ou certificat), `4` (mot de passe), `5` (identifiant non autorisé).

## Comportement

**Mesure.** Toutes les 200 ms : son et RF de chaque zone (moyenne de 4 lectures ADC, ramenée entre 0 et 1, 2 décimales, plus un **bruit de mesure de ±0,01**), `score = 0,5 × son + 0,5 × rf`, niveau local `VERT` / `ORANGE` / `ROUGE` avec les seuils locaux (0,4 et 0,7 par défaut). Un changement de niveau est **confirmé après 3 lectures identiques** (0,6 s), puis publié sur `telemetry`. Signal de vie : les 3 zones toutes les 10 s, et dès la (re)connexion.

**Remote ID en bascule** (constat d'intégration n° 2). Un appui sur B1, B2 ou B3 lance la diffusion du Remote ID, un second appui l'arrête, un appui sur un autre bouton change de drone. Tant qu'il est actif, le Remote ID est republié **toutes les 3 s** (il expire après 5 s côté moteur), et affiché sur l'OLED.
- Zone envoyée : celle au **score le plus élevé**, recalculée à chaque publication, pour que le drone « suive » le potentiomètre qu'on monte. Si aucune zone n'atteint le seuil de détection (0,4), le drone garde sa dernière zone (drone posé). S'il n'en a pas encore, rien n'est publié tant qu'aucune zone ne détecte. Pour éviter le va-et-vient, il ne change de zone que si la nouvelle dépasse l'ancienne d'au moins 0,1.
- Le Remote ID part **avant** la télémétrie confirmée : il est publié dès la première lecture au-dessus du seuil, la télémétrie seulement 0,6 s plus tard. Le moteur connaît donc le drone avant de voir la zone monter (atténue le constat n° 1 côté source).

**Commandes** (`cmd`). Vérification selon la section 8 du backbone, puis exécution et `ack` :

| Refus (`ok: false`) | `detail` |
|---|---|
| JSON illisible ou qui n'est pas un objet | `json invalide` (`id` vaut `null`) |
| `id` absent, ou autre chose que 1 à 15 caractères `[A-Za-z0-9_-]` | `id invalide` (`id` vaut `null`) |
| `type` autre que `action` ou `config` | `type inconnu` |
| `zone` autre que Z1, Z2, Z4 | `zone inconnue` |
| `actions` absent ou vide, plus de 8 actions | `actions manquantes`, `trop d'actions` |
| action hors de `servo`, `sirene`, `projecteur`, `led`, `stop` | `action non autorisee` |
| `sirene` avec la zone Z4 (défense en profondeur, `actions_interdites` de Z4) | `sirene interdite en Z4` |
| seuils absents, hors de [0, 1], ou `seuil_orange` ≥ `seuil_rouge` | `seuils manquants`, `seuil hors de [0, 1]`, `seuil_orange >= seuil_rouge` |
| `ts` de plus de 10 s (heure NTP connue) | `commande perimee` |

Une commande valide répond `{"ok": true, "detail": "execute"}` (`"seuils enregistres"` pour une commande `config`). Effets : `servo` oriente la caméra vers la zone ; `sirene` fait sonner le buzzer (deux tons) ; `projecteur` ferme le relais ; `led` fait clignoter en blanc la LED de la zone ; `stop` arrête sirène, projecteur et clignotement, quelle que soit la zone indiquée (il n'y a qu'une sirène et qu'un projecteur).

- **JSON illisible** : si l'identifiant se lit quand même dans le texte (`"id": "C123"`, format des commandes du moteur), l'`ack` `json invalide` le reprend. Le moteur peut ainsi rattacher le refus à sa commande au lieu de rejeter un `ack` sans identifiant. Sinon `id` vaut `null`.
- **Commande en retard** (demande de P3) : refusée avec `detail` `commande perimee` si son `ts` a plus de **10 s** selon l'heure NTP de l'ESP32. Une sirène ne doit pas se déclencher à retardement. Les 3 s du délai d'`ack` et un petit décalage d'horloge entre le PC et l'ESP32 restent couverts. Sans heure NTP (juste après le démarrage) ou sans `ts`, l'âge n'est pas vérifié ; un `ts` dans le futur est accepté.
- **Session propre** : l'ESP32 se connecte en *clean session*. Le broker ne garde donc aucune commande QoS 1 pendant une coupure, et rien n'arrive en retard à la reconnexion. Le contrôle du `ts` couvre le reste (message retenu publié par erreur sur `cmd`, retard réseau).
- **Doublon** (QoS 1) : même `id` **et** même contenu, reçu dans les 30 s. Il reçoit le même `ack` sans être réexécuté. Le moteur renumérote ses commandes à partir de `C1` à chaque démarrage : un nouveau `C1` (autre contenu, autre `ts`) est bien exécuté.

**Alarme locale.** Si le broker est injoignable depuis plus de 5 s (ou jamais joint 15 s après le démarrage ; tout de suite en mode démo) **et** qu'une zone est `ROUGE`, le buzzer sonne (tonalité rapide et aiguë) et la LED de la zone clignote. **B4** l'acquitte et arrête aussi une sirène commandée. L'alarme se réarme dès que la situation redevient normale.

**NVS** (`Preferences`, espace `portguard`). Sauvegardés à chaque changement et restaurés au démarrage : seuils locaux, Remote ID actif et sa zone, angle du servo, sirène, projecteur, LED de signal, nombre de démarrages. Dans Wokwi, la NVS survit au bouton *reset* de l'ESP32 et à la commande série `redemarrer`, **pas** à l'arrêt complet de la simulation.

## Console série (pour les tests)

| Commande | Effet | Test |
|---|---|---|
| `etat` | Affiche mesures, seuils, Remote ID, actionneurs | — |
| `action <zone> <actions...>` | Fabrique une commande (`id` S1, S2…) : même validation et même exécution qu'une commande `cmd`. Ex. : `action Z2 servo sirene` | T6 en local |
| `{...}` | Une ligne JSON complète est traitée comme une commande. Ex. : `{"id":"C2","type":"config","seuil_orange":0.3,"seuil_rouge":0.6}` | T6, T9 |

L'`ack` d'une commande tapée dans la console reste dans la console (`[console] ack ...`) : il n'est **pas** publié sur le broker, car le moteur ne connaît pas cette commande et rejetterait l'`ack` (`DONNEE_REJETEE` dans le journal du twin).
| `panne` | Coupe la connexion TLS sans `DISCONNECT` (le broker publie donc le LWT `offline`) et bloque la reconnexion | T8 |
| `reprise` | Autorise de nouveau la reconnexion | T8 |
| `redemarrer` | `ESP.restart()` : vérifier que seuils et état reviennent de la NVS | T9 |
| `test hors_plage` | Publie une télémétrie Z2 avec `score` 1,2 : le moteur doit la rejeter | T7 |
| `test incoherent` | Publie `son` 0,1, `rf` 0,1, `score` 0,9 : le moteur doit la rejeter | T7 |
| `bruit off` / `bruit on` | Coupe ou rétablit le bruit de mesure de ±0,01 (actif au démarrage) | T7 |

## Tests

Sur PC, sans ESP32 (depuis la racine du dépôt) :

```bash
g++ -std=c++11 -Wall -Wextra -o test_logique firmware/tests/test_logique.cpp
./test_logique                                              # règles de logique.h
./test_logique --messages | python firmware/tests/verifier_contrat.py   # messages vs validateur du moteur
```

La deuxième commande génère des messages avec le vrai code du firmware et les passe à `engine/app/validation.py` avec `config/port_config.json` : télémétrie, Remote ID, statut et `ack` doivent être acceptés, les deux messages de test T7 rejetés.

Test T6 avec l'ESP32 en marche (identifiant du moteur dans le `.env`) : `python firmware/outils/commandes_test.py`.

| Test de la matrice | Comment le faire avec ce firmware |
|---|---|
| T1 nominal | B3 ou aucun bouton, monter `son_z2` et `rf_z2` à fond, Exécuter dans le twin : servo à 90°, sirène, projecteur, `ack` |
| T2 / T3 | B2 (D6) puis monter Z2 → ami ; monter Z1 à la place → violation |
| T6 | `python firmware/outils/commandes_test.py` |
| T7 | Commandes série `test hors_plage` et `test incoherent`. Capteur figé : `bruit off`, monter Z2 au-dessus de 0,4 et ne plus toucher les potentiomètres pendant environ 70 s (le moteur rejette des valeurs identiques depuis plus de 60 s, reçues avec le signal de vie toutes les 10 s), puis `bruit on` |
| T8 | Zone rouge, puis commande série `panne` : alarme locale après 5 s, nœud hors ligne dans le twin, puis `reprise` |
| T9 | Changer les seuils (commande `config`) et activer B2, puis bouton *reset* de l'ESP32 ou commande série `redemarrer` : tout revient. Pas le bouton d'arrêt de la simulation, qui efface la NVS |

**Bruit de mesure.** Un potentiomètre de Wokwi immobile donne exactement la même valeur ; sans bruit, une zone laissée au-dessus de 0,4 plus de 60 s serait rejetée par le moteur comme « capteur figé ». Le firmware ajoute donc -0,01, 0 ou +0,01 au son et à la RF à chaque lecture (comme un vrai capteur), et le score est calculé sur ces valeurs. Près des bornes, le bruit est centré sur 0,99 ou 0,01 : un potentiomètre à fond donne 0,98, 0,99 ou 1,00. Pendant la démo, il n'y a rien à faire ; `bruit off` sert seulement au test T7.

## Réponses de P2 aux constats d'intégration

Constats de `tests/constats_integration.md` (tests du 12/12 avec le faux ESP32) qui concernent le firmware :

| # | Constat | Côté firmware |
|---|---|---|
| 1 | Réponse automatique de Z1 avant le Remote ID | Atténué à la source : le Remote ID part dès la première lecture au-dessus du seuil, la télémétrie confirmée 0,6 s plus tard. Le délai de grâce reste à faire dans le moteur (Ziyad). |
| 2 | Remote ID envoyé une seule fois | **Fait** : boutons en bascule, republication toutes les 3 s, OLED. Contrat mis à jour (v0.4, à valider par P3 et P4). |
| — | Commande QoS 1 livrée en retard (demande de P3) | **Fait** : session propre explicite à la connexion, et commandes dont le `ts` a plus de 10 s refusées (`commande perimee`). |
| — | `zone` de `cmd` = zone visée par le servo (contrat v0.3) | **Validé** : le firmware oriente le servo vers `zone`, la sirène et le projecteur n'en dépendent pas ; `sirene` reste refusée si `zone` vaut Z4, ce que le moteur n'envoie jamais. |
| 4 | Le servo change la zone de toute la commande | **Validé** côté firmware : chaque commande est traitée seule, avec son propre `ack`. Deux commandes à la suite (`servo` vers Z1, puis `led` vers Z4) fonctionnent ; les commandes reçues pendant un traitement attendent dans une file de 4. |
| 5 | Aucun `stop` envoyé | **Validé** : `stop` est déjà accepté dans toutes les zones et arrête sirène, projecteur et clignotement de LED. Le moteur peut l'envoyer dès que le message `arreter` existe. |
| 7 | Zones d'un capteur hors ligne | Rien à changer : LWT `offline` retenu en QoS 1 (vérifié avec le faux ESP32, preuve T8). À la reconnexion, le firmware republie `online`, les 3 zones et le Remote ID actif. |
| 8 | Valeurs des capteurs dans l'état | Le firmware envoie déjà `son`, `rf` et `score`. Elles se mettent à jour au changement de niveau et toutes les 10 s (signal de vie), comme le prévoit le contrat. Si le twin doit suivre le potentiomètre plus finement, il faudra une évolution du contrat (par exemple publier aussi quand le score bouge de plus de 0,1). |

## Limites connues

- **QoS de publication.** PubSubClient ne publie qu'en QoS 0. Le contrat demande QoS 1 pour `rid`, `ack` et `status`. Le LWT est bien en QoS 1 retenu et l'abonnement à `cmd` en QoS 1. En pratique : le Remote ID est republié toutes les 3 s, et un `ack` perdu se voit comme un échec après 3 s, que l'opérateur peut réessayer.
- **Capteur figé.** Les potentiomètres de Wokwi n'ont aucun bruit. Une zone laissée au-dessus du seuil **plus de 60 s** sans toucher au potentiomètre est rejetée par le moteur (`DONNEE_REJETEE`, capteur figé), comme le veut la section 8. En démo, bouger légèrement le potentiomètre. Le firmware n'ajoute pas de bruit artificiel pour contourner ce contrôle.
- **Horodatage.** `ts` vient de l'heure NTP. Tant qu'elle n'est pas reçue, `ts` vaut 0. Le champ est informatif : le moteur date les messages à leur réception.

## Sécurité

- Un projet Wokwi partagé est visible par toute personne qui a le lien. L'ESP32 utilise donc un identifiant dédié, **limité à ses topics** (`<préfixe>/esp01/...`, ou au moins `<préfixe>/#`), dont le mot de passe est à changer à la fin du projet.
- Le TLS vérifie le certificat du broker (`ca_cert.h`). `TLS_VERIFIER 0` dans `secrets.h` ne sert qu'au dépannage.
- Tout ce qui arrive sur `cmd` est traité comme non fiable : taille bornée, types vérifiés, `id` filtré avant d'être renvoyé dans l'`ack` (pas d'injection JSON), aucune donnée reçue recopiée dans `detail`.
