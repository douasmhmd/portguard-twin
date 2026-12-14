# Script de la démo PortGuard Twin (4 minutes)

> Responsable : Mohamed (P4). Rôles pendant la démo : **Omar** au clavier de Wokwi, **Mohamed** au twin et au terminal du simulateur.
> Résultats attendus : `docs/backbone.md`, section 5. Répéter la démo au moins deux fois avant la séance.

## Avant la séance (10 min)

1. Le `.env` contient l'adresse du broker EMQX et les identifiants (fournis en privé par Omar).
2. Terminal 1 : `cd engine` puis `uvicorn app.main:app` → http://localhost:8000 ouvert en plein écran (F11).
3. Terminal 2 : `python simulator/virtual_nodes.py --scenario calme --interactif`.
4. Wokwi lancé par Omar : sur le twin, les deux capteurs sont **En ligne**.
5. Heure de la démo entre 06:00 et 22:00 (créneau de D4), sinon le scénario « flotte » donne une violation.
6. La vidéo de secours est ouverte dans un onglet.

## Déroulé

| Temps | Action | Ce que le jury voit | Message à dire |
|---|---|---|---|
| 0:00 | Rien | Tout est vert, sauf Z5 en bleu (D6 et D7 au repos) | « Voici le port en temps réel : 5 zones, chacune avec son niveau de risque. » |
| 0:15 | Mohamed tape `1` (flotte) | Z3 passe en bleu avec D3 et D4 | « Le port fait voler ses propres drones : le système les reconnaît. » |
| 0:35 | Omar active **B2 (D6)**, puis monte Z2 | Z2 en bleu, « D6 · Drone ami », événement `DRONE_AMI` | « Une patrouille de sûreté sur les silos : autorisée, on journalise. » |
| 1:00 | Omar garde D6 actif, baisse Z2 et monte **Z1** | Z1 en **orange**, violation d'accès, recommandation « alerter le PC + retour à la base » | « Même drone, mais au-dessus du terminal carburant, zone ATEX interdite : c'est une violation. » |
| 1:20 | Mohamed clique **Exécuter** | Commande « actions opérateur » exécutée | « Ici, la réponse est humaine : rappeler le drone. » |
| 1:40 | Omar coupe D6 et baisse Z1, puis monte **Z2 sans Remote ID** | Z2 en **rouge**, icône d'intrus, recommandation justifiée (score, absence de Remote ID, criticité) | « Un drone inconnu au-dessus du terminal céréalier. Au Maroc, environ 60 % des céréales arrivent par un seul port, celui de Casablanca. » |
| 2:00 | Mohamed clique **Exécuter** | Dans Wokwi : servo à 90°, sirène, projecteur. Dans le twin : « Exécutée en … ms » | « La boucle est fermée : détection, décision, action, confirmation. » |
| 2:40 | Omar baisse Z2 et monte **Z4** | Z4 en rouge, recommandation **sans sirène** | « Même menace, réponse différente : pas de sirène au milieu des passagers. » |
| 3:10 | Mohamed tape `2` (intrus_z3) | Z3 en rouge, recommandation « suspendre le levage » | « Les zones virtuelles complètent la couverture du port. » |
| 3:40 | Conclusion | Indicateurs : zones en alerte, délai moyen | « Un PC sûreté local, abordable, qui transforme une détection en décision adaptée à chaque zone. » |

**Ordre important (constat n° 2 de `tests/constats_integration.md`)** : Omar active le Remote ID **avant** de monter les potentiomètres d'une zone, et le laisse actif tant que le drone est présent. Sinon le drone apparaît un instant comme intrus.

## Plans de secours

| Problème | Solution |
|---|---|
| Wokwi ne démarre pas ou internet tombe | `python engine/outils/faux_esp32.py --scenario intrus_z2` remplace l'ESP32 (broker local possible avec `MQTT_TLS=0`) |
| Le moteur ou le twin plante | Relancer `uvicorn` : le twin se reconnecte tout seul en quelques secondes |
| Tout est bloqué | Passer la vidéo de secours (2 à 3 min, Wokwi et twin côte à côte) |
| Le jury veut voir l'interface sans réseau | http://localhost:8000/?exemple=1 affiche un état d'exemple |

## Preuves à capturer pendant la répétition

Les captures horodatées vont dans `tests/preuves/` (noms `T<n>_<description>.png`), puis Salma les reporte dans la matrice de tests.
- T1 : la zone Z2 rouge, puis « Exécutée en … ms », plus Wokwi au même instant.
- T2, T3 : D6 ami sur Z2, puis en violation sur Z1.
- T5 : la recommandation de Z4 sans sirène.
