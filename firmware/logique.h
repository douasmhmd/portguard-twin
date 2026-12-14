// PortGuard Twin — logique pure du firmware ESP32 (P2 · Omar)
//
// Tout ce qui porte une règle du projet est ici : score, niveau local, confirmation sur
// 3 lectures, zone du Remote ID, validation des commandes, format des messages MQTT.
// Ce fichier ne dépend pas d'Arduino : il est compilé tel quel par l'ESP32 (Wokwi) et par
// g++ sur PC pour les tests (firmware/tests/test_logique.cpp).
//
// Règles : docs/backbone.md (sections 4, 6, 8) · Messages : docs/contrat_mqtt.md
// Les valeurs viennent de config/port_config.json : toute modification passe par ce fichier.
#pragma once

#include <math.h>
#include <stddef.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>

namespace pg {

// ---------------------------------------------------------------- valeurs (port_config.json)
const float POIDS_SON = 0.5f;                     // regles.poids_son
const float POIDS_RF = 0.5f;                      // regles.poids_rf
const float SEUIL_DETECTION = 0.4f;               // regles.seuil_detection
const uint8_t LECTURES_CONFIRMATION = 3;          // regles.lectures_confirmation
const unsigned long HEARTBEAT_MS = 10000;         // regles.heartbeat_s
const unsigned long RID_REPUBLICATION_MS = 3000;  // contrat : republier toutes les 3 s (validité 5 s)

// Seuils locaux du niveau_local (contrat, exemple de commande "config").
// Modifiables à distance par une commande "config", puis gardés en NVS.
const float SEUIL_ORANGE_DEFAUT = 0.4f;
const float SEUIL_ROUGE_DEFAUT = 0.7f;

// Écart minimal pour que le Remote ID change de zone (évite le va-et-vient entre deux
// zones aux scores proches pendant qu'on tourne un potentiomètre).
const float ECART_CHANGEMENT_ZONE_RID = 0.1f;

const char* const NOEUD = "esp01";

// Zones couvertes par l'ESP32 (port_config.json : zones dont la source est esp01)
const int NB_ZONES = 3;
const char* const ZONES[NB_ZONES] = {"Z1", "Z2", "Z4"};
const int SERVO_ANGLE[NB_ZONES] = {0, 90, 180};  // zones.Zx.servo_angle

// Boutons Remote ID (contrat) : B1 = D1, B2 = D6, B3 = UNKNOWN
const int NB_RID = 3;
const char* const RID_BOUTON[NB_RID] = {"D1", "D6", "UNKNOWN"};

// Actions physiques acceptées par l'ESP32 (actions dont la cible est esp01)
enum Action : int8_t { A_INCONNUE = -1, A_SERVO = 0, A_SIRENE, A_PROJECTEUR, A_LED, A_STOP };
const int NB_ACTIONS = 5;
const char* const ACTIONS[NB_ACTIONS] = {"servo", "sirene", "projecteur", "led", "stop"};

// ---------------------------------------------------------------- niveaux et score
enum Niveau : uint8_t { VERT = 0, ORANGE = 1, ROUGE = 2 };

inline const char* nomNiveau(Niveau n) {
  return n == ROUGE ? "ROUGE" : (n == ORANGE ? "ORANGE" : "VERT");
}

inline float arrondi2(float x) { return roundf(x * 100.0f) / 100.0f; }

// Ramène une valeur dans [0, 1] ; une valeur non finie (NaN) devient 0.
inline float borner01(float x) {
  if (!(x >= 0.0f)) return 0.0f;
  if (x > 1.0f) return 1.0f;
  return x;
}

// Lecture ADC 12 bits (0 à 4095) -> valeur entre 0 et 1, arrondie à 2 décimales.
inline float normaliserAdc(int brut, int maximum = 4095) {
  return arrondi2(borner01((float)brut / (float)maximum));
}

// Bruit de mesure de ±0,01 (demande de P4). Un potentiomètre de Wokwi immobile donne toujours
// exactement la même valeur, que le moteur rejette comme « capteur figé » après 60 s ; un vrai
// capteur bouge toujours un peu. `pas` vaut -1, 0 ou +1 (tirage aléatoire dans le firmware).
// Près des bornes, le bruit est centré sur 0,99 (ou 0,01) : un potentiomètre à fond donne 0,98, 0,99
// ou 1,00, soit trois valeurs comme ailleurs. Avec deux valeurs seulement (0,99 ou 1,00), le moteur
// rejetait encore une zone à fond dans environ 1,5 % des maintiens de 4 minutes (simulation).
const float BRUIT_MESURE = 0.01f;
inline float ajouterBruit(float valeur, int pas) {
  if (pas > 1) pas = 1;
  if (pas < -1) pas = -1;
  float centre = borner01(valeur);
  if (centre > 1.0f - BRUIT_MESURE) centre = 1.0f - BRUIT_MESURE;
  if (centre < BRUIT_MESURE) centre = BRUIT_MESURE;
  return arrondi2(borner01(centre + (float)pas * BRUIT_MESURE));
}

// score = 0,5 × son + 0,5 × rf (backbone, section 4)
inline float calculerScore(float son, float rf) {
  return arrondi2(borner01(POIDS_SON * son + POIDS_RF * rf));
}

inline Niveau niveauDe(float score, float seuilOrange, float seuilRouge) {
  if (score >= seuilRouge) return ROUGE;
  if (score >= seuilOrange) return ORANGE;
  return VERT;
}

// Seuils acceptés (backbone, section 8) : dans [0, 1] et seuil_orange < seuil_rouge.
inline bool seuilsValides(float seuilOrange, float seuilRouge) {
  if (!isfinite(seuilOrange) || !isfinite(seuilRouge)) return false;
  if (seuilOrange < 0.0f || seuilOrange > 1.0f) return false;
  if (seuilRouge < 0.0f || seuilRouge > 1.0f) return false;
  return seuilOrange < seuilRouge;
}

// Un changement de niveau n'est retenu qu'après N lectures consécutives identiques.
struct Confirmation {
  Niveau confirme = VERT;
  Niveau candidat = VERT;
  uint8_t compte = 0;
  bool initialise = false;

