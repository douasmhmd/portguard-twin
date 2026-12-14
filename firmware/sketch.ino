// PortGuard Twin — firmware ESP32 (P2 · Omar Boulahjour)
//
// Rôle : lire son + RF des zones Z1, Z2, Z4, publier télémétrie et Remote ID sur le broker MQTT,
// exécuter les commandes validées par l'opérateur (servo, sirène, projecteur, LED) et
// répondre par un accusé de réception. Alarme locale si le broker est injoignable.
//
// Règles : docs/backbone.md · Messages : docs/contrat_mqtt.md
// La logique (score, confirmation, validation, format JSON) est dans logique.h, testée sur PC.
//
// Fichiers du projet Wokwi : sketch.ino, logique.h, ca_cert.h, diagram.json, libraries.txt,
// et secrets.h (copie de secrets.example.h, jamais commitée) pour se connecter au broker
// (EMQX Cloud, broker de l'équipe, en TLS sur le port 8883).
// Sans secrets.h, le firmware démarre en MODE DÉMO : tout réagit en local (potentiomètres,
// LED, OLED, sirène, boutons, commandes tapées dans la console série), sans réseau.
//
// Le réseau (WiFi, TLS, MQTT) tourne dans sa propre tâche FreeRTOS : une connexion lente ou
// impossible ne bloque jamais les mesures, les LED ni les boutons.

#include <WiFi.h>
#include <WiFiClientSecure.h>
#include <PubSubClient.h>
#include <Preferences.h>
#include <ArduinoJson.h>
#include <Adafruit_NeoPixel.h>
#include <ESP32Servo.h>
#include <Wire.h>
#include <Adafruit_GFX.h>
#include <Adafruit_SSD1306.h>
#include <time.h>

#if defined(__has_include)
#if __has_include("secrets.h")
#include "secrets.h"   // copié depuis secrets.example.h, jamais commité
#define RESEAU_ACTIF 1
#endif
#endif
#ifndef RESEAU_ACTIF
#define RESEAU_ACTIF 0  // mode démo : pas de secrets.h, aucun broker
#define WIFI_SSID ""
#define WIFI_PASS ""
#define MQTT_HOST ""
#define MQTT_PORT 8883
#define MQTT_CLIENT_ID "esp01"
#define MQTT_USER ""
#define MQTT_PASS ""
#endif

#include "ca_cert.h"   // certificats racines publics du broker (pas des secrets)
#include "logique.h"

using namespace pg;

#ifndef TLS_VERIFIER
#define TLS_VERIFIER 1  // 1 : vérifie le certificat du broker (à garder pour la démo)
#endif

// Préfixe des topics, comme TOPIC_PREFIX dans le .env du moteur et du twin : les deux côtés
// doivent avoir le même, « portguard » d'après le contrat. L'identifiant MQTT doit avoir le
// droit de publier et de s'abonner sur <préfixe>/# (EMQX : Access Control > Authorization).
#ifndef TOPIC_PREFIX
#define TOPIC_PREFIX "portguard"
#endif

// ---- Câblage (firmware/README.md). ADC1 uniquement, car le WiFi est actif ----
const int PIN_SON[NB_ZONES] = {34, 32, 36};     // Z1, Z2, Z4
const int PIN_RF[NB_ZONES] = {35, 33, 39};
const int PIN_BTN_RID[NB_RID] = {25, 26, 27};   // B1 D1, B2 D6, B3 UNKNOWN
const int PIN_BTN_ACQ = 14;                     // B4 : acquitte l'alarme locale
const int PIN_NEOPIXEL = 16;                    // 1 LED par zone (Z1, Z2, Z4)
const int PIN_BUZZER = 17;                      // sirène
const int PIN_SERVO = 18;                       // caméra
const int PIN_RELAIS = 19;                      // projecteur
const int PIN_SDA = 21, PIN_SCL = 22;           // OLED SSD1306

// ---- Topics (docs/contrat_mqtt.md) ----
const char* T_TELEMETRY = TOPIC_PREFIX "/esp01/telemetry";
const char* T_RID = TOPIC_PREFIX "/esp01/rid";
const char* T_STATUS = TOPIC_PREFIX "/esp01/status";
const char* T_CMD = TOPIC_PREFIX "/esp01/cmd";
const char* T_ACK = TOPIC_PREFIX "/esp01/ack";
// La file de sortie copie le topic dans 32 octets (MessageSortant) : préfixe de 15 caractères au plus.
static_assert(sizeof(TOPIC_PREFIX "/esp01/telemetry") <= 32, "TOPIC_PREFIX trop long (15 caractères au plus)");

// ---- Rythmes ----
const unsigned long PERIODE_LECTURE_MS = 200;       // 3 lectures de confirmation = 0,6 s
const unsigned long PERIODE_RECONNEXION_MS = 5000;
const unsigned long PERIODE_ECRAN_MS = 300;
const unsigned long PERIODE_PIXELS_MS = 50;
const unsigned long ALARME_APRES_PERTE_MS = 5000;   // broker perdu depuis 5 s
const unsigned long ALARME_APRES_DEMARRAGE_MS = 15000;  // jamais connecté après 15 s
const uint8_t CANAL_BUZZER = 6;  // canal LEDC sur un autre timer que le servo (timer 0)

