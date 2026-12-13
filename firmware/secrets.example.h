// Copier ce fichier en secrets.h et remplir les valeurs.
// secrets.h est exclu par le .gitignore : ne jamais le commiter.
#pragma once

#define WIFI_SSID      "Wokwi-GUEST"
#define WIFI_PASS      ""

#define MQTT_HOST      "xxxxxxxxxxxx.s1.eu.hivemq.cloud"
#define MQTT_PORT      8883
#define MQTT_CLIENT_ID "esp01"
#define MQTT_USER      "esp01"       // identifiant limité aux topics portguard/esp01/...
#define MQTT_PASS      "a-remplir"

// 1 : l'ESP32 vérifie le certificat du broker avec ca_cert.h (à garder).
// 0 : dépannage seulement, si la connexion TLS échoue (aucune vérification du broker).
#define TLS_VERIFIER   1