  // Retourne true quand le niveau confirmé change (et à la toute première lecture).
  bool lecture(Niveau lu, uint8_t n = LECTURES_CONFIRMATION) {
    if (!initialise) {
      initialise = true;
      confirme = candidat = lu;
      compte = 0;
      return true;
    }
    if (lu == confirme) {
      candidat = lu;
      compte = 0;
      return false;
    }
    if (lu != candidat) {
      candidat = lu;
      compte = 1;
    } else {
      compte++;
    }
    if (compte >= n) {
      confirme = lu;
      compte = 0;
      return true;
    }
    return false;
  }
};

// ---------------------------------------------------------------- zones et Remote ID
inline int indexZone(const char* zone) {
  if (!zone) return -1;
  for (int i = 0; i < NB_ZONES; i++)
    if (strcmp(zone, ZONES[i]) == 0) return i;
  return -1;
}

inline Action indexAction(const char* action) {
  if (!action) return A_INCONNUE;
  for (int i = 0; i < NB_ACTIONS; i++)
    if (strcmp(action, ACTIONS[i]) == 0) return (Action)i;
  return A_INCONNUE;
}

// Zone à annoncer avec le Remote ID : celle au score le plus élevé (contrat).
// - Aucune zone au-dessus du seuil de détection : on garde la zone précédente (drone posé),
//   ou -1 s'il n'y en a pas encore (on attend une détection avant de publier).
// - On ne change de zone que si la nouvelle dépasse l'actuelle d'au moins 0,1.
inline int zoneRid(const float scores[NB_ZONES], int precedente) {
  int meilleure = 0;
  for (int i = 1; i < NB_ZONES; i++)
    if (scores[i] > scores[meilleure]) meilleure = i;
  if (scores[meilleure] < SEUIL_DETECTION) return precedente;
  if (precedente >= 0 && precedente < NB_ZONES && precedente != meilleure &&
      scores[precedente] >= SEUIL_DETECTION &&
      scores[meilleure] - scores[precedente] < ECART_CHANGEMENT_ZONE_RID)
    return precedente;
  return meilleure;
}

// ---------------------------------------------------------------- commandes
const int MAX_ACTIONS_COMMANDE = 8;
const size_t TAILLE_ID = 16;

// Copie src dans dst si elle tient ; sinon dst devient vide et la fonction retourne false.
inline bool copierTexte(char* dst, size_t taille, const char* src) {
  if (taille == 0) return false;
  dst[0] = '\0';
  if (!src) return false;
  size_t n = strlen(src);
  if (n >= taille) return false;
  memcpy(dst, src, n + 1);
  return true;
}

// Identifiant de commande renvoyable tel quel dans l'ack : 1 à 15 caractères
// [A-Za-z0-9_-], donc sans guillemet ni caractère de contrôle (pas d'injection JSON).
inline bool idAcceptable(const char* id) {
  if (!id) return false;
  size_t n = strlen(id);
  if (n == 0 || n >= TAILLE_ID) return false;
  for (size_t i = 0; i < n; i++) {
    char c = id[i];
    bool ok = (c >= 'A' && c <= 'Z') || (c >= 'a' && c <= 'z') || (c >= '0' && c <= '9') ||
              c == '_' || c == '-';
    if (!ok) return false;
  }
  return true;
}

// JSON illisible (test T6) : on cherche quand même `"id": "C123"` dans le texte brut, pour que
// l'ack `json invalide` porte l'identifiant attendu par le moteur (qui rejette un ack sans id).
// Seul le format des commandes du moteur est accepté : `C` suivi de 1 à 9 chiffres.
inline bool extraireIdBrut(const char* brut, size_t n, char* id, size_t taille) {
  if (!brut || !id || taille == 0) return false;
  id[0] = '\0';
  for (size_t i = 0; i + 4 <= n; i++) {
    if (memcmp(brut + i, "\"id\"", 4) != 0) continue;
    size_t j = i + 4;
    while (j < n && (brut[j] == ' ' || brut[j] == '\t' || brut[j] == '\r' || brut[j] == '\n')) j++;
    if (j >= n || brut[j] != ':') continue;
    j++;
    while (j < n && (brut[j] == ' ' || brut[j] == '\t' || brut[j] == '\r' || brut[j] == '\n')) j++;
    if (j + 1 >= n || brut[j] != '"' || brut[j + 1] != 'C') continue;
    size_t debut = j + 1, k = debut + 1;
    while (k < n && k - debut <= 10 && brut[k] >= '0' && brut[k] <= '9') k++;
    size_t chiffres = k - debut - 1;
    if (chiffres < 1 || chiffres > 9 || k >= n || brut[k] != '"') continue;
    size_t longueur = k - debut;
    if (longueur >= taille) return false;
    memcpy(id, brut + debut, longueur);
    id[longueur] = '\0';
    return true;
  }
  return false;
}

// Doublons (QoS 1) : un message reçu deux fois reçoit le même ack sans être réexécuté.
// Un doublon a le même id ET le même contenu, et arrive dans les 30 s. Le moteur numérote ses
// commandes à partir de C1 à chaque démarrage : un nouveau « C1 » (autre contenu, autre ts)
// est donc bien exécuté, même si l'ancien C1 est encore en mémoire.
const unsigned long DOUBLON_FENETRE_MS = 30000;

inline uint32_t empreinte(const char* s, size_t n) {  // FNV-1a 32 bits
  uint32_t h = 2166136261u;
  for (size_t i = 0; i < n; i++) {
    h ^= (uint8_t)s[i];
    h *= 16777619u;
  }
  return h;
}

struct CommandeTraitee {
  char id[TAILLE_ID];
  uint32_t empreinte;
  unsigned long instant;
  bool ok;
  const char* detail;  // toujours un texte constant (motif de validerCommande)
};

struct MemoireCommandes {
  static const int TAILLE = 8;
  CommandeTraitee t[TAILLE] = {};
  int prochaine = 0;

