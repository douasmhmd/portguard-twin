// Copier ce fichier en secrets.h et remplir les valeurs.
// secrets.h est exclu par le .gitignore : ne jamais le commiter.
#pragma once

#define WIFI_SSID      "Wokwi-GUEST"
#define WIFI_PASS      ""

// Broker de l'équipe : EMQX Cloud, en TLS (port 8883). Adresse sur la page Overview du
// déploiement (« Connection Information »), de la forme xxxxxxxx.ala.eu-central-1.emqxsl.com.
// Adresse, identifiant et mot de passe sont partagés en privé par Omar (P2).
#define MQTT_HOST      "xxxxxxxx.ala.eu-central-1.emqxsl.com"
#define MQTT_PORT      8883
#define MQTT_CLIENT_ID "esp01"
// Identifiant EMQX de l'ESP32 (Access Control > Authentication).
#define MQTT_USER      "identifiant-esp32"
#define MQTT_PASS      "a-remplir"

// Préfixe des topics : "portguard", comme le contrat et TOPIC_PREFIX dans le .env du moteur.
// L'identifiant doit avoir une règle portguard/# dans EMQX (Access Control > Authorization),
// sinon EMQX ignore les messages sans erreur visible.
#define TOPIC_PREFIX   "portguard"

// 1 : l'ESP32 vérifie le certificat du broker avec ca_cert.h (à garder).
// 0 : dépannage seulement, si la connexion TLS échoue (aucune vérification du broker).
#define TLS_VERIFIER   1
