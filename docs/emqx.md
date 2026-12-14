# Mise en place du broker EMQX Cloud

> Remplace `docs/hivemq.md` : le 14/12/2026, l'équipe est passée de HiveMQ Cloud à **EMQX Cloud** (déploiement Serverless, créé par Omar).
> Le broker est la seule brique hors site de PortGuard Twin : Wokwi tourne en ligne et doit joindre un broker accessible sur internet. Tout le reste tourne sur le PC de démo.
> Les identifiants se créent dans la console EMQX, se transmettent **en privé** (jamais dans une issue, un commit ou le groupe de classe) et vivent dans le `.env` (Python) ou `firmware/secrets.h` (ESP32), tous deux exclus par le `.gitignore`. Le dépôt est public : l'adresse exacte du déploiement n'y figure pas non plus.

## 1. Le déploiement

| Élément | Valeur |
|---|---|
| Offre | EMQX Cloud **Serverless** |
| Adresse | de la forme `xxxxxxxx.ala.<région>.emqxsl.com` (onglet *Overview* de la console), dans `MQTT_HOST` |
| Port | **8883**, MQTT sur TLS uniquement (`MQTT_PORT=8883`, `MQTT_TLS=1`) |
| Préfixe des topics | `TOPIC_PREFIX` du `.env`, **le même** pour le moteur, les nœuds virtuels et le firmware (`portguard` par défaut) |
| Région | Celle que donne l'adresse (`eu-central-1`, Francfort, au 14/12/2026). À confirmer dans la console et à reporter dans le rapport (loi 09-08), sans affirmer de conformité |

Certificat : le moteur et les scripts Python vérifient le certificat du broker et son nom d'hôte avec les autorités de certification du système (`tls_set()`). L'ESP32 utilise le certificat racine de `firmware/ca_cert.h`.

## 2. Un identifiant par client

Console : *Access Control* → *Authentication*. Un identifiant par client, jamais partagé :

| Identifiant | Utilisé par | Variables | Client ID |
|---|---|---|---|
| `moteur` | `engine/` (et `firmware/outils/commandes_test.py`) | `MQTT_USER_ENGINE` / `MQTT_PASS_ENGINE` | `portguard-moteur` |
| `esp01` | firmware Wokwi (Omar) | `firmware/secrets.h` | celui du firmware |
| `virt` | `simulator/virtual_nodes.py` | `MQTT_USER_VIRT` / `MQTT_PASS_VIRT` | `virt01` |
| `esp01` (copie) | `engine/outils/faux_esp32.py`, quand le vrai ESP32 est éteint | `MQTT_USER_ESP01` / `MQTT_PASS_ESP01` | `faux-esp32` |

Mots de passe longs, générés, différents pour chaque identifiant.

**Un seul moteur à la fois sur le broker** : deux moteurs avec le même client ID se déconnectent l'un l'autre. Pendant la séance de test, un seul PC lance le moteur ; les autres observent avec MQTTX (section 4).

## 3. Restreindre les droits (moindre privilège)

Pourquoi : le projet Wokwi d'Omar contient `secrets.h`, donc le mot de passe `esp01` peut fuiter. Sans restriction, un `esp01` volé pourrait publier sur `cmd` et faire sonner la sirène.

Console : *Access Control* → *Authorization*. Par défaut, EMQX est en **liste noire** (tout est permis sauf ce qui est interdit). Sur Serverless, on passe en **liste blanche** en ajoutant, dans l'onglet *All Users*, la règle : topic `#`, action *Publish & Subscribe*, permission *Deny*. Les règles par nom d'utilisateur sont vérifiées **avant** celles de *All Users*, et la première règle qui correspond l'emporte.

Règles à créer dans l'onglet *Username* (remplacer `portguard` par la valeur de `TOPIC_PREFIX`) :

