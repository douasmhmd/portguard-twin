"""PortGuard Twin — nœuds virtuels (P4 · Mohamed).

Simulent les zones sans capteur Wokwi : Z3 (terminal à conteneurs) et Z5 (PC sûreté
et base des drones), avec leurs drones D3, D4, D6 et D7.
Publient au format de docs/contrat_mqtt.md sur portguard/virt/telemetry, /rid et /status.

Scénarios :
  flotte     : D3 et D4 en mission sur Z3, D6 et D7 au repos sur Z5  -> Z3 et Z5 en BLEU
  intrus_z3  : signal fort sur Z3 sans Remote ID, flotte au repos      -> Z3 ROUGE (intrus)
  suspect_z5 : signal fort sur Z5 sans Remote ID                       -> Z5 ORANGE (suspect)
  calme      : aucun signal, D6 et D7 au repos sur Z5                  -> Z3 VERT, Z5 BLEU

Attention : D4 n'est autorisé sur Z3 que de 06:00 à 22:00 (port_config.json). En dehors
de ce créneau, le scénario « flotte » produit une violation d'accès : c'est voulu.

Lancer depuis la racine du dépôt :
  python simulator/virtual_nodes.py --scenario flotte
  python simulator/virtual_nodes.py --interactif      # changer de scénario en direct pendant la démo

Identifiants dans le .env : MQTT_HOST, MQTT_PORT, MQTT_USER_VIRT, MQTT_PASS_VIRT, TOPIC_PREFIX.
MQTT_TLS=0 seulement pour un broker local de test (jamais avec HiveMQ Cloud).
"""
from __future__ import annotations

import argparse
import json
import os
import random
import sys
import threading
import time
from pathlib import Path

import paho.mqtt.client as mqtt
from dotenv import load_dotenv

NOEUD = "virt01"
ZONES = ("Z3", "Z5")

# Valeurs reprises de config/port_config.json (règles) et docs/contrat_mqtt.md
POIDS_SON, POIDS_RF = 0.5, 0.5
SEUIL_ORANGE, SEUIL_ROUGE = 0.4, 0.7          # seuils locaux du niveau_local
LECTURES_CONFIRMATION = 3
PERIODE_LECTURE_S = 0.2
HEARTBEAT_S = 10
PERIODE_RID_S = 3                              # le Remote ID expire après 5 s côté moteur
BRUIT = 0.03                                   # évite le rejet « capteur figé » du moteur

# scénario -> ({zone: (son, rf)}, {zone: [drones qui diffusent leur Remote ID]})
SCENARIOS = {
    "flotte":     ({"Z3": (0.62, 0.58), "Z5": (0.08, 0.10)}, {"Z3": ["D3", "D4"], "Z5": ["D6", "D7"]}),
    "intrus_z3":  ({"Z3": (0.92, 0.88), "Z5": (0.08, 0.10)}, {"Z5": ["D6", "D7"]}),
    "suspect_z5": ({"Z3": (0.10, 0.08), "Z5": (0.82, 0.78)}, {}),
    "calme":      ({"Z3": (0.10, 0.08), "Z5": (0.08, 0.10)}, {"Z5": ["D6", "D7"]}),
}


def niveau(score: float) -> str:
    return "ROUGE" if score >= SEUIL_ROUGE else "ORANGE" if score >= SEUIL_ORANGE else "VERT"


def mesurer(valeur: float) -> float:
    """Valeur simulée d'un capteur, avec un petit bruit, bornée entre 0 et 1."""
    return round(min(1.0, max(0.0, valeur + random.uniform(-BRUIT, BRUIT))), 2)


class NoeudsVirtuels:
    def __init__(self, client: mqtt.Client, prefixe: str, scenario: str):
        self.client = client
        self.prefixe = prefixe
        self.scenario = scenario
        self.verrou = threading.Lock()
        self.niveau_publie = {z: None for z in ZONES}      # dernier niveau publié par zone
        self.candidat = {z: (None, 0) for z in ZONES}       # (niveau en cours de confirmation, lectures)
        self.prochain_heartbeat = 0.0
        self.prochain_rid = 0.0

    def topic(self, genre: str) -> str:
        return f"{self.prefixe}/virt/{genre}"

    def changer(self, scenario: str) -> None:
        with self.verrou:
            self.scenario = scenario
            self.prochain_rid = 0.0           # nouveaux Remote ID tout de suite
        print(f"-> scénario {scenario}")

    def publier_telemetrie(self, zone: str, son: float, rf: float, score: float, maintenant: float) -> None:
        charge = {"node": NOEUD, "zone": zone, "son": son, "rf": rf, "score": score,
                  "niveau_local": niveau(score), "ts": int(maintenant)}
        self.client.publish(self.topic("telemetry"), json.dumps(charge), qos=0)

    def pas(self) -> None:
        """Une lecture des capteurs simulés : confirmation, publication, Remote ID."""
        maintenant = time.time()
        with self.verrou:
            telemetrie, rids = SCENARIOS[self.scenario]
            heartbeat = maintenant >= self.prochain_heartbeat
            for zone in ZONES:
                son_cible, rf_cible = telemetrie.get(zone, (0.0, 0.0))
                son, rf = mesurer(son_cible), mesurer(rf_cible)
                score = round(POIDS_SON * son + POIDS_RF * rf, 2)
                lu = niveau(score)
                courant, lectures = self.candidat[zone]
                lectures = lectures + 1 if lu == courant else 1
                self.candidat[zone] = (lu, lectures)
                change = lectures >= LECTURES_CONFIRMATION and lu != self.niveau_publie[zone]
                if change or heartbeat:
                    if change:
                        self.niveau_publie[zone] = lu
                    self.publier_telemetrie(zone, son, rf, score, maintenant)
            if heartbeat:
                self.prochain_heartbeat = maintenant + HEARTBEAT_S
            if maintenant >= self.prochain_rid:
                for zone, drones in rids.items():
                    for rid in drones:
                        charge = {"node": NOEUD, "rid": rid, "zone": zone, "ts": int(maintenant)}
                        self.client.publish(self.topic("rid"), json.dumps(charge), qos=1)
                self.prochain_rid = maintenant + PERIODE_RID_S