// ---- Matériel ----
WiFiClientSecure reseau;
PubSubClient mqtt(reseau);
Preferences nvs;
Adafruit_NeoPixel pixels(NB_ZONES, PIN_NEOPIXEL, NEO_GRB + NEO_KHZ800);
Servo camera;
Adafruit_SSD1306 ecran(128, 64, &Wire, -1);
bool ecranOk = false;

// ---- État ----
struct EtatZone {
  float son = 0, rf = 0, score = 0;
  Confirmation confirmation;
};
EtatZone zones[NB_ZONES];

float seuilOrange = SEUIL_ORANGE_DEFAUT, seuilRouge = SEUIL_ROUGE_DEFAUT;
int ridActif = -1;          // index dans RID_BOUTON, -1 : aucune diffusion
int ridZone = -1;           // zone annoncée avec le Remote ID, -1 : pas encore de zone
int servoAngle = 90;
bool sireneActive = false;
bool projecteurActif = false;
int ledSignalZone = -1;     // zone dont la LED clignote (action "led"), -1 : aucune
bool alarmeLocaleActive = false;
bool alarmeAcquittee = false;
bool dejaConnecte = false, etaitConnecte = false;
uint32_t nbDemarrages = 0;
char derniereCommande[24] = "-";

unsigned long derniereLecture = 0, dernierHeartbeat = 0, dernierRid = 0;
unsigned long perteBroker = 0, dernierEcran = 0, derniersPixels = 0;

// Échanges entre la boucle principale et la tâche réseau (seule à toucher PubSubClient).
struct MessageSortant {
  char topic[32];
  char charge[200];
  bool retenu;
};
struct MessageEntrant {
  uint16_t longueur;
  char charge[512];
};
QueueHandle_t fileSortie = nullptr;   // publications en attente
QueueHandle_t fileEntree = nullptr;   // commandes reçues sur portguard/esp01/cmd
volatile bool mqttConnecte = false;
volatile bool nouvelleConnexion = false;  // la boucle republie toutes les zones et le RID
volatile bool panneSimulee = false;       // commande série "panne" (test T8)
volatile bool demandeCoupure = false;     // la tâche réseau coupe la socket sans DISCONNECT
volatile bool reconnecterVite = true;     // prochaine tentative sans attendre 5 s
bool bruitActif = true;  // bruit de mesure ±0,01 ; commande série « bruit off » pour le test T7 (capteur figé)

// Dernières commandes MQTT traitées : un doublon (QoS 1) reçoit le même ack sans être réexécuté.
MemoireCommandes traitees;

// Boutons avec anti-rebond, câblés entre la broche et GND (INPUT_PULLUP).
struct Bouton {
  int pin;
  bool stable = HIGH, lu = HIGH;
  unsigned long depuis = 0;
  Bouton(int p) : pin(p) {}
  bool appui() {
    bool v = digitalRead(pin);
    unsigned long t = millis();
    if (v != lu) {
      lu = v;
      depuis = t;
    }
    if (t - depuis > 30 && v != stable) {
      stable = v;
      return stable == LOW;
    }
    return false;
  }
};
Bouton boutonsRid[NB_RID] = {{PIN_BTN_RID[0]}, {PIN_BTN_RID[1]}, {PIN_BTN_RID[2]}};
Bouton boutonAcq = {PIN_BTN_ACQ};

// ===================================================================== utilitaires

unsigned long horodatage() {
  time_t t = time(nullptr);
  return t > 1700000000 ? (unsigned long)t : 0;  // 0 tant que l'heure NTP n'est pas reçue
}

// Met le message en file pour la tâche réseau. En mode démo, l'affiche seulement.
bool publier(const char* topic, const char* charge, bool retenu = false) {
  if (!RESEAU_ACTIF) {
    Serial.printf("[demo] %s %s\n", topic, charge);
    return true;
  }
  if (!mqttConnecte) return false;
  MessageSortant m;
  copierTexte(m.topic, sizeof m.topic, topic);
  copierTexte(m.charge, sizeof m.charge, charge);
  m.retenu = retenu;
  return xQueueSend(fileSortie, &m, 0) == pdTRUE;
}

void initBuzzer() {
#if defined(ESP_ARDUINO_VERSION_MAJOR) && ESP_ARDUINO_VERSION_MAJOR >= 3
  ledcAttachChannel(PIN_BUZZER, 1000, 10, CANAL_BUZZER);
#else
  ledcSetup(CANAL_BUZZER, 1000, 10);
  ledcAttachPin(PIN_BUZZER, CANAL_BUZZER);
#endif
}

void tonBuzzer(uint32_t frequence) {  // 0 : silence
#if defined(ESP_ARDUINO_VERSION_MAJOR) && ESP_ARDUINO_VERSION_MAJOR >= 3
  ledcWriteTone(PIN_BUZZER, frequence);
#else
  ledcWriteTone(CANAL_BUZZER, frequence);
#endif
}

