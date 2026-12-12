# Mise en place du broker HiveMQ Cloud (P3)

> Tâche de Ziyad (P3). Le broker est la seule brique hors site de PortGuard Twin : Wokwi tourne en ligne et doit joindre un broker accessible sur internet. Tout le reste tourne sur le PC de démo.
> Les identifiants se créent dans la console HiveMQ, se transmettent **en privé** (jamais dans une issue, un commit ou le groupe de classe) et vivent dans le `.env` (Python) ou `firmware/secrets.h` (ESP32), tous deux exclus par le `.gitignore`.

## 1. Créer le cluster

1. Créer un compte sur <https://console.hivemq.cloud> et créer un cluster.
2. **Vérifier le plan avant de valider.** À la date de rédaction, la page de démarrage de la documentation HiveMQ décrit un essai *Starter* de 15 jours qui demande un moyen de paiement, et la documentation des options d'accès cite aussi une offre *Serverless*. Choisir l'offre qui ne demande pas de paiement, et noter la date de fin d'essai si elle existe : un cluster qui expire la veille de la présentation casse la démo.
3. Noter l'adresse du cluster (onglet *Overview*), de la forme `xxxxxxxx.s1.eu.hivemq.cloud`. HiveMQ Cloud n'accepte que le TLS : MQTT sur le port **8883**.
4. Noter **la région** du cluster : le rapport doit documenter où transitent les données (loi 09-08), sans affirmer de conformité.

## 2. Créer un identifiant par client

Onglet *Access Management*, section *Credentials*. Un identifiant par client, jamais partagé :

| Identifiant | Utilisé par | Variable (.env) | Droits minimaux voulus |
|---|---|---|---|
| `moteur` | `engine/` | `MQTT_USER_ENGINE` / `MQTT_PASS_ENGINE` | S'abonner à `portguard/esp01/{telemetry,rid,status,ack}` et `portguard/virt/{telemetry,rid,status}` ; publier sur `portguard/esp01/cmd` |
| `esp01` | firmware Wokwi (P2) | `firmware/secrets.h` | Publier sur `portguard/esp01/{telemetry,rid,status,ack}` ; s'abonner à `portguard/esp01/cmd` |
| `virt` | `simulator/` (P4) | `MQTT_USER_VIRT` / `MQTT_PASS_VIRT` | Publier sur `portguard/virt/{telemetry,rid,status}` |
| `esp01` (copie locale) | `engine/outils/faux_esp32.py` | `MQTT_USER_ESP01` / `MQTT_PASS_ESP01` | Les mêmes que `esp01` (outil de test, à utiliser quand le vrai ESP32 est éteint) |

Mots de passe : longs, générés (le bouton de génération de la console convient), différents pour chaque identifiant.

## 3. Restreindre les droits (moindre privilège)

Pourquoi : le projet Wokwi d'Omar est en ligne, donc le mot de passe `esp01` qu'il contient peut fuiter. Avec des droits limités, un `esp01` volé ne peut pas lire la télémétrie des autres ni publier de fausses commandes `cmd`.

La console permet des permissions avec filtre de topic, selon le plan (la documentation indique des différences entre plans, par exemple une seule permission par identifiant sur Serverless, et les rôles sur Starter). **À faire :** créer les permissions du tableau ci-dessus si le plan le permet, puis tester (section 4). **Si le plan ne permet que « Publier et s'abonner » sur tous les topics**, c'est une limite à écrire dans le rapport (chapitre sécurité) : la défense repose alors sur la validation côté moteur (zone appartenant au nœud, `node` égal au topic), qui est déjà codée. Les changements d'identifiants et de permissions peuvent mettre jusqu'à quelques minutes à s'appliquer.

## 4. Vérifier

Dans le `.env` (copie de `.env.example`) : `MQTT_HOST`, `MQTT_USER_ENGINE`, `MQTT_PASS_ENGINE`, puis :

```bash
cd engine && uvicorn app.main:app --reload
curl http://localhost:8000/api/sante        # "mqtt_connecte": true
```

Test sans Wokwi, dans un second terminal (depuis la racine du dépôt) :

```bash
python engine/outils/faux_esp32.py --scenario intrus_z2
```

Ouvrir http://localhost:8000 : Z2 passe au rouge, la recommandation apparaît, « Exécuter » envoie `portguard/esp01/cmd`, le faux ESP32 répond par un `ack`.
Les autres scénarios : `intrus_z1` (mode automatique), `intrus_z4` (sans sirène), `suspect_z2`, `ami_z2`, `violation_z1`. Options : `--sans-ack` (l'échec doit s'afficher après 3 s) et `--refuser` (`ack` à `false`).

**Test des droits** : avec un client MQTT quelconque connecté en `virt`, essayer de publier sur `portguard/esp01/cmd` ; le broker doit refuser. Garder une capture pour `tests/preuves/`.

## 5. Dépannage

| Symptôme | Cause probable |
|---|---|
| Le log du moteur dit « Identifiants HiveMQ absents » | `.env` absent, ou valeurs `xxxx` / `a-remplir` laissées |
| « connexion MQTT refusée » | Mauvais identifiant ou mot de passe, ou droits trop restreints |
| Erreur de certificat TLS | Heure du PC fausse ; ou réseau qui intercepte le TLS (réseau d'école) |
| Le moteur est connecté mais rien n'arrive | Mauvais préfixe de topic (`TOPIC_PREFIX`) ou droits d'abonnement manquants |
| Commande « échec » après 3 s | L'ESP32 n'est pas abonné à `esp01/cmd`, ou hors ligne : voir le nœud dans le twin |

Sources : documentation HiveMQ Cloud (démarrage, options d'accès par plan), consultée le 11/12/2026. Elle évolue : relire la console avant de se fier aux détails des plans.
