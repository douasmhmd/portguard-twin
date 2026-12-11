// PortGuard Twin — firmware ESP32 (P2)
// Squelette : la structure est fixée, chaque TODO est une tâche de P2.
// Contrat des messages : docs/contrat_mqtt.md

#include <WiFi.h>
#include <WiFiClientSecure.h>
#include <PubSubClient.h>
#include <Preferences.h>
#include "secrets.h"   // copié depuis secrets.example.h, jamais commité

// ---- Broches (ADC1 uniquement, car le WiFi est actif) ----
const char* ZONES[3]   = {"Z1", "Z2", "Z4"};
const int   PIN_SON[3] = {34, 32, 36};        // Z1, Z2, Z4
const int   PIN_RF[3]  = {35, 33, 39};        // Z1, Z2, Z4
const int   PIN_RID[4] = {25, 26, 27, 14};    // D1, D2, D3, UNKNOWN
const int   PIN_NEOPIXEL = 16;
const int   PIN_BUZZER   = 17;
const int   PIN_SERVO    = 18;                // Z1 0°, Z2 90°, Z4 180°
const int   PIN_RELAIS   = 19;                // projecteur
// OLED SSD1306 : SDA 21, SCL 22

// ---- Topics (voir docs/contrat_mqtt.md) ----
const char* T_TELEMETRY = "portguard/esp01/telemetry";
const char* T_RID       = "portguard/esp01/rid";
const char* T_STATUS    = "portguard/esp01/status";
const char* T_CMD       = "portguard/esp01/cmd";
const char* T_ACK       = "portguard/esp01/ack";

void setup() {
  Serial.begin(115200);
  // TODO P2 : broches, NeoPixel, servo, OLED
  // TODO P2 : restaurer les seuils et l'état depuis la NVS (Preferences)
  // TODO P2 : WiFi "Wokwi-GUEST", puis MQTT TLS 8883 avec LWT "offline" sur T_STATUS
  // TODO P2 : publier "online" (retenu) et s'abonner à T_CMD
}

void loop() {
  // TODO P2 : maintenir la connexion MQTT (reconnexion si coupure)
  // TODO P2 : lire son + RF de chaque zone -> score -> hystérésis (3 lectures)
  // TODO P2 : publier sur T_TELEMETRY si le niveau change, sinon signal de vie toutes les 10 s
  // TODO P2 : bouton Remote ID appuyé -> publier sur T_RID avec la zone la plus active
  // TODO P2 : broker injoignable + niveau ROUGE -> alarme locale (buzzer + LED)
}

// TODO P2 : callback MQTT
//   - vérifier la commande (JSON valide, type, zone connue, actions autorisées, seuils entre 0 et 1)
//   - exécuter si valide, puis publier l'ack {"id", "ok", "detail"} sur T_ACK