// ===================================================================== NVS

void chargerNvs() {
  nvs.begin("portguard", false);
  float so = nvs.getFloat("s_orange", SEUIL_ORANGE_DEFAUT);
  float sr = nvs.getFloat("s_rouge", SEUIL_ROUGE_DEFAUT);
  if (seuilsValides(so, sr)) {
    seuilOrange = so;
    seuilRouge = sr;
  }
  ridActif = nvs.getChar("rid", -1);
  if (ridActif < -1 || ridActif >= NB_RID) ridActif = -1;
  ridZone = nvs.getChar("rid_zone", -1);
  if (ridZone < -1 || ridZone >= NB_ZONES) ridZone = -1;
  servoAngle = constrain((int)nvs.getShort("servo", 90), 0, 180);
  sireneActive = nvs.getBool("sirene", false);
  projecteurActif = nvs.getBool("projo", false);
  ledSignalZone = nvs.getChar("led", -1);
  if (ledSignalZone < -1 || ledSignalZone >= NB_ZONES) ledSignalZone = -1;
  nbDemarrages = nvs.getUInt("demarrages", 0) + 1;
  nvs.putUInt("demarrages", nbDemarrages);
  Serial.printf("NVS : démarrage n°%u, seuils %.2f / %.2f, RID %s, servo %d°, sirène %d, projecteur %d\n",
                nbDemarrages, seuilOrange, seuilRouge, ridActif >= 0 ? RID_BOUTON[ridActif] : "aucun",
                servoAngle, sireneActive, projecteurActif);
}

// Appelée seulement quand l'état change (la flash s'use à chaque écriture).
void sauverEtat() {
  nvs.putFloat("s_orange", seuilOrange);
  nvs.putFloat("s_rouge", seuilRouge);
  nvs.putChar("rid", (int8_t)ridActif);
  nvs.putChar("rid_zone", (int8_t)ridZone);
  nvs.putShort("servo", (int16_t)servoAngle);
  nvs.putBool("sirene", sireneActive);
  nvs.putBool("projo", projecteurActif);
  nvs.putChar("led", (int8_t)ledSignalZone);
}

// ===================================================================== publications

void publierZone(int i) {
  char charge[200];
  jsonTelemetrie(charge, sizeof charge, ZONES[i], zones[i].son, zones[i].rf, zones[i].score,
                 zones[i].confirmation.confirme, horodatage());
  publier(T_TELEMETRY, charge);
}

void publierToutesZones() {
  for (int i = 0; i < NB_ZONES; i++) publierZone(i);
}

// Remote ID en bascule (constat d'intégration n° 2) : tant qu'un bouton est actif, le
// Remote ID est republié toutes les 3 s, et tout de suite quand sa zone change.
void publierRid(bool forcer) {
  if (ridActif < 0) return;
  float scores[NB_ZONES];
  for (int i = 0; i < NB_ZONES; i++) scores[i] = zones[i].score;
  int zone = zoneRid(scores, ridZone);
  if (zone < 0) return;  // aucune détection encore : on attend une zone
  bool change = zone != ridZone;
  if (change) {
    ridZone = zone;
    sauverEtat();
  }
  if (!forcer && !change && millis() - dernierRid < RID_REPUBLICATION_MS) return;
  char charge[128];
  jsonRid(charge, sizeof charge, RID_BOUTON[ridActif], ZONES[ridZone], horodatage());
  if (publier(T_RID, charge)) dernierRid = millis();
}

// ===================================================================== capteurs

float lireCapteur(int pin) {
  long somme = 0;
  for (int k = 0; k < 4; k++) somme += analogRead(pin);
  float v = normaliserAdc((int)(somme / 4));
  return bruitActif ? ajouterBruit(v, (int)random(-1, 2)) : v;  // random(-1, 2) : -1, 0 ou +1
}

void lireZones() {
  bool change[NB_ZONES] = {false, false, false};
  for (int i = 0; i < NB_ZONES; i++) {
    EtatZone& z = zones[i];
    z.son = lireCapteur(PIN_SON[i]);
    z.rf = lireCapteur(PIN_RF[i]);
    z.score = calculerScore(z.son, z.rf);
    change[i] = z.confirmation.lecture(niveauDe(z.score, seuilOrange, seuilRouge));
  }
  // Le Remote ID part avant la télémétrie confirmée : le moteur connaît le drone avant de
  // voir la zone monter (constat d'intégration n° 1, fausse réponse automatique sur Z1).
  publierRid(false);
  for (int i = 0; i < NB_ZONES; i++)
    if (change[i]) {
      Serial.printf("%s : niveau %s (score %.2f)\n", ZONES[i],
                    nomNiveau(zones[i].confirmation.confirme), zones[i].score);
      publierZone(i);
    }
}

// ===================================================================== commandes

