# PortGuard Twin

**Digital twin de supervision en temps réel et plateforme d'aide à la décision pour la détection passive de drones dans les futurs ports intelligents marocains.**

Projet IoT · 2026-2027


https://github.com/user-attachments/assets/1a3eb1bd-191f-4962-8871-f72f6d4b1825



> Wokwi simule le système de détection passive sur le terrain, le digital twin reproduit en temps réel le port avec ses zones et ses drones, et la plateforme d'aide à la décision indique à l'opérateur l'action concrète à mener, puis l'envoie au terrain.

## Architecture : tout sur site, sauf le broker

```
 Nœuds virtuels Python ─┐
 (zones Z3, Z5)         ▼
 ESP32 (Wokwi) ◀──────▶ EMQX Cloud   ◀──────▶ Moteur FastAPI ◀── WebSocket ──▶ Digital twin web
 capteurs, actionneurs   broker MQTT (TLS)    décision + SQLite                 carte + bouton Exécuter
```

- **Montant** : télémétrie et Remote ID, de l'ESP32 vers le moteur.
- **Descendant** : commande validée par l'opérateur, du moteur vers l'ESP32, puis accusé de réception (`ack`).
- Le moteur sert aussi la page du digital twin : un seul programme à lancer sur le PC de démo.

## Backbone : la source unique de vérité

Avant de coder, chacun lit **[`docs/backbone.md`](docs/backbone.md)**. Il définit, pour toute l'équipe :
- les **5 zones** du port type (énergie, céréales, conteneurs, passagers, PC sûreté), avec leur menace, leur criticité et leur réponse ;
- la **flotte de 7 drones** (1 ou 2 par zone) et leurs droits d'accès ;
- la **table de décision** : calme, ami, violation, suspect, intrus ;
- le cycle de vie des incidents, la validation des données, le journal et le message d'état du twin.

Les valeurs sont dans [`config/port_config.json`](config/port_config.json), les messages dans [`docs/contrat_mqtt.md`](docs/contrat_mqtt.md). La logique est vérifiée par **15 cas de référence** :

```bash
pip install pytest
pytest tests/
```

Règle : aucune valeur métier écrite en dur dans le code, et aucune règle recodée ailleurs que dans le moteur.

## Structure du dépôt

| Dossier | Contenu | Responsable |
|---|---|---|
| `docs/` | Note de cadrage, répartition, contrat MQTT, mise en place du broker EMQX (`emqx.md`), rapport, PPT | P1 (contrat et broker : P3) |
| `config/` | `port_config.json` : zones, flotte, actions, règles | P3 (validé par P2, P3, P4) |
| `firmware/` | Sketch ESP32, `diagram.json` Wokwi, bibliothèques | P2 |
| `engine/` | Moteur de décision FastAPI, base SQLite, faux ESP32 de test (`outils/`) | P3 |
| `twin/` | Page web du digital twin (carte, panneau de décision, journal) | P4 |
| `simulator/` | Nœuds virtuels Python (Z3, drones de Z5) | P4 |
| `tests/` | Cas de référence (pytest), matrice de tests, preuves | P3 (cas), P1 (matrice), P4 (exécution) |

## Démarrage rapide

1. Copier `.env.example` en `.env` et renseigner l'adresse du broker EMQX et les identifiants (fournis en privé, jamais commités).
2. **Firmware** : ouvrir le projet Wokwi (lien dans `firmware/README.md`) et lancer la simulation.
3. **Moteur et twin** :
   ```bash
   cd engine
   pip install -r requirements.txt
   uvicorn app.main:app --reload
   ```
   Puis ouvrir http://localhost:8000.
4. **Nœuds virtuels** : `python simulator/virtual_nodes.py`

## Équipe

| Membre | Rôle |
|---|---|
| P1 · Salma Zirari | Benchmark, conception, bilan, rapport et PPT |
| P2 · Omar Boulahjour | Embarqué : ESP32 et Wokwi |
| P3 · Ziyad Khribach | Moteur de décision, réseau et sécurité |
| P4 · Mohamed Douas | **Coordination du projet**, digital twin, démo et tests de bout en bout |

## Règles de contribution

1. **`main` est protégée.** Une branche par tâche (`feat/firmware-mqtt`, `feat/twin-carte`…), puis une pull request relue par un autre membre.
2. **Fichiers partagés** : `docs/contrat_mqtt.md` et `config/port_config.json` ne changent que par une pull request validée par P2, P3 et P4.
3. **Aucun secret dans Git** : identifiants dans `.env` (Python) et `firmware/secrets.h` (ESP32), tous deux exclus par le `.gitignore`.
4. **Une issue par tâche** de la fiche de répartition, avec une étiquette `P1` à `P4` et `MVP` ou `bonus`.
5. **Règle d'or** : aucun bonus tant que le scénario de bout en bout ne marche pas.

## Avancement du MVP

- [ ] Backbone, `port_config.json` et contrat MQTT figés en v1 (jour 1)
- [x] Les 15 cas de référence passent (`pytest tests/`)
- [ ] L'ESP32 publie la télémétrie et le Remote ID
- [x] Le moteur classe ami / violation / intrus et produit la recommandation
- [ ] Le twin affiche les 5 zones et les drones en temps réel
- [ ] **Jalon d'intégration** : intrus sur Z2 → zone rouge → Exécuter → servo et sirène dans Wokwi → accusé de réception affiché
- [ ] Tests obligatoires passés (voir `tests/matrice_tests.md`)
- [ ] Rapport et PPT envoyés au plus tard 24 h avant la présentation
