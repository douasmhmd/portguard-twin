// PortGuard Twin — firmware ESP32 (P2 · Omar)
// Squelette : la structure est fixée, chaque TODO est une tâche de P2.
// Règles : docs/backbone.md · Messages : docs/contrat_mqtt.md

#include <WiFi.h>
#include <WiFiClientSecure.h>
#include <PubSubClient.h>
#include <Preferences.h>
#include "secrets.h"   // copié depuis secrets.example.h, jamais commité

// ---- Zones couvertes par l'ESP32 (ADC1 uniquement, car le WiFi est actif) ----
const char* ZONES[3]     = {"Z1", "Z2", "Z4"};   // énergie, silos, passagers
const int   PIN_SON[3]   = {34, 32, 36};
const int   PIN_RF[3]    = {35, 33, 39};
const int   SERVO_ANGLE[3] = {0, 90, 180};

// ---- Boutons ----
const int   PIN_BTN_RID[3] = {25, 26, 27};
const char* RID_BTN[3]     = {"D1", "D6", "UNKNOWN"};  // B1 réservoirs, B2 patrouille, B3 inconnu
const int   PIN_BTN_ACQ    = 14;                       // B4 : acquitte l'alarme locale

// ---- Actionneurs ----
const int PIN_NEOPIXEL = 16;   // 1 LED par zone
const int PIN_BUZZER   = 17;   // sirène
const int PIN_SERVO    = 18;   // caméra
const int PIN_RELAIS   = 19;   // projecteur
// OLED SSD1306 : SDA 21, SCL 22

// ---- Règles (valeurs de config/port_config.json) ----
const float POIDS_SON = 0.5, POIDS_RF = 0.5;
const int   LECTURES_CONFIRMATION = 3;
const unsigned long HEARTBEAT_MS = 10000;

// ---- Topics (docs/contrat_mqtt.md) ----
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
  // TODO P2 : lire son + RF de chaque zone -> score = 0,5 son + 0,5 rf
  // TODO P2 : changement de niveau confirmé après 3 lectures -> publier sur T_TELEMETRY
  // TODO P2 : signal de vie toutes les 10 s
  // TODO P2 : B1, B2, B3 -> publier sur T_RID avec la zone au score le plus élevé
  // TODO P2 : B4 -> acquitter l'alarme locale
  // TODO P2 : broker injoignable + niveau ROUGE -> alarme locale (buzzer + LED)
}

// TODO P2 : callback MQTT
//   - vérifier la commande (backbone.md, section 8)
//   - exécuter si valide, puis publier l'ack {"id", "ok", "detail", "ts"} sur T_ACK