void lireCommande(const uint8_t* charge, unsigned int longueur, Commande& c) {
  JsonDocument doc;
  if (deserializeJson(doc, (const char*)charge, longueur) || !doc.is<JsonObject>()) {
    // JSON illisible : l'ack « json invalide » garde l'id s'il se lit dans le texte brut,
    // sinon le moteur ne pourrait pas le rattacher à sa commande (il rejette un ack sans id).
    char id[TAILLE_ID];
    if (extraireIdBrut((const char*)charge, longueur, id, sizeof id)) c.definirId(id);
    return;
  }
  c.jsonValide = true;
  if (doc["id"].is<const char*>()) c.definirId(doc["id"].as<const char*>());
  if (doc["type"].is<const char*>()) c.definirType(doc["type"].as<const char*>());
  if (doc["zone"].is<const char*>()) c.definirZone(doc["zone"].as<const char*>());
  if (doc["actions"].is<JsonArray>()) {
    c.actionsTableau = true;
    for (JsonVariant a : doc["actions"].as<JsonArray>())
      c.ajouterAction(a.is<const char*>() ? a.as<const char*>() : nullptr);
  }
  if (doc["seuil_orange"].is<float>() && doc["seuil_rouge"].is<float>()) {
    c.seuilsNumeriques = true;
    c.seuilOrange = doc["seuil_orange"].as<float>();
    c.seuilRouge = doc["seuil_rouge"].as<float>();
  }
  if (doc["ts"].is<double>() || doc["ts"].is<long long>()) {
    c.tsPresent = true;
    c.ts = doc["ts"].as<double>();
  }
}

void executer(const Commande& c) {
  if (c.estConfig()) {
    seuilOrange = c.seuilOrange;
    seuilRouge = c.seuilRouge;
    Serial.printf("Seuils locaux : orange %.2f, rouge %.2f\n", seuilOrange, seuilRouge);
    sauverEtat();
    return;
  }
  int z = indexZone(c.zone);
  for (int i = 0; i < c.nbActions; i++) {
    switch (indexAction(c.actions[i])) {
      case A_SERVO:
        servoAngle = SERVO_ANGLE[z];
        camera.write(servoAngle);
        break;
      case A_SIRENE:
        sireneActive = true;
        break;
      case A_PROJECTEUR:
        projecteurActif = true;
        digitalWrite(PIN_RELAIS, HIGH);
        break;
      case A_LED:
        ledSignalZone = z;
        break;
      case A_STOP:
        sireneActive = false;
        projecteurActif = false;
        digitalWrite(PIN_RELAIS, LOW);
        ledSignalZone = -1;
        break;
      default:
        break;  // impossible : la commande a été validée avant
    }
  }
  sauverEtat();
}

// Appelée par la boucle principale, pour une commande reçue sur MQTT (depuisMqtt) ou tapée
// dans la console série. Une commande série est validée et exécutée de la même façon, mais son
// ack reste dans la console : le moteur ne la connaît pas et rejetterait cet ack.
void traiterCommande(const char* charge, unsigned int longueur, bool depuisMqtt) {
  Commande c;
  lireCommande((const uint8_t*)charge, longueur, c);
  Serial.printf("<- commande%s %.*s\n", depuisMqtt ? "" : " (console)", (int)min(longueur, 200u), charge);

  bool ok;
  const char* detail;
  uint32_t e = empreinte(charge, longueur);
  const CommandeTraitee* deja = depuisMqtt && c.idValide ? traitees.doublon(c.id, e, millis()) : nullptr;
  if (deja) {  // doublon : même réponse, sans réexécuter
    ok = deja->ok;
    detail = deja->detail;
    Serial.println("Doublon : même ack, pas de nouvelle exécution");
  } else {
    unsigned long maintenant = horodatage();  // 0 tant que l'heure NTP n'est pas reçue
    if (depuisMqtt && c.tsPresent && maintenant == 0)
      Serial.println("Heure NTP pas encore reçue : âge de la commande non vérifié");
    const char* erreur = validerCommande(c, maintenant);
    ok = erreur == nullptr;
    detail = ok ? (c.estConfig() ? "seuils enregistres" : "execute") : erreur;
    if (ok) executer(c);
    if (depuisMqtt && c.idValide) traitees.retenir(c.id, e, millis(), ok, detail);
  }
  char ack[160];
  jsonAck(ack, sizeof ack, c.idValide ? c.id : nullptr, ok, detail, horodatage());
  if (depuisMqtt || !RESEAU_ACTIF) publier(T_ACK, ack);  // en mode démo, publier() affiche seulement
  else Serial.printf("[console] ack %s\n", ack);
  snprintf(derniereCommande, sizeof derniereCommande, "%s %s", c.idValide ? c.id : "?",
           ok ? "ok" : "refus");
}

// ===================================================================== tâche réseau
// Seule cette tâche appelle PubSubClient. Elle peut rester bloquée plusieurs secondes sur
// une connexion TLS : la boucle principale continue pendant ce temps.

