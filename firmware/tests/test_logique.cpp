// Tests sur PC de firmware/logique.h (P2), sans ESP32 ni Wokwi.
//
//   g++ -std=c++11 -Wall -Wextra -o test_logique firmware/tests/test_logique.cpp
//   ./test_logique                                   # tests unitaires
//   ./test_logique --messages | python firmware/tests/verifier_contrat.py
//                                                    # messages passés au validateur du moteur
#include <stdio.h>
#include <string.h>

#include "../logique.h"

using namespace pg;

static int echecs = 0, total = 0;
#define VERIFIER(cond)                                                    \
  do {                                                                    \
    total++;                                                              \
    if (!(cond)) {                                                        \
      echecs++;                                                           \
      printf("ÉCHEC ligne %d : %s\n", __LINE__, #cond);                   \
    }                                                                     \
  } while (0)
static bool memeTexte(const char* a, const char* b) {
  if (!a || !b) return a == b;
  return strcmp(a, b) == 0;
}
#define MEME_TEXTE(a, b) VERIFIER(memeTexte((a), (b)))

static Commande action(const char* id, const char* zone, const char* const* actions, int n) {
  Commande c;
  c.jsonValide = true;
  c.definirId(id);
  c.definirType("action");
  c.definirZone(zone);
  c.actionsTableau = true;
  for (int i = 0; i < n; i++) c.ajouterAction(actions[i]);
  return c;
}

static Commande config(const char* id, float so, float sr) {
  Commande c;
  c.jsonValide = true;
  c.definirId(id);
  c.definirType("config");
  c.seuilsNumeriques = true;
  c.seuilOrange = so;
  c.seuilRouge = sr;
  return c;
}

static void testScore() {
  VERIFIER(normaliserAdc(0) == 0.0f);
  VERIFIER(normaliserAdc(4095) == 1.0f);
  VERIFIER(normaliserAdc(2048) == 0.5f);
  VERIFIER(normaliserAdc(5000) == 1.0f);  // borné
  VERIFIER(normaliserAdc(-3) == 0.0f);
  VERIFIER(calculerScore(0.8f, 0.64f) == 0.72f);  // exemple du contrat
  VERIFIER(calculerScore(1.0f, 1.0f) == 1.0f);
  VERIFIER(calculerScore(0.9f, 0.1f) == 0.5f);
  // Le score publié reste à moins de 0,05 de 0,5 son + 0,5 rf pour toutes les lectures ADC.
  float pire = 0;
  for (int s = 0; s <= 4095; s += 7)
    for (int r = 0; r <= 4095; r += 13) {
      float son = normaliserAdc(s), rf = normaliserAdc(r), score = calculerScore(son, rf);
      float ecart = fabsf(score - (0.5f * son + 0.5f * rf));
      if (ecart > pire) pire = ecart;
      VERIFIER(score >= 0.0f && score <= 1.0f);
    }
  VERIFIER(pire <= 0.0051f);
}

static void testNiveaux() {
  VERIFIER(niveauDe(0.39f, 0.4f, 0.7f) == VERT);
  VERIFIER(niveauDe(0.40f, 0.4f, 0.7f) == ORANGE);
  VERIFIER(niveauDe(0.69f, 0.4f, 0.7f) == ORANGE);
  VERIFIER(niveauDe(0.70f, 0.4f, 0.7f) == ROUGE);
  VERIFIER(niveauDe(calculerScore(0.7f, 0.7f), 0.4f, 0.7f) == ROUGE);
  VERIFIER(strcmp(nomNiveau(ORANGE), "ORANGE") == 0);
  VERIFIER(seuilsValides(0.4f, 0.7f));
  VERIFIER(!seuilsValides(0.7f, 0.7f));
  VERIFIER(!seuilsValides(-0.1f, 0.7f));
  VERIFIER(!seuilsValides(0.4f, 1.2f));
  VERIFIER(!seuilsValides(NAN, 0.7f));
}

static void testConfirmation() {
  Confirmation c;
  VERIFIER(c.lecture(VERT) && c.confirme == VERT);  // première lecture : publiée
  VERIFIER(!c.lecture(ROUGE));
  VERIFIER(!c.lecture(ROUGE) && c.confirme == VERT);
  VERIFIER(c.lecture(ROUGE) && c.confirme == ROUGE);  // 3e lecture identique : confirmé
  VERIFIER(!c.lecture(ROUGE));
  // Une lecture parasite ne change rien et remet le compteur à zéro
  VERIFIER(!c.lecture(VERT));
  VERIFIER(!c.lecture(ROUGE));
  VERIFIER(!c.lecture(VERT));
  VERIFIER(!c.lecture(VERT) && c.confirme == ROUGE);
  VERIFIER(c.lecture(VERT) && c.confirme == VERT);
  // Candidat qui change en route : il faut 3 lectures du même niveau
  VERIFIER(!c.lecture(ORANGE));
  VERIFIER(!c.lecture(ROUGE));
  VERIFIER(!c.lecture(ROUGE));
  VERIFIER(c.lecture(ROUGE) && c.confirme == ROUGE);
}

static void testZoneRid() {
  float rien[3] = {0.0f, 0.0f, 0.0f};
  VERIFIER(zoneRid(rien, -1) == -1);  // aucune détection : on attend
  VERIFIER(zoneRid(rien, 1) == 1);    // drone posé : il garde sa zone
  float z2[3] = {0.1f, 0.72f, 0.2f};
  VERIFIER(zoneRid(z2, -1) == 1);
  VERIFIER(zoneRid(z2, 0) == 1);  // l'ancienne zone n'a plus de détection
  float proches[3] = {0.65f, 0.70f, 0.0f};
  VERIFIER(zoneRid(proches, 0) == 0);  // écart < 0,1 : pas de va-et-vient
  float nette[3] = {0.45f, 0.80f, 0.0f};
  VERIFIER(zoneRid(nette, 0) == 1);
  float z4[3] = {0.0f, 0.0f, 0.4f};
  VERIFIER(zoneRid(z4, -1) == 2);  // le seuil de détection est inclus
}

static void testCommandes() {
  const char* intrusZ2[] = {"servo", "sirene", "projecteur"};
  MEME_TEXTE(validerCommande(action("C1", "Z2", intrusZ2, 3)), nullptr);
  const char* z4[] = {"servo", "led"};
  MEME_TEXTE(validerCommande(action("C2", "Z4", z4, 2)), nullptr);
  const char* stop[] = {"stop"};
  MEME_TEXTE(validerCommande(action("C3", "Z1", stop, 1)), nullptr);
  MEME_TEXTE(validerCommande(config("C4", 0.4f, 0.7f)), nullptr);

  // Rejets de la section 8 du backbone
  Commande illisible;
  MEME_TEXTE(validerCommande(illisible), "json invalide");
  Commande sansId = action("", "Z2", stop, 1);
  MEME_TEXTE(validerCommande(sansId), "id invalide");
  MEME_TEXTE(validerCommande(action("C\"1", "Z2", stop, 1)), "id invalide");  // injection
  Commande type = action("C5", "Z2", stop, 1);
  type.definirType("reboot");
  MEME_TEXTE(validerCommande(type), "type inconnu");
  MEME_TEXTE(validerCommande(action("C6", "Z3", stop, 1)), "zone inconnue");
  MEME_TEXTE(validerCommande(action("C7", "Z9", stop, 1)), "zone inconnue");
  MEME_TEXTE(validerCommande(action("C8", "Z2", stop, 0)), "actions manquantes");
  const char* operateur[] = {"servo", "alerte_pc"};
  MEME_TEXTE(validerCommande(action("C9", "Z2", operateur, 2)), "action non autorisee");
  const char* nulle[] = {nullptr};
  MEME_TEXTE(validerCommande(action("C10", "Z2", nulle, 1)), "action non autorisee");
  const char* longue[] = {"projecteur_tres_long"};
  MEME_TEXTE(validerCommande(action("C11", "Z2", longue, 1)), "action non autorisee");
  const char* sireneZ4[] = {"servo", "sirene"};
  MEME_TEXTE(validerCommande(action("C12", "Z4", sireneZ4, 2)), "sirene interdite en Z4");
  const char* neuf[] = {"led", "led", "led", "led", "led", "led", "led", "led", "led"};
  MEME_TEXTE(validerCommande(action("C13", "Z2", neuf, 9)), "trop d'actions");
  MEME_TEXTE(validerCommande(config("C14", 0.7f, 0.4f)), "seuil_orange >= seuil_rouge");
  MEME_TEXTE(validerCommande(config("C15", 0.4f, 1.5f)), "seuil hors de [0, 1]");
  MEME_TEXTE(validerCommande(config("C16", -0.2f, 0.5f)), "seuil hors de [0, 1]");
  Commande sansSeuils = config("C17", 0.4f, 0.7f);
  sansSeuils.seuilsNumeriques = false;
  MEME_TEXTE(validerCommande(sansSeuils), "seuils manquants");

  // Commande en retard (demande de P3) : refusée si son ts a plus de 10 s.
  const unsigned long T = 1765480000UL;
  auto avecTs = [&](const char* id, double ts) {
    Commande c = action(id, "Z2", intrusZ2, 3);
    c.tsPresent = true;
    c.ts = ts;
    return c;
  };
  MEME_TEXTE(validerCommande(avecTs("C20", T), T), nullptr);            // à l'heure
  MEME_TEXTE(validerCommande(avecTs("C21", T - 3), T + 0), nullptr);    // délai d'ack
  MEME_TEXTE(validerCommande(avecTs("C22", T - 10), T), nullptr);       // limite incluse
  MEME_TEXTE(validerCommande(avecTs("C23", T - 11), T), "commande perimee");
  MEME_TEXTE(validerCommande(avecTs("C24", T - 3600), T), "commande perimee");
  MEME_TEXTE(validerCommande(avecTs("C25", 0), T), "commande perimee");  // ts à 0 : 1970
  MEME_TEXTE(validerCommande(avecTs("C26", T + 30), T), nullptr);       // horloge du PC en avance
  MEME_TEXTE(validerCommande(avecTs("C27", T - 3600), 0), nullptr);     // pas d'heure NTP : pas de jugement
  MEME_TEXTE(validerCommande(action("C28", "Z2", intrusZ2, 3), T), nullptr);  // sans ts
  Commande vieilleConfig = config("C29", 0.4f, 0.7f);
  vieilleConfig.tsPresent = true;
  vieilleConfig.ts = T - 60;
  MEME_TEXTE(validerCommande(vieilleConfig, T), "commande perimee");
  // Ordre des motifs : JSON et id d'abord, puis l'âge, puis le reste.
  Commande vieilleEtFausse = avecTs("C30", T - 60);
  vieilleEtFausse.definirZone("Z9");
  MEME_TEXTE(validerCommande(vieilleEtFausse, T), "commande perimee");
  Commande vieilleSansId = avecTs("", T - 60);
  MEME_TEXTE(validerCommande(vieilleSansId, T), "id invalide");
}

static void testMessages() {
  char b[200];
  jsonTelemetrie(b, sizeof b, "Z2", 0.78f, 0.66f, 0.72f, ROUGE, 1765480000UL);
  VERIFIER(strcmp(b, "{\"node\":\"esp01\",\"zone\":\"Z2\",\"son\":0.78,\"rf\":0.66,\"score\":0.72,"
                     "\"niveau_local\":\"ROUGE\",\"ts\":1765480000}") == 0);
  jsonRid(b, sizeof b, "D6", "Z2", 1765480001UL);
  VERIFIER(strcmp(b, "{\"node\":\"esp01\",\"rid\":\"D6\",\"zone\":\"Z2\",\"ts\":1765480001}") == 0);
  jsonStatut(b, sizeof b, false);
  VERIFIER(strcmp(b, "{\"node\":\"esp01\",\"etat\":\"offline\"}") == 0);
  jsonAck(b, sizeof b, "C1", true, "execute", 1765480003UL);
  VERIFIER(strcmp(b, "{\"id\":\"C1\",\"ok\":true,\"detail\":\"execute\",\"ts\":1765480003}") == 0);
  jsonAck(b, sizeof b, nullptr, false, "json invalide", 0);
  VERIFIER(strcmp(b, "{\"id\":null,\"ok\":false,\"detail\":\"json invalide\",\"ts\":0}") == 0);
  jsonAck(b, sizeof b, "C\"}", false, "id invalide", 0);  // jamais recopié tel quel
  VERIFIER(strncmp(b, "{\"id\":null", 10) == 0);
}

static bool idBrut(const char* brut, const char* attendu) {
  char id[TAILLE_ID];
  bool ok = extraireIdBrut(brut, strlen(brut), id, sizeof id);
  return attendu ? ok && strcmp(id, attendu) == 0 : !ok && id[0] == '\0';
}

// Doublons QoS 1 : même id + même contenu dans les 30 s. Un moteur redémarré renumérote à C1.
static void testDoublons() {
  const char* c1 = "{\"id\":\"C1\",\"type\":\"action\",\"zone\":\"Z2\",\"actions\":[\"sirene\"],\"ts\":1765480003}";
  const char* c1bis = "{\"id\":\"C1\",\"type\":\"action\",\"zone\":\"Z1\",\"actions\":[\"servo\"],\"ts\":1765490000}";
  uint32_t e1 = empreinte(c1, strlen(c1)), e1bis = empreinte(c1bis, strlen(c1bis));
  VERIFIER(e1 != e1bis);
  VERIFIER(empreinte("", 0) == 2166136261u);
  VERIFIER(empreinte("a", 1) == 0xe40c292cu);  // valeur de référence FNV-1a
  MemoireCommandes m;
  VERIFIER(m.doublon("C1", e1, 1000) == nullptr);
  m.retenir("C1", e1, 1000, true, "execute");
  const CommandeTraitee* d = m.doublon("C1", e1, 5000);  // redélivrance QoS 1
  VERIFIER(d && d->ok && strcmp(d->detail, "execute") == 0);
  VERIFIER(m.doublon("C1", e1bis, 5000) == nullptr);     // moteur redémarré : nouvelle commande
  VERIFIER(m.doublon("C1", e1, 1000 + DOUBLON_FENETRE_MS) == nullptr);  // trop ancien
  VERIFIER(m.doublon("C2", e1, 5000) == nullptr);
  // Passage de millis() par zéro (49 jours) : la différence non signée reste juste.
  MemoireCommandes r;
  r.retenir("C9", e1, 0xFFFFFF00UL, false, "zone inconnue");
  VERIFIER(r.doublon("C9", e1, 0x100UL) != nullptr);
  // Mémoire circulaire de 8 : la 9e commande remplace la plus ancienne.
  MemoireCommandes p;
  char id[8];
  for (int i = 1; i <= MemoireCommandes::TAILLE + 1; i++) {
    snprintf(id, sizeof id, "C%d", i);
    p.retenir(id, (uint32_t)i, 0, true, "execute");
  }
  VERIFIER(p.doublon("C1", 1u, 10) == nullptr);
  for (int i = 2; i <= MemoireCommandes::TAILLE + 1; i++) {
    snprintf(id, sizeof id, "C%d", i);
    VERIFIER(p.doublon(id, (uint32_t)i, 10) != nullptr);
  }
}

// Identifiant récupéré dans un JSON illisible (test T6 « JSON malformé »).
static void testIdBrut() {
  VERIFIER(idBrut("{\"id\": \"C9001\", \"type\": \"action\", ", "C9001"));  // cas de commandes_test.py
  VERIFIER(idBrut("{\"id\":\"C1\"", "C1"));
  VERIFIER(idBrut("{ \"id\" :\n \"C123456789\" , }", "C123456789"));
  VERIFIER(idBrut("{\"zone\":\"Z2\",\"id\":\"C7\",,}", "C7"));
  VERIFIER(idBrut("{\"pid\":\"C5\",\"id\":\"C6\"", "C6"));             // clé exacte seulement
  VERIFIER(idBrut("{\"id\":\"C1234567890\"", nullptr));                 // 10 chiffres
  VERIFIER(idBrut("{\"id\":\"C\"", nullptr));
  VERIFIER(idBrut("{\"id\":\"c12\"", nullptr));
  VERIFIER(idBrut("{\"id\":\"C12", nullptr));                           // guillemet fermant absent
  VERIFIER(idBrut("{\"id\":\"C1\\\"}\"", nullptr));                     // pas d'injection
  VERIFIER(idBrut("{\"id\":12}", nullptr));
  VERIFIER(idBrut("", nullptr));
  VERIFIER(idBrut("\"id\"", nullptr));
  // Tronqué n'importe où : jamais de lecture hors du tampon, jamais d'id partiel.
  const char* complet = "{\"id\": \"C9001\", \"type\"";
  for (size_t n = 0; n <= strlen(complet); n++) {
    char id[TAILLE_ID];
    bool ok = extraireIdBrut(complet, n, id, sizeof id);
    VERIFIER(ok == (n >= 14));
    if (ok) VERIFIER(strcmp(id, "C9001") == 0);
  }
  char petit[4];
  VERIFIER(!extraireIdBrut("{\"id\":\"C9001\"", 13, petit, sizeof petit));  // ne tient pas
}

// Bruit de mesure : ±0,01, toujours dans [0, 1], et le score reste cohérent pour le moteur.
static void testBruit() {
  VERIFIER(ajouterBruit(0.5f, 0) == 0.5f);
  VERIFIER(ajouterBruit(0.5f, 1) == 0.51f);
  VERIFIER(ajouterBruit(0.5f, -1) == 0.49f);
  VERIFIER(ajouterBruit(0.5f, 5) == 0.51f);    // pas borné à ±1
  VERIFIER(ajouterBruit(1.0f, 1) == 1.0f);     // près des bornes : centré sur 0,99 ou 0,01
  VERIFIER(ajouterBruit(1.0f, 0) == 0.99f);
  VERIFIER(ajouterBruit(1.0f, -1) == 0.98f);
  VERIFIER(ajouterBruit(0.0f, -1) == 0.0f);
  VERIFIER(ajouterBruit(0.0f, 0) == 0.01f);
  VERIFIER(ajouterBruit(0.0f, 1) == 0.02f);
  float pire = 0;
  for (int s = 0; s <= 4095; s += 5)
    for (int p = -1; p <= 1; p++) {
      float v = normaliserAdc(s), b = ajouterBruit(v, p);
      VERIFIER(b >= 0.0f && b <= 1.0f);
      VERIFIER(fabsf(b - v) <= 0.0201f);  // ±0,01 autour d'un centre à 0,01 au plus de la mesure
      // Trois pas, trois valeurs différentes, partout (bornes comprises) : rien ne reste figé.
      if (p == 0) VERIFIER(ajouterBruit(v, -1) != b && ajouterBruit(v, 1) != b && ajouterBruit(v, -1) != ajouterBruit(v, 1));
      float rf = ajouterBruit(normaliserAdc(4095 - s), -p), score = calculerScore(b, rf);
      float ecart = fabsf(score - (0.5f * b + 0.5f * rf));
      if (ecart > pire) pire = ecart;
    }
  VERIFIER(pire <= 0.0051f);
}

// Une ligne JSON par message, préfixée du genre attendu, pour verifier_contrat.py.
static void emettreMessages() {
  char b[200];
  for (int s = 0; s <= 4095; s += 455)
    for (int r = 0; r <= 4095; r += 585) {
      for (int z = 0; z < NB_ZONES; z++) {
        float son = normaliserAdc(s), rf = normaliserAdc(r), score = calculerScore(son, rf);
        jsonTelemetrie(b, sizeof b, ZONES[z], son, rf, score, niveauDe(score, 0.4f, 0.7f), 1765480000UL);
        printf("telemetry %s\n", b);
      }
    }
  // Mesures bruitées (±0,01), y compris aux bornes
  for (int s = 0; s <= 4095; s += 819)
    for (int p = -1; p <= 1; p++) {
      float son = ajouterBruit(normaliserAdc(s), p), rf = ajouterBruit(normaliserAdc(4095 - s), -p);
      float score = calculerScore(son, rf);
      jsonTelemetrie(b, sizeof b, "Z2", son, rf, score, niveauDe(score, 0.4f, 0.7f), 1765480000UL);
      printf("telemetry %s\n", b);
    }
  for (int r = 0; r < NB_RID; r++)
    for (int z = 0; z < NB_ZONES; z++) {
      jsonRid(b, sizeof b, RID_BOUTON[r], ZONES[z], 1765480001UL);
      printf("rid %s\n", b);
    }
  jsonStatut(b, sizeof b, true);
  printf("status %s\n", b);
  jsonStatut(b, sizeof b, false);
  printf("status %s\n", b);
  jsonAck(b, sizeof b, "C1", true, "execute", 1765480003UL);
  printf("ack %s\n", b);
  jsonAck(b, sizeof b, "C42", false, "zone inconnue", 1765480003UL);
  printf("ack %s\n", b);
  {  // T6 « JSON malformé » : l'ack garde l'identifiant récupéré dans le texte brut
    const char* brut = "{\"id\": \"C9001\", \"type\": \"action\", ";
    char id[TAILLE_ID];
    if (extraireIdBrut(brut, strlen(brut), id, sizeof id)) {
      jsonAck(b, sizeof b, id, false, "json invalide", 0);
      printf("ack %s\n", b);
    }
  }
  // Messages de test T7 (commandes série) : le moteur DOIT les rejeter
  jsonTelemetrie(b, sizeof b, "Z2", 1.0f, 1.0f, 1.2f, ROUGE, 0);
  printf("rejet %s\n", b);
  jsonTelemetrie(b, sizeof b, "Z2", 0.1f, 0.1f, 0.9f, ROUGE, 0);
  printf("rejet %s\n", b);
}

int main(int argc, char** argv) {
  if (argc > 1 && strcmp(argv[1], "--messages") == 0) {
    emettreMessages();
    return 0;
  }
  testScore();
  testBruit();
  testNiveaux();
  testConfirmation();
  testZoneRid();
  testCommandes();
  testMessages();
  testIdBrut();
  testDoublons();
  printf("%d/%d vérifications réussies\n", total - echecs, total);
  return echecs ? 1 : 0;
}