| Username | Topic | Action | Permission |
|---|---|---|---|
| `esp01` | `portguard/esp01/telemetry` | Publish | Allow |
| `esp01` | `portguard/esp01/rid` | Publish | Allow |
| `esp01` | `portguard/esp01/status` | Publish | Allow |
| `esp01` | `portguard/esp01/ack` | Publish | Allow |
| `esp01` | `portguard/esp01/cmd` | Subscribe | Allow |
| `moteur` | `portguard/esp01/#` | Subscribe | Allow |
| `moteur` | `portguard/virt/#` | Subscribe | Allow |
| `moteur` | `portguard/esp01/cmd` | Publish | Allow |
| `virt` | `portguard/virt/#` | Publish | Allow |
| `observateur` (facultatif, MQTTX) | `portguard/#` | Subscribe | Allow |

`esp01` ne peut donc **pas** publier sur `cmd` : seul le moteur commande l'ESP32. Les changements peuvent mettre un peu de temps à s'appliquer ; refaire le test de la section 4 ensuite.

Si une règle manque, le client concerné est simplement refusé : le moteur ne reçoit plus rien, ou une commande part en échec. La validation côté moteur (zone appartenant au nœud, `node` égal au topic) reste une seconde barrière.

## 4. Vérifier

Dans le `.env` (copie de `.env.example`) : `MQTT_HOST`, `MQTT_PORT=8883`, `TOPIC_PREFIX`, `MQTT_USER_ENGINE`, `MQTT_PASS_ENGINE`, puis :

```bash
cd engine && uvicorn app.main:app --reload
curl http://localhost:8000/api/sante        # "mqtt_connecte": true
```

Test sans Wokwi, dans un second terminal (depuis la racine du dépôt) :

```bash
python engine/outils/faux_esp32.py --scenario intrus_z2
```

Ouvrir http://localhost:8000 : Z2 passe au rouge, la recommandation apparaît, « Exécuter » envoie `portguard/esp01/cmd`, le faux ESP32 répond par un `ack`, puis le bouton « Arrêter la sirène et le projecteur » apparaît.
Autres scénarios : `intrus_z1` (réponse automatique après le délai de grâce), `ami_z1 --retard-rid 1` (pas de sirène : constat n° 1), `intrus_z2 --puis calme --apres 20` (`stop` automatique à la clôture : constat n° 5), `intrus_z4` (sans sirène), `suspect_z2`, `ami_z2`, `violation_z1`. Options : `--sans-ack` (l'échec doit s'afficher après 3 s) et `--refuser` (`ack` à `false`).

**Observer** avec MQTTX : se connecter en TLS sur le port 8883 avec l'identifiant `observateur`, s'abonner à `portguard/#`.

**Test des droits** : avec MQTTX connecté en `esp01`, publier sur `portguard/esp01/cmd` : le broker doit refuser (rien n'arrive dans l'abonnement de l'observateur). Garder une capture pour `tests/preuves/`.

## 5. Dépannage

| Symptôme | Cause probable |
|---|---|
| Le log du moteur dit « Identifiants MQTT absents » | `.env` absent, ou valeurs `xxxx` / `a-remplir` laissées |
| « connexion MQTT refusée » | Mauvais identifiant ou mot de passe, ou identifiant absent de *Authentication* |
| Le moteur se connecte puis se déconnecte en boucle | Un autre moteur tourne avec le même client ID (section 2) |
| Erreur de certificat TLS | Heure du PC fausse ; ou réseau qui intercepte le TLS (réseau d'école) : essayer un partage de connexion |
| Le moteur est connecté mais rien n'arrive | `TOPIC_PREFIX` différent entre le firmware et le `.env`, ou règle d'abonnement manquante en liste blanche |
| Commande « échec » après 3 s | L'ESP32 n'est pas abonné à `esp01/cmd` (règle manquante), ou hors ligne : voir le nœud dans le twin |
| Données rejetées « capteur figé » | Mêmes valeurs exactes pendant plus de 60 s au-dessus du seuil : faire bouger un peu la mesure |

Sources : documentation EMQX Cloud (autorisation par défaut, liste blanche sur Serverless), consultée le 14/12/2026. La console évolue : relire les écrans avant de se fier aux noms de menus.