void surMessage(char* topic, uint8_t* charge, unsigned int longueur) {
  if (strcmp(topic, T_CMD) != 0) return;
  // Copie : PubSubClient réutilise son tampon. Une commande tronquée sera refusée (JSON invalide).
  MessageEntrant m;
  m.longueur = min(longueur, (unsigned int)sizeof m.charge);
  memcpy(m.charge, charge, m.longueur);
  if (xQueueSend(fileEntree, &m, 0) != pdTRUE) Serial.println("File de commandes pleine : commande ignorée");
}

// Explication des codes de PubSubClient, pour le dépannage dans le moniteur série.
const char* motifRefusMqtt(int code) {
  switch (code) {
    case -4: return "pas de réponse du broker";
    case -2: return "connexion TCP/TLS impossible : adresse, port 8883 ou certificat (ca_cert.h)";
    case 1: case 2: return "protocole ou identifiant client refusé";
    case 3: return "broker indisponible";
    case 4: return "nom d'utilisateur ou mot de passe incorrect";
    case 5: return "non autorisé : vérifier l'identifiant et ses droits (ACL)";
    default: return "voir PubSubClient::state()";
  }
}

bool connecterMqtt() {
  char horsLigne[64], enLigne[64];
  jsonStatut(horsLigne, sizeof horsLigne, false);
  jsonStatut(enLigne, sizeof enLigne, true);
  Serial.printf("Connexion MQTT à %s:%d...\n", MQTT_HOST, MQTT_PORT);
  // LWT : le broker publie "offline" (retenu) si la connexion est perdue.
  // Session propre (clean session, demande de P3) : le broker ne garde aucune commande QoS 1
  // pendant que l'ESP32 est hors ligne, donc rien n'arrive en retard à la reconnexion.
  if (!mqtt.connect(MQTT_CLIENT_ID, MQTT_USER, MQTT_PASS, T_STATUS, 1, true, horsLigne, true)) {
    Serial.printf("MQTT refusé (code %d : %s), nouvel essai dans 5 s\n", mqtt.state(), motifRefusMqtt(mqtt.state()));
    return false;
  }
  Serial.printf("MQTT connecté en tant que %s, topics %s/esp01/...\n", MQTT_USER, TOPIC_PREFIX);
  mqtt.subscribe(T_CMD, 1);  // écouter les commandes avant de publier les mesures
  bool ok = mqtt.publish(T_STATUS, enLigne, true);
  Serial.printf("-> %s %s%s\n", T_STATUS, enLigne, ok ? "" : "  (ÉCHEC)");
  return true;
}

void envoyerFile() {
  MessageSortant m;
  while (xQueueReceive(fileSortie, &m, 0) == pdTRUE) {
    bool ok = mqtt.publish(m.topic, m.charge, m.retenu);
    Serial.printf("-> %s %s%s\n", m.topic, m.charge, ok ? "" : "  (ÉCHEC)");
  }
}

void tacheReseau(void*) {
  unsigned long derniereTentative = 0;
  for (;;) {
    if (demandeCoupure) {  // T8 : coupure brutale, le broker publiera le LWT
      demandeCoupure = false;
      reseau.stop();
    }
    if (mqtt.connected()) {
      mqtt.loop();
      envoyerFile();
    } else {
      if (mqttConnecte) {
        mqttConnecte = false;
        xQueueReset(fileSortie);  // messages périmés : on republiera tout à la reconnexion
      }
      if (!panneSimulee && WiFi.status() == WL_CONNECTED &&
          (reconnecterVite || millis() - derniereTentative >= PERIODE_RECONNEXION_MS)) {
        reconnecterVite = false;
        bool ok = connecterMqtt();
        derniereTentative = millis();  // 5 s comptées à partir de la fin de la tentative
        if (ok) {
          mqttConnecte = true;
          nouvelleConnexion = true;
        }
      }
    }
    vTaskDelay(pdMS_TO_TICKS(10));
  }
}

// Canal 6 : connexion plus rapide au point d'accès simulé de Wokwi.
void demarrerWifi() {
  WiFi.begin(WIFI_SSID, WIFI_PASS, strcmp(WIFI_SSID, "Wokwi-GUEST") == 0 ? 6 : 0);
}

// Suivi du WiFi : affiche connexion et perte, relance WiFi.begin si le WiFi reste absent
// (la reconnexion automatique de l'ESP32 ne couvre pas un premier échec, par exemple quand la
// passerelle WiFi de Wokwi répond en retard), demande l'heure NTP et signale sa réception.
const unsigned long WIFI_RELANCE_MS = 15000;

