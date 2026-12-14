"""Faux ESP32 pour tester le moteur sans Wokwi (outil de P3).

Il se comporte comme le firmware décrit dans docs/contrat_mqtt.md : il publie la
télémétrie, le Remote ID et le statut (avec LWT), reçoit les commandes sur
`portguard/esp01/cmd` et répond par un `ack`. Il sert à prouver le scénario de la règle
d'or avant que le firmware d'Omar soit prêt, et à produire des preuves pour tests/preuves/.

Identifiants : MQTT_USER_ESP01 et MQTT_PASS_ESP01 dans le .env (à créer sur EMQX Cloud, voir
docs/emqx.md). Pour un broker local sans TLS : MQTT_TLS=0.

Comme un vrai capteur, les valeurs bougent un peu (± 0,01) : sinon le moteur les rejette
au bout de 60 s comme « capteur figé ».

Exemples (depuis la racine du dépôt) :
  python engine/outils/faux_esp32.py --scenario intrus_z2
  python engine/outils/faux_esp32.py --scenario intrus_z2 --sans-ack      # teste l'échec après 3 s
  python engine/outils/faux_esp32.py --scenario intrus_z4 --refuser       # ack ok=false
  python engine/outils/faux_esp32.py --scenario ami_z1 --retard-rid 1     # constat n° 1 : pas de sirène
  python engine/outils/faux_esp32.py --scenario intrus_z2 --puis calme --apres 20   # constat n° 5 : stop à la clôture
"""
from __future__ import annotations

import argparse
import json
import os
import random
import threading
import time
from pathlib import Path

import paho.mqtt.client as mqtt
from dotenv import load_dotenv

# scénario -> (télémétrie par zone {zone: (son, rf)}, Remote ID par zone {zone: rid})
SCENARIOS = {
    "calme": ({"Z2": (0.1, 0.1)}, {}),
    "intrus_z2": ({"Z2": (0.8, 0.64)}, {}),
    "intrus_z1": ({"Z1": (0.6, 0.6)}, {}),
    "intrus_z4": ({"Z4": (0.8, 0.8)}, {}),
    "suspect_z2": ({"Z2": (0.9, 0.1)}, {}),
    "ami_z2": ({"Z2": (0.7, 0.7)}, {"Z2": "D6"}),
    "ami_z1": ({"Z1": (0.7, 0.7)}, {"Z1": "D1"}),
    "violation_z1": ({"Z1": (0.8, 0.8)}, {"Z1": "D6"}),
}


def niveau(score: float) -> str:
    return "ROUGE" if score >= 0.7 else "ORANGE" if score >= 0.4 else "VERT"