  const CommandeTraitee* doublon(const char* id, uint32_t e, unsigned long maintenant) const {
    for (const CommandeTraitee& x : t)
      if (x.id[0] && strcmp(x.id, id) == 0 && x.empreinte == e &&
          maintenant - x.instant < DOUBLON_FENETRE_MS)
        return &x;
    return nullptr;
  }
  void retenir(const char* id, uint32_t e, unsigned long maintenant, bool ok, const char* detail) {
    CommandeTraitee& x = t[prochaine];
    copierTexte(x.id, sizeof x.id, id);
    x.empreinte = e;
    x.instant = maintenant;
    x.ok = ok;
    x.detail = detail;
    prochaine = (prochaine + 1) % TAILLE;
  }
};

// Commande reçue, déjà extraite du JSON (la lecture JSON est faite dans sketch.ino).
struct Commande {
  bool jsonValide = false;
  bool idValide = false;
  char id[TAILLE_ID] = {0};
  char type[12] = {0};
  char zone[8] = {0};
  bool actionsTableau = false;
  int nbActions = 0;            // nombre d'éléments du tableau (même au-delà du maximum)
  bool actionIllisible = false; // élément non texte ou trop long
  char actions[MAX_ACTIONS_COMMANDE][12] = {{0}};
  bool seuilsNumeriques = false;
  float seuilOrange = 0.0f;
  float seuilRouge = 0.0f;
  bool tsPresent = false;       // champ `ts` numérique présent (heure d'envoi du moteur, en s)
  double ts = 0.0;

  void definirId(const char* s) { idValide = idAcceptable(s) && copierTexte(id, sizeof id, s); }
  void definirType(const char* s) { copierTexte(type, sizeof type, s); }
  void definirZone(const char* s) { copierTexte(zone, sizeof zone, s); }

  void ajouterAction(const char* a) {
    if (nbActions < MAX_ACTIONS_COMMANDE) {
      if (!copierTexte(actions[nbActions], sizeof actions[0], a)) actionIllisible = true;
    }
    nbActions++;
  }

