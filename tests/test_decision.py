"""Cas de référence de la table de décision (docs/backbone.md, section 5).

Lancer depuis la racine du dépôt : pytest tests/
Au départ, les 15 tests échouent : c'est normal, decider() n'est pas encore codée.
Le moteur est conforme quand les 15 passent.
"""
import json
import sys
from pathlib import Path

import pytest

RACINE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(RACINE / "engine"))

from app.decision import decider  # noqa: E402

CONFIG = json.loads((RACINE / "config" / "port_config.json").read_text(encoding="utf-8"))
CAS = json.loads((RACINE / "tests" / "cas_reference.json").read_text(encoding="utf-8"))


@pytest.mark.parametrize("cas", CAS, ids=[c["id"] for c in CAS])
def test_cas_reference(cas):
    sortie = decider(cas["entree"], CONFIG)
    attendu = cas["attendu"]

    assert sortie["statut"] == attendu["statut"], cas["description"]
    assert sortie["couleur"] == attendu["couleur"], cas["description"]
    assert sortie["risque"] == pytest.approx(attendu["risque"], abs=0.01), cas["description"]
    assert set(sortie["actions"]) == set(attendu["actions"]), cas["description"]
    assert sortie["mode"] == attendu["mode"], cas["description"]
    assert sortie["justification"], "la justification ne doit pas être vide"

    interdites = set(CONFIG["zones"][cas["entree"]["zone"]]["actions_interdites"])
    assert not set(sortie["actions"]) & interdites, "action interdite dans cette zone"
