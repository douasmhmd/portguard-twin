"""PortGuard Twin — nœuds virtuels (P4).

Simulent les zones sans capteur Wokwi : Z3 (conteneurs) et Z5 (base des drones du port).
Publient au format de docs/contrat_mqtt.md sur portguard/virt/telemetry et portguard/virt/rid.

Scénarios prévus :
  - D3 au repos sur Z5 (Remote ID D3, score faible)
  - D1 en mission sur Z3 (Remote ID D1, score élevé) -> doit apparaître en bleu (ami)

Lancer : python simulator/virtual_nodes.py (identifiants dans le .env : MQTT_USER_VIRT / MQTT_PASS_VIRT)
"""

# TODO P4 : charger le .env, se connecter au broker en TLS (identifiant "virt")
# TODO P4 : boucle de publication (télémétrie quand le niveau change + signal de vie toutes les 10 s)
# TODO P4 : choix du scénario au lancement (argument en ligne de commande)
