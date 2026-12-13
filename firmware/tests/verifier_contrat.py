"""Passe les messages produits par le firmware au validateur du moteur (P2).

Les messages sont générés par le vrai code du firmware (firmware/logique.h), puis vérifiés
avec engine/app/validation.py et config/port_config.json : si le moteur les accepte ici,
il les acceptera venant de l'ESP32. Les messages marqués « rejet » (tests T7) doivent au
contraire être refusés.

  g++ -std=c++11 -o test_logique firmware/tests/test_logique.cpp
  ./test_logique --messages | python firmware/tests/verifier_contrat.py
"""
from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

RACINE = Path(__file__).resolve().parents[2]


def charger_validation():
    # Import direct du fichier : n'importe ni FastAPI ni paho-mqtt.
    spec = importlib.util.spec_from_file_location("validation", RACINE / "engine" / "app" / "validation.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def main() -> int:
    v = charger_validation()
    config = json.loads((RACINE / "config" / "port_config.json").read_text(encoding="utf-8"))
    acceptes, rejetes_attendus, erreurs = 0, 0, []
    for ligne in sys.stdin:
        ligne = ligne.strip()
        if not ligne:
            continue
        genre, charge = ligne.split(" ", 1)
        if len(charge.encode()) > 2048:
            erreurs.append(f"message de plus de 2 Ko : {charge[:60]}")
            continue
        msg = json.loads(charge)
        try:
            if genre in ("telemetry", "rejet"):
                v.valider_telemetrie(msg, "esp01", config)
            elif genre == "rid":
                v.valider_rid(msg, "esp01", config)
            elif genre == "status":
                v.valider_statut(msg, "esp01")
            elif genre == "ack":
                v.valider_ack(msg)
            else:
                erreurs.append(f"genre inconnu : {genre}")
                continue
        except v.Rejet as rejet:
            if genre == "rejet":
                rejetes_attendus += 1
            else:
                erreurs.append(f"{genre} rejeté par le moteur ({rejet.raison}) : {charge}")
            continue
        if genre == "rejet":
            erreurs.append(f"message de test accepté alors qu'il devait être rejeté : {charge}")
        else:
            acceptes += 1
    for e in erreurs:
        print("ÉCHEC", e)
    print(f"{acceptes} messages acceptés par le moteur, {rejetes_attendus} rejets attendus, {len(erreurs)} erreurs")
    return 1 if erreurs or acceptes == 0 else 0


if __name__ == "__main__":
    sys.exit(main())