void surveillerWifi(unsigned long t) {
  static bool wifiOk = false, heureDemandee = false, heureRecue = false;
  static unsigned long sansWifiDepuis = 0;
  bool ok = WiFi.status() == WL_CONNECTED;
  if (ok && !wifiOk) {
    Serial.printf("WiFi connecté : IP %s, signal %d dBm\n", WiFi.localIP().toString().c_str(), WiFi.RSSI());
    if (!heureDemandee) {
      configTime(0, 0, "pool.ntp.org", "time.google.com");  // ts des messages, âge des commandes
      heureDemandee = true;
    }
  } else if (!ok && wifiOk) {
    Serial.println("WiFi perdu : reconnexion...");
    sansWifiDepuis = t;
  }
  wifiOk = ok;
  if (!ok && t - sansWifiDepuis >= WIFI_RELANCE_MS) {
    sansWifiDepuis = t;
    Serial.printf("WiFi %s toujours absent : nouvelle tentative\n", WIFI_SSID);
    WiFi.disconnect();
    demarrerWifi();
  }
  if (!heureRecue && horodatage() != 0) {
    heureRecue = true;
    Serial.printf("Heure NTP reçue (%lu) : âge des commandes vérifié\n", horodatage());
  }
}

// Côté boucle principale : réagit aux connexions et pertes signalées par la tâche réseau.
void gererReseau(unsigned long t) {
  if (!RESEAU_ACTIF) return;
  surveillerWifi(t);
  if (nouvelleConnexion) {
    nouvelleConnexion = false;
    etaitConnecte = dejaConnecte = true;
    alarmeAcquittee = false;
    publierToutesZones();
    dernierHeartbeat = t;
    publierRid(true);
  }
  if (!mqttConnecte && etaitConnecte) {
    etaitConnecte = false;
    perteBroker = t;
    Serial.println("Broker perdu : alarme locale si une zone est ROUGE");
  }
  MessageEntrant m;
  while (xQueueReceive(fileEntree, &m, 0) == pdTRUE) traiterCommande(m.charge, m.longueur, true);
}

// ===================================================================== sorties locales

// Alarme de repli : broker injoignable et au moins une zone ROUGE (niveau local confirmé).
// En mode démo il n'y a pas de broker : l'alarme locale part dès qu'une zone passe ROUGE.
bool calculerAlarmeLocale(unsigned long t) {
  bool rouge = false;
  for (const EtatZone& z : zones) rouge |= z.confirmation.confirme == ROUGE;
  bool coupe = !mqttConnecte &&
               (!RESEAU_ACTIF ||
                (dejaConnecte ? t - perteBroker > ALARME_APRES_PERTE_MS : t > ALARME_APRES_DEMARRAGE_MS));
  if (!rouge || !coupe) {
    alarmeAcquittee = false;  // la prochaine alarme sonnera de nouveau
    return false;
  }
  return !alarmeAcquittee;
}

void majBuzzer(unsigned long t) {
  static uint32_t frequenceCourante = 0;
  uint32_t f = 0;
  if (alarmeLocaleActive) f = (t / 200) % 2 ? 2000 : 1500;  // alarme locale : rapide, aiguë
  else if (sireneActive) f = (t / 400) % 2 ? 1320 : 880;    // sirène commandée : deux tons
  if (f != frequenceCourante) {
    tonBuzzer(f);
    frequenceCourante = f;
  }
}

uint32_t couleur(Niveau n) {
  if (n == ROUGE) return pixels.Color(255, 0, 0);
  if (n == ORANGE) return pixels.Color(255, 110, 0);
  return pixels.Color(0, 150, 0);
}

void majPixels(unsigned long t) {
  bool phase = (t / 250) % 2;
  for (int i = 0; i < NB_ZONES; i++) {
    Niveau n = zones[i].confirmation.confirme;
    uint32_t c = couleur(n);
    if (ledSignalZone == i && phase) c = pixels.Color(255, 255, 255);  // action "led"
    if (alarmeLocaleActive && n == ROUGE && !phase) c = 0;               // alarme locale
    pixels.setPixelColor(i, c);
  }
  pixels.show();
}

void majEcran() {
  if (!ecranOk) return;
  ecran.clearDisplay();
  ecran.setTextSize(1);
  ecran.setTextColor(SSD1306_WHITE);
  ecran.setCursor(0, 0);
  if (!RESEAU_ACTIF) {
    ecran.println("esp01 DEMO sans MQTT");
  } else {
    const char* etat = mqttConnecte ? "MQTT ok" : (panneSimulee ? "PANNE" : "MQTT --");
    ecran.printf("esp01 %s %s\n", WiFi.status() == WL_CONNECTED ? "WiFi" : "----", etat);
  }
  for (int i = 0; i < NB_ZONES; i++)
    ecran.printf("%s %.2f %s\n", ZONES[i], zones[i].score, nomNiveau(zones[i].confirmation.confirme));
  if (ridActif < 0) ecran.println("RID aucun");
  else ecran.printf("RID %s > %s\n", RID_BOUTON[ridActif], ridZone >= 0 ? ZONES[ridZone] : "?");
  ecran.printf("Cmd %s\n", derniereCommande);
  ecran.printf("Cam %d%s%s\n", servoAngle, projecteurActif ? " PROJ" : "", sireneActive ? " SIRENE" : "");
  if (alarmeLocaleActive) {
    ecran.setTextColor(SSD1306_BLACK, SSD1306_WHITE);
    ecran.print(" ALARME LOCALE (B4) ");
  }
  ecran.display();
}