def lire_commandes(noeuds: NoeudsVirtuels, arret: threading.Event) -> None:
    """Mode interactif : taper un nom de scénario (ou son numéro) pour en changer."""
    noms = list(SCENARIOS)
    print("Scénarios : " + " · ".join(f"{i + 1}={n}" for i, n in enumerate(noms)) + " · q=quitter")
    for ligne in sys.stdin:
        choix = ligne.strip()
        if choix in {"q", "quit", "quitter"}:
            arret.set()
            return
        if choix.isdigit() and 1 <= int(choix) <= len(noms):
            choix = noms[int(choix) - 1]
        if choix in SCENARIOS:
            noeuds.changer(choix)
        elif choix:
            print(f"scénario inconnu : {choix}")


def main() -> None:
    parseur = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parseur.add_argument("--scenario", choices=SCENARIOS, default="flotte")
    parseur.add_argument("--interactif", action="store_true", help="changer de scénario en direct (stdin)")
    parseur.add_argument("--duree", type=float, default=0, help="durée en secondes (0 = jusqu'à Ctrl+C)")
    args = parseur.parse_args()

    racine = Path(__file__).resolve().parents[1]
    load_dotenv(racine / ".env")
    prefixe = os.getenv("TOPIC_PREFIX", "portguard")
    hote = os.getenv("MQTT_HOST", "localhost")

    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=NOEUD, protocol=mqtt.MQTTv311)
    client.username_pw_set(os.getenv("MQTT_USER_VIRT", ""), os.getenv("MQTT_PASS_VIRT", ""))
    if os.getenv("MQTT_TLS", "1") != "0":
        client.tls_set()
    statut = f"{prefixe}/virt/status"
    client.will_set(statut, json.dumps({"node": NOEUD, "etat": "offline"}), qos=1, retain=True)

    connecte = threading.Event()

    def sur_connexion(c, userdata, flags, reason_code, properties):
        if reason_code.is_failure:
            print(f"connexion refusée : {reason_code}")
            return
        c.publish(statut, json.dumps({"node": NOEUD, "etat": "online"}), qos=1, retain=True)
        print(f"connecté à {hote} en tant que {NOEUD}")
        connecte.set()

    def sur_deconnexion(c, userdata, flags, reason_code, properties):
        connecte.clear()
        print(f"déconnecté ({reason_code}) : reconnexion automatique…")

    client.on_connect, client.on_disconnect = sur_connexion, sur_deconnexion
    client.reconnect_delay_set(min_delay=1, max_delay=10)
    client.connect_async(hote, int(os.getenv("MQTT_PORT", "8883")), keepalive=30)
    client.loop_start()
    if not connecte.wait(15):
        print("pas de connexion au broker : vérifier MQTT_HOST, MQTT_PORT, les identifiants et MQTT_TLS")
        client.loop_stop()
        sys.exit(1)

    noeuds = NoeudsVirtuels(client, prefixe, args.scenario)
    arret = threading.Event()
    if args.interactif:
        threading.Thread(target=lire_commandes, args=(noeuds, arret), daemon=True).start()
    print(f"scénario {args.scenario} (Ctrl+C pour arrêter)")
    fin = time.time() + args.duree if args.duree > 0 else float("inf")
    try:
        while not arret.is_set() and time.time() < fin:
            if connecte.is_set():
                noeuds.pas()
            time.sleep(PERIODE_LECTURE_S)
    except KeyboardInterrupt:
        pass
    finally:
        # Arrêt propre : on annonce « offline » nous-mêmes (le LWT ne part que sur une coupure brutale).
        client.publish(statut, json.dumps({"node": NOEUD, "etat": "offline"}), qos=1, retain=True).wait_for_publish(3)
        client.disconnect()
        client.loop_stop()
        print("arrêté")


if __name__ == "__main__":
    main()
