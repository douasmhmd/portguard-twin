"""Vérification de port_config.json au démarrage du moteur."""
import copy
import json
from pathlib import Path

import pytest

from app.configuration import ConfigInvalide, charger_config, verifier_config

RACINE = Path(__file__).resolve().parents[1]
CONFIG = json.loads((RACINE / "config" / "port_config.json").read_text(encoding="utf-8"))


def test_la_config_du_depot_est_valide():
    assert charger_config(RACINE / "config" / "port_config.json")["version"]


@pytest.mark.parametrize("modification,motif", [
    (lambda c: c["zones"]["Z2"]["reponse_intrus"].append("laser"), "action inconnue laser"),
    (lambda c: c["reponse_violation"].append("alarme"), "reponse_violation"),
    (lambda c: c["zones"]["Z2"].update(criticite=1.5), "criticité hors de"),
    (lambda c: c["zones"]["Z2"].update(mode="manuel"), "mode inconnu"),
    (lambda c: c["drones"]["D1"]["zones_autorisees"].append("Z9"), "zone autorisée inconnue"),
    (lambda c: c["regles"].pop("seuil_intrus"), "seuil_intrus"),
    (lambda c: c.pop("drones"), "clé manquante"),
])
def test_config_incoherente_refusee(modification, motif):
    config = copy.deepcopy(CONFIG)
    modification(config)
    with pytest.raises(ConfigInvalide, match=motif):
        verifier_config(config)