// ===================================================================== boutons

void basculerRid(int b) {
  if (ridActif == b) {
    Serial.printf("Remote ID %s arrêté\n", RID_BOUTON[b]);
    ridActif = -1;  // le moteur l'oublie après 5 s
  } else {
    Serial.printf("Remote ID %s diffusé\n", RID_BOUTON[b]);
    ridActif = b;
  }
  ridZone = -1;
  publierRid(true);
  sauverEtat();
}

void acquitter() {
  Serial.println("B4 : alarme acquittée, sirène arrêtée");
  alarmeAcquittee = alarmeLocaleActive;
  sireneActive = false;
  sauverEtat();
}

// ===================================================================== console série (tests)

void afficherEtat() {
  if (!RESEAU_ACTIF) Serial.printf("Mode démo (pas de secrets.h), démarrage n°%u\n", nbDemarrages);
  else
    Serial.printf("WiFi %s, MQTT %s, panne simulée %d, démarrage n°%u\n",
                  WiFi.status() == WL_CONNECTED ? "ok" : "--", mqttConnecte ? "ok" : "--",
                  (int)panneSimulee, nbDemarrages);
  Serial.printf("  bruit de mesure %s\n", bruitActif ? "actif (±0,01)" : "coupé (test capteur figé)");
  for (int i = 0; i < NB_ZONES; i++)
    Serial.printf("  %s son %.2f rf %.2f score %.2f %s\n", ZONES[i], zones[i].son, zones[i].rf,
                  zones[i].score, nomNiveau(zones[i].confirmation.confirme));
  Serial.printf("  seuils %.2f / %.2f, RID %s > %s, servo %d°, sirène %d, projecteur %d, LED %d\n",
                seuilOrange, seuilRouge, ridActif >= 0 ? RID_BOUTON[ridActif] : "aucun",
                ridZone >= 0 ? ZONES[ridZone] : "-", servoAngle, sireneActive, projecteurActif,
                ledSignalZone);
}

void aideSerie() {
  Serial.println("Commandes série :");
  Serial.println("  etat | panne | reprise | redemarrer | test hors_plage | test incoherent");
  Serial.println("  bruit off | bruit on   (bruit de mesure ±0,01 ; off pour le test du capteur figé)");
  Serial.println("  action <zone> <actions...>   ex. : action Z1 servo sirene projecteur");
  Serial.println("  {json}  commande complète, ex. : {\"id\":\"C1\",\"type\":\"action\",\"zone\":\"Z2\",\"actions\":[\"led\"]}");
  Serial.println("  {\"id\":\"C2\",\"type\":\"config\",\"seuil_orange\":0.3,\"seuil_rouge\":0.6}");
}

// "action Z1 servo sirene" -> même chemin (validation + ack) qu'une commande MQTT.
void actionSerie(const char* reste) {
  static unsigned int numero = 0;
  char zone[8] = "";
  char json[256];
  int n = 0;
  if (sscanf(reste, "%7s%n", zone, &n) != 1) {
    aideSerie();
    return;
  }
  int pos = snprintf(json, sizeof json, "{\"id\":\"S%u\",\"type\":\"action\",\"zone\":\"%s\",\"actions\":[",
                     ++numero, zone);
  const char* p = reste + n;
  char action[16];
  int lu = 0;
  bool premier = true;
  while (pos < (int)sizeof json - 24 && sscanf(p, "%15s%n", action, &lu) == 1) {
    pos += snprintf(json + pos, sizeof json - pos, "%s\"%s\"", premier ? "" : ",", action);
    premier = false;
    p += lu;
  }
  snprintf(json + pos, sizeof json - pos, "]}");
  traiterCommande(json, strlen(json), false);
}

void commandeSerie(const char* ligne) {
  char charge[200];
  if (ligne[0] == '{') {  // commande JSON, comme si elle arrivait sur portguard/esp01/cmd
    traiterCommande(ligne, strlen(ligne), false);
  } else if (strncmp(ligne, "action ", 7) == 0) {
    actionSerie(ligne + 7);
  } else if (strcmp(ligne, "etat") == 0) {
    afficherEtat();
  } else if (!RESEAU_ACTIF && (strcmp(ligne, "panne") == 0 || strcmp(ligne, "reprise") == 0)) {
    Serial.println("Mode démo : pas de broker (ajouter secrets.h pour les tests réseau)");
  } else if (strcmp(ligne, "panne") == 0) {  // T8 : coupe la connexion sans DISCONNECT -> LWT
    panneSimulee = true;
    demandeCoupure = true;
    Serial.println("Panne simulée : broker coupé, pas de reconnexion");
  } else if (strcmp(ligne, "reprise") == 0) {
    panneSimulee = false;
    reconnecterVite = true;
    Serial.println("Fin de panne : reconnexion");
  } else if (strcmp(ligne, "redemarrer") == 0) {  // T9
    ESP.restart();
  } else if (strcmp(ligne, "bruit off") == 0) {  // T7 : valeurs fixes -> « capteur figé » après 60 s
    bruitActif = false;
    Serial.println("Bruit de mesure coupé : laisser une zone au-dessus de 0,4 sans y toucher ~70 s");
  } else if (strcmp(ligne, "bruit on") == 0) {
    bruitActif = true;
    Serial.println("Bruit de mesure actif (±0,01)");
  } else if (strcmp(ligne, "test hors_plage") == 0) {  // T7 : le moteur doit rejeter
    jsonTelemetrie(charge, sizeof charge, "Z2", 1.0f, 1.0f, 1.2f, ROUGE, horodatage());
    publier(T_TELEMETRY, charge);
  } else if (strcmp(ligne, "test incoherent") == 0) {  // T7 : score != 0,5 son + 0,5 rf
    jsonTelemetrie(charge, sizeof charge, "Z2", 0.1f, 0.1f, 0.9f, ROUGE, horodatage());
    publier(T_TELEMETRY, charge);
  } else if (ligne[0]) {
    aideSerie();
  }
}

