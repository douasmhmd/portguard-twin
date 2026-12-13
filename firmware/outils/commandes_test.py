"""Envoie à l'ESP32 des commandes invalides puis valides, et affiche ses accusés (test T6, P2).

Le moteur n'envoie jamais de commande invalide : cet outil joue son rôle pour prouver que
le firmware rejette ce que la section 8 du backbone interdit (ack avec ok=false).
Il publie sur portguard/esp01/cmd, donc il utilise l'identifiant du moteur
(MQTT_USER_ENGINE / MQTT_PASS_ENGINE dans le .env, voir docs/hivemq.md).

L'âge des commandes n'est vérifié qu'une fois l'heure NTP reçue par l'ESP32 (quelques secondes
après la connexion WiFi) : le cas « commande en retard » échoue si on lance l'outil trop tôt.

Depuis la racine du dépôt, ESP32 (Wokwi) en marche :
  python firmware/outils/commandes_test.py
"""
from __future__ import annotations

import json
import os
import time
from pathlib import Path

import paho.mqtt.client as mqtt
from dotenv import load_dotenv

# (description, charge, ok attendu). Une charge dict reçoit "ts" = heure d'envoi + décalage
# (4e élément, en s) : le firmware refuse une commande de plus de 10 s (demande de P3).
CAS = [
    ("JSON malformé", '{"id": "C9001", "type": "action", ', False),
    ("type inconnu", {"id": "C9002", "type": "reboot"}, False),
    ("zone inconnue", {"id": "C9003", "type": "action", "zone": "Z3", "actions": ["servo"]}, False),
    ("action non autorisée", {"id": "C9004", "type": "action", "zone": "Z2", "actions": ["alerte_pc"]}, False),
    ("seuil hors de [0, 1]", {"id": "C9005", "type": "config", "seuil_orange": 0.4, "seuil_rouge": 1.5}, False),
    ("seuil_orange >= seuil_rouge", {"id": "C9006", "type": "config", "seuil_orange": 0.8, "seuil_rouge": 0.7}, False),
    ("sirène en Z4", {"id": "C9007", "type": "action", "zone": "Z4", "actions": ["sirene"]}, False),
    ("commande en retard (ts il y a 60 s)", {"id": "C9011", "type": "action", "zone": "Z2", "actions": ["sirene"]}, False, -60),
    ("valide : servo vers Z2", {"id": "C9008", "type": "action", "zone": "Z2", "actions": ["servo"]}, True),
    ("valide : stop", {"id": "C9009", "type": "action", "zone": "Z2", "actions": ["stop"]}, True),
    ("valide : seuils par défaut", {"id": "C9010", "type": "config", "seuil_orange": 0.4, "seuil_rouge": 0.7}, True),
]


def charge_brute(cas: tuple) -> str:
    charge = cas[1]
    if isinstance(charge, str):
        return charge
    decalage = cas[3] if len(cas) > 3 else 0
    return json.dumps({**charge, "ts": int(time.time()) + decalage})


def main() -> None:
    racine = Path(__file__).resolve().parents[2]
    load_dotenv(racine / ".env")
    prefixe = os.getenv("TOPIC_PREFIX", "portguard")
    acks: list[dict] = []

    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id="test-commandes-p2", protocol=mqtt.MQTTv311)
    client.username_pw_set(os.getenv("MQTT_USER_ENGINE", ""), os.getenv("MQTT_PASS_ENGINE", ""))
    if os.getenv("MQTT_TLS", "1") != "0":
        client.tls_set()
    client.on_connect = lambda c, u, f, rc, p: c.subscribe(f"{prefixe}/esp01/ack", 1)
    client.on_message = lambda c, u, m: acks.append(json.loads(m.payload))
    client.connect(os.getenv("MQTT_HOST", "localhost"), int(os.getenv("MQTT_PORT", "8883")), keepalive=30)
    client.loop_start()
    time.sleep(2)

    reussis = 0
    for cas in CAS:
        description, ok_attendu = cas[0], cas[2]
        acks.clear()
        client.publish(f"{prefixe}/esp01/cmd", charge_brute(cas), qos=1)
        fin = time.time() + 3  # délai d'ack du contrat
        while not acks and time.time() < fin:
            time.sleep(0.05)
        if not acks:
            print(f"ÉCHEC  {description} : aucun ack en 3 s")
            continue
        ack = acks[0]
        bon = ack.get("ok") is ok_attendu
        reussis += bon
        print(f"{'OK   ' if bon else 'ÉCHEC'}  {description} : {json.dumps(ack, ensure_ascii=False)}")
    client.loop_stop()
    client.disconnect()
    print(f"{reussis}/{len(CAS)} réponses conformes")


if __name__ == "__main__":
    main()
