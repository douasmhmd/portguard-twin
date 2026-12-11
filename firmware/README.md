# Firmware ESP32 (P2)

Lien du projet Wokwi : **à compléter**

## Fichiers

| Fichier | Rôle |
|---|---|
| `sketch.ino` | Firmware : à copier dans le projet Wokwi |
| `diagram.json` | Câblage Wokwi : **à ajouter** une fois le schéma réalisé |
| `libraries.txt` | Bibliothèques à déclarer dans Wokwi |
| `secrets.example.h` | Modèle d'identifiants. Le copier en `secrets.h`, qui n'est jamais commité |

## Câblage

| Élément | GPIO |
|---|---|
| Son / RF zone Z1 (terminal GNL) | 34 / 35 |
| Son / RF zone Z2 (silos) | 32 / 33 |
| Son / RF zone Z4 (passagers) | 36 / 39 |
| Boutons Remote ID D1 / D2 / D3 / inconnu | 25 / 26 / 27 / 14 |
| NeoPixel (1 LED par zone) | 16 |
| Buzzer (sirène) | 17 |
| Servo caméra (Z1 0°, Z2 90°, Z4 180°) | 18 |
| Relais projecteur | 19 |
| OLED SSD1306 (SDA / SCL) | 21 / 22 |

Avec le WiFi actif, seules les broches ADC1 (32 à 39) lisent l'analogique. Les potentiomètres sont donc tous sur ces broches.

## À faire

- [ ] Réaliser le schéma dans Wokwi et exporter `diagram.json` ici
- [ ] WiFi `Wokwi-GUEST`, MQTT en TLS (port 8883) avec LWT
- [ ] Lecture des capteurs, score local, hystérésis sur 3 lectures
- [ ] Télémétrie quand le niveau change + signal de vie toutes les 10 s
- [ ] Boutons Remote ID → topic `rid`
- [ ] Commandes : vérification, exécution, `ack`
- [ ] Alarme locale si le broker est injoignable
- [ ] Sauvegarde des seuils et de l'état en NVS (`Preferences`)

## Sécurité

Un projet Wokwi partagé est visible par toute personne qui a le lien. P3 crée donc pour l'ESP32 un identifiant HiveMQ **limité aux topics `portguard/esp01/...`**, à changer à la fin du projet.