void lireSerie() {
  static char ligne[300];
  static uint8_t n = 0;
  while (Serial.available()) {
    char c = Serial.read();
    if (c == '\r') continue;
    if (c == '\n') {
      ligne[n] = '\0';
      commandeSerie(ligne);
      n = 0;
    } else if (n < sizeof ligne - 1) {
      ligne[n++] = c;
    }
  }
}

// ===================================================================== setup / loop

void setup() {
  Serial.begin(115200);
  Serial.println("\nPortGuard Twin, firmware esp01");

  for (int b = 0; b < NB_RID; b++) pinMode(PIN_BTN_RID[b], INPUT_PULLUP);
  pinMode(PIN_BTN_ACQ, INPUT_PULLUP);
  pinMode(PIN_RELAIS, OUTPUT);
  analogReadResolution(12);

  chargerNvs();  // seuils et état d'avant le redémarrage
  digitalWrite(PIN_RELAIS, projecteurActif ? HIGH : LOW);

  pixels.begin();
  pixels.setBrightness(80);
  ESP32PWM::allocateTimer(0);  // le servo garde le timer 0, le buzzer prend le canal 6 (timer 3)
  camera.setPeriodHertz(50);
  camera.attach(PIN_SERVO, 500, 2400);
  camera.write(servoAngle);
  initBuzzer();

  Wire.begin(PIN_SDA, PIN_SCL);
  ecranOk = ecran.begin(SSD1306_SWITCHCAPVCC, 0x3C);
  if (!ecranOk) Serial.println("OLED absent : on continue sans écran");

  fileSortie = xQueueCreate(16, sizeof(MessageSortant));
  fileEntree = xQueueCreate(4, sizeof(MessageEntrant));

  if (!RESEAU_ACTIF) {
    Serial.println("MODE DÉMO : pas de secrets.h, aucun broker. Tout réagit en local :");
    Serial.println("  potentiomètres -> score, LED et OLED ; ROUGE -> alarme locale (B4 acquitte)");
    Serial.println("  B1-B3 -> Remote ID ; commandes tapées ici -> servo, sirène, projecteur, LED");
    aideSerie();
    return;
  }

#if TLS_VERIFIER
  reseau.setCACert(CA_CERT);
#else
  reseau.setInsecure();  // dépannage seulement : aucune vérification du broker
  Serial.println("ATTENTION : TLS sans vérification du certificat");
#endif
  mqtt.setServer(MQTT_HOST, MQTT_PORT);
  mqtt.setCallback(surMessage);
  mqtt.setBufferSize(512);
  mqtt.setKeepAlive(15);    // LWT publié environ 20 s après une coupure
  mqtt.setSocketTimeout(5);

  WiFi.mode(WIFI_STA);
  WiFi.setAutoReconnect(true);
  demarrerWifi();
  Serial.printf("WiFi %s...\n", WIFI_SSID);
  // Cœur 0 pour le réseau, la boucle Arduino reste sur le cœur 1.
  xTaskCreatePinnedToCore(tacheReseau, "reseau", 10240, nullptr, 1, nullptr, 0);
}

void loop() {
  unsigned long t = millis();
  lireSerie();
  gererReseau(t);

  if (t - derniereLecture >= PERIODE_LECTURE_MS) {
    derniereLecture = t;
    lireZones();
  }
  if (mqttConnecte && t - dernierHeartbeat >= HEARTBEAT_MS) {  // signal de vie
    dernierHeartbeat = t;
    publierToutesZones();
  }
  publierRid(false);

  for (int b = 0; b < NB_RID; b++)
    if (boutonsRid[b].appui()) basculerRid(b);
  if (boutonAcq.appui()) acquitter();

  alarmeLocaleActive = calculerAlarmeLocale(t);
  majBuzzer(t);
  if (t - derniersPixels >= PERIODE_PIXELS_MS) {
    derniersPixels = t;
    majPixels(t);
  }
  if (t - dernierEcran >= PERIODE_ECRAN_MS) {
    dernierEcran = t;
    majEcran();
  }
}
