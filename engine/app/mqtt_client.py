"""Client MQTT du moteur (P3) : connexion TLS au broker (EMQX Cloud), abonnements, publication.

Contrat : docs/contrat_mqtt.md, section 1. Le moteur ne s'abonne qu'aux topics dont il a
besoin (jamais à `cmd`, qu'il publie lui-même) : principe du moindre privilège.
Les identifiants viennent du .env, jamais du code (docs/backbone.md, sécurité).
"""
from __future__ import annotations

import json
import logging
from typing import Callable

import paho.mqtt.client as mqtt

log = logging.getLogger("portguard.mqtt")

# (genre, QoS) par segment de topic, d'après le tableau du contrat.
ABONNEMENTS = {
    "esp01": [("telemetry", 0), ("rid", 1), ("status", 1), ("ack", 1)],
    "virt": [("telemetry", 0), ("rid", 1), ("status", 1)],
}


class ClientMqtt:
    def __init__(self, hote: str, port: int, utilisateur: str, mot_de_passe: str, prefixe: str,
                 sur_message: Callable[[str, bytes], None], tls: bool = True,
                 client_id: str = "portguard-moteur"):
        self.hote, self.port, self.prefixe = hote, port, prefixe
        self._sur_message = sur_message
        self._client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=client_id,
                                   protocol=mqtt.MQTTv311)
        self._client.username_pw_set(utilisateur, mot_de_passe)
        if tls:
            self._client.tls_set()  # vérifie le certificat du broker et son nom d'hôte
        self._client.reconnect_delay_set(min_delay=1, max_delay=30)
        self._client.on_connect = self._on_connect
        self._client.on_disconnect = self._on_disconnect
        self._client.on_message = self._on_message

    # -- cycle de vie

    def demarrer(self) -> None:
        log.info("connexion MQTT à %s:%s", self.hote, self.port)
        self._client.connect_async(self.hote, self.port, keepalive=30)
        self._client.loop_start()

    def arreter(self) -> None:
        self._client.loop_stop()
        self._client.disconnect()

    @property
    def connecte(self) -> bool:
        return self._client.is_connected()

    # -- callbacks paho (API v2)

    def _on_connect(self, client, userdata, flags, reason_code, properties):
        if reason_code.is_failure:
            log.error("connexion MQTT refusée : %s (identifiants ou droits à vérifier)", reason_code)
            return
        log.info("connecté au broker")
        for segment, genres in ABONNEMENTS.items():
            for genre, qos in genres:
                client.subscribe(f"{self.prefixe}/{segment}/{genre}", qos)

    def _on_disconnect(self, client, userdata, flags, reason_code, properties):
        log.warning("connexion MQTT perdue (%s) : reconnexion automatique", reason_code)

    def _on_message(self, client, userdata, message):
        self._sur_message(message.topic, message.payload)

    # -- publication

    def publier(self, topic: str, charge: dict, qos: int) -> bool:
        """Publie une commande. Retourne False si le broker est injoignable.

        On refuse de mettre une commande en file d'attente : exécutée avec dix secondes
        de retard, une sirène n'aurait plus de sens. L'opérateur voit l'échec et réessaie.
        """
        if not self.connecte:
            return False
        info = self._client.publish(topic, json.dumps(charge, ensure_ascii=False), qos=qos)
        return info.rc == mqtt.MQTT_ERR_SUCCESS
