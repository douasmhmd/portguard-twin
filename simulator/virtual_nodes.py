"""PortGuard Twin — nœuds virtuels (P4 · Mohamed).

Simulent les zones sans capteur Wokwi : Z3 (terminal à conteneurs) et Z5 (PC sûreté
et base des drones), avec leurs drones D3, D4, D6 et D7.
Publient au format de docs/contrat_mqtt.md sur portguard/virt/telemetry, /rid et /status.

Scénarios prévus (choisis au lancement) :
  flotte     : D3 et D4 en mission sur Z3, D6 et D7 au repos sur Z5  -> tout en BLEU
  intrus_z3  : score 0,9 sur Z3 sans Remote ID                         -> Z3 ROUGE (intrus)
  suspect_z5 : score 0,8 sur Z5 sans Remote ID                         -> Z5 ORANGE (suspect)

Résultats attendus : docs/backbone.md, section 5, et tests/cas_reference.json.
Lancer : python simulator/virtual_nodes.py --scenario flotte
Identifiants dans le .env : MQTT_USER_VIRT / MQTT_PASS_VIRT.
"""

# TODO P4 : charger le .env, se connecter au broker en TLS (identifiant "virt"), LWT sur portguard/virt/status
# TODO P4 : score = 0,5 x son + 0,5 x rf ; publication quand le niveau change + signal de vie toutes les 10 s
# TODO P4 : republier le Remote ID des drones présents toutes les 3 s (il expire après 5 s)
# TODO P4 : argument --scenario