  bool estAction() const { return strcmp(type, "action") == 0; }
  bool estConfig() const { return strcmp(type, "config") == 0; }
};

// Commande en retard (demande de P3) : une commande QoS 1 livrée tard (session du broker,
// message retenu, file pleine) ne doit pas déclencher une sirène à retardement. Refusée si son
// `ts` a plus de 10 s, comme dans le rapport (« une sirène déclenchée avec dix secondes de retard
// n'a plus de sens »). Les 3 s du délai d'ack restent couvertes, ainsi qu'un léger décalage
// d'horloge entre le PC du moteur et l'ESP32. On ne juge pas sans heure NTP (maintenant = 0)
// ni sans `ts` ; un `ts` dans le futur (horloge du PC en avance) est accepté.
const unsigned long COMMANDE_AGE_MAX_S = 10;

inline bool commandePerimee(const Commande& c, unsigned long maintenant) {
  if (maintenant == 0 || !c.tsPresent) return false;
  return (double)maintenant - c.ts > (double)COMMANDE_AGE_MAX_S;
}

// Règles de rejet de l'ESP32 (backbone, section 8).
// Retourne nullptr si la commande est valide, sinon le motif renvoyé dans l'ack (`detail`).
inline const char* validerCommande(const Commande& c, unsigned long maintenant = 0) {
  if (!c.jsonValide) return "json invalide";
  if (!c.idValide) return "id invalide";
  if (commandePerimee(c, maintenant)) return "commande perimee";
  if (c.estAction()) {
    int z = indexZone(c.zone);
    if (z < 0) return "zone inconnue";
    if (!c.actionsTableau || c.nbActions == 0) return "actions manquantes";
    if (c.nbActions > MAX_ACTIONS_COMMANDE) return "trop d'actions";
    if (c.actionIllisible) return "action non autorisee";
    for (int i = 0; i < c.nbActions; i++) {
      Action a = indexAction(c.actions[i]);
      if (a == A_INCONNUE) return "action non autorisee";
      // Défense en profondeur : port_config.json interdit la sirène en Z4 (gare passagers).
      if (a == A_SIRENE && strcmp(ZONES[z], "Z4") == 0) return "sirene interdite en Z4";
    }
    return nullptr;
  }
  if (c.estConfig()) {
    if (!c.seuilsNumeriques) return "seuils manquants";
    if (!seuilsValides(c.seuilOrange, c.seuilRouge)) {
      bool dansPlage = isfinite(c.seuilOrange) && isfinite(c.seuilRouge) &&
                       c.seuilOrange >= 0.0f && c.seuilOrange <= 1.0f &&
                       c.seuilRouge >= 0.0f && c.seuilRouge <= 1.0f;
      return dansPlage ? "seuil_orange >= seuil_rouge" : "seuil hors de [0, 1]";
    }
    return nullptr;
  }
  return "type inconnu";
}

// ---------------------------------------------------------------- messages (contrat MQTT)
// Chaque fonction écrit le JSON dans buf et retourne sa longueur (comme snprintf).
inline int jsonTelemetrie(char* buf, size_t taille, const char* zone, float son, float rf,
                          float score, Niveau niveau, unsigned long ts) {
  return snprintf(buf, taille,
                  "{\"node\":\"%s\",\"zone\":\"%s\",\"son\":%.2f,\"rf\":%.2f,\"score\":%.2f,"
                  "\"niveau_local\":\"%s\",\"ts\":%lu}",
                  NOEUD, zone, son, rf, score, nomNiveau(niveau), ts);
}

inline int jsonRid(char* buf, size_t taille, const char* rid, const char* zone, unsigned long ts) {
  return snprintf(buf, taille, "{\"node\":\"%s\",\"rid\":\"%s\",\"zone\":\"%s\",\"ts\":%lu}",
                  NOEUD, rid, zone, ts);
}

inline int jsonStatut(char* buf, size_t taille, bool enLigne) {
  return snprintf(buf, taille, "{\"node\":\"%s\",\"etat\":\"%s\"}", NOEUD,
                  enLigne ? "online" : "offline");
}

// id vaut nullptr quand la commande n'a pas d'identifiant lisible : l'ack porte alors "id": null.
// detail est toujours un texte du firmware (jamais une donnée reçue).
inline int jsonAck(char* buf, size_t taille, const char* id, bool ok, const char* detail,
                   unsigned long ts) {
  if (id && idAcceptable(id))
    return snprintf(buf, taille, "{\"id\":\"%s\",\"ok\":%s,\"detail\":\"%s\",\"ts\":%lu}", id,
                    ok ? "true" : "false", detail, ts);
  return snprintf(buf, taille, "{\"id\":null,\"ok\":%s,\"detail\":\"%s\",\"ts\":%lu}",
                  ok ? "true" : "false", detail, ts);
}

}  // namespace pg