def main() -> None:
    parseur = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parseur.add_argument("--scenario", choices=SCENARIOS, default="intrus_z2")
    parseur.add_argument("--duree", type=float, default=60, help="durée en secondes (défaut 60)")
    parseur.add_argument("--delai-ack", type=float, default=0.3, help="délai avant l'ack, en secondes")
    parseur.add_argument("--sans-ack", action="store_true", help="ne répond jamais aux commandes")
    parseur.add_argument("--refuser", action="store_true", help="répond ok=false (commande refusée)")
    parseur.add_argument("--retard-rid", type=float, default=0, help="le Remote ID part N s après la télémétrie")
    parseur.add_argument("--puis", choices=SCENARIOS, help="scénario joué ensuite (voir --apres)")
    parseur.add_argument("--apres", type=float, default=20, help="bascule vers --puis après N s (défaut 20)")
    args = parseur.parse_args()

    racine = Path(__file__).resolve().parents[2]
    load_dotenv(racine / ".env")
    prefixe = os.getenv("TOPIC_PREFIX", "portguard")
    topic = lambda genre: f"{prefixe}/esp01/{genre}"  # noqa: E731

    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id="faux-esp32", protocol=mqtt.MQTTv311)
    client.username_pw_set(os.getenv("MQTT_USER_ESP01", ""), os.getenv("MQTT_PASS_ESP01", ""))
    if os.getenv("MQTT_TLS", "1") != "0":
        client.tls_set()
    client.will_set(topic("status"), json.dumps({"node": "esp01", "etat": "offline"}), qos=1, retain=True)

    en_attente: list[tuple[float, dict]] = []  # (heure d'envoi de l'ack, charge)
    abonne = threading.Event()

    def sur_connexion(c, userdata, flags, reason_code, properties):
        print("connecté" if not reason_code.is_failure else f"connexion refusée : {reason_code}")
        c.subscribe(topic("cmd"), 1)
        c.publish(topic("status"), json.dumps({"node": "esp01", "etat": "online"}), qos=1, retain=True)

    def sur_message(c, userdata, message):
        if message.topic != topic("cmd"):
            return
        try:
            commande = json.loads(message.payload)
            commande["id"]
        except (ValueError, TypeError, KeyError):
            print(f"  <- commande illisible ignorée : {message.payload[:80]!r}")
            return
        print(f"  <- commande {commande}")
        if args.sans_ack:
            return
        ok = not args.refuser
        detail = "execute" if ok else "zone inconnue"
        en_attente.append((time.time() + args.delai_ack,
                           {"id": commande["id"], "ok": ok, "detail": detail}))

    client.on_connect, client.on_message = sur_connexion, sur_message
    client.on_subscribe = lambda *args: abonne.set()
    client.connect(os.getenv("MQTT_HOST", "localhost"), int(os.getenv("MQTT_PORT", "8883")), keepalive=30)
    client.loop_start()
    if not abonne.wait(10):  # comme le vrai firmware : ne rien publier avant d'écouter les commandes
        print("pas de connexion au broker (identifiants, hôte, TLS ?)")
        client.loop_stop()
        return

    telemetrie, rids = SCENARIOS[args.scenario]
    debut = time.time()
    fin, prochaine_telemetrie, prochain_rid = debut + args.duree, 0.0, debut + args.retard_rid
    bascule = debut + args.apres if args.puis else None
    print(f"scénario {args.scenario} pendant {args.duree:.0f} s (Ctrl+C pour arrêter)")
    try:
        while time.time() < fin:
            maintenant = time.time()
            if bascule and maintenant >= bascule:
                print(f"scénario {args.puis}")
                anciennes = set(telemetrie)
                telemetrie, rids = SCENARIOS[args.puis]
                # les zones de l'ancien scénario redeviennent calmes
                telemetrie = {**{z: (0.1, 0.1) for z in anciennes}, **telemetrie}
                bascule, prochaine_telemetrie = None, 0.0
            if maintenant >= prochaine_telemetrie:  # signal de vie toutes les 10 s (contrat)
                for zone, (son, rf) in telemetrie.items():
                    son, rf = (round(min(1.0, max(0.0, v + random.uniform(-0.01, 0.01))), 2) for v in (son, rf))
                    score = round(0.5 * son + 0.5 * rf, 4)
                    client.publish(topic("telemetry"), json.dumps(
                        {"node": "esp01", "zone": zone, "son": son, "rf": rf, "score": score,
                         "niveau_local": niveau(score), "ts": int(maintenant)}), qos=0)
                prochaine_telemetrie = maintenant + 10
            if maintenant >= prochain_rid:  # le Remote ID reste valable 5 s : on le republie
                for zone, rid in rids.items():
                    client.publish(topic("rid"), json.dumps(
                        {"node": "esp01", "rid": rid, "zone": zone, "ts": int(maintenant)}), qos=1)
                prochain_rid = maintenant + 3
            for envoi, charge in [e for e in en_attente if e[0] <= maintenant]:
                en_attente.remove((envoi, charge))
                client.publish(topic("ack"), json.dumps({**charge, "ts": int(maintenant)}), qos=1)
                print(f"  -> ack {charge}")
            time.sleep(0.05)
    except KeyboardInterrupt:
        pass
    client.publish(topic("status"), json.dumps({"node": "esp01", "etat": "offline"}), qos=1, retain=True).wait_for_publish(2)
    client.loop_stop()
    client.disconnect()


if __name__ == "__main__":
    main()
