"""Tests complémentaires de decider() : preuve qu'aucune valeur métier n'est codée en dur.

Les 15 cas officiels sont dans test_decision.py. Ici, on change la configuration et on
vérifie que la décision suit, ce qui n'est possible que si tout vient de port_config.json.
"""
import copy
import json
from pathlib import Path

import pytest

from app.decision import calculer_risque, dans_creneau, decider, fmt, pire_sortie

RACINE = Path(__file__).resolve().parents[1]
CONFIG = json.loads((RACINE / "config" / "port_config.json").read_text(encoding="utf-8"))


def entree(zone="Z2", score=0.72, rid=None, heure="14:00"):
    return {"zone": zone, "score": score, "rid": rid, "heure": heure}


def test_seuil_intrus_vient_de_la_config():
    config = copy.deepcopy(CONFIG)
    config["regles"]["seuil_intrus"] = 0.7
    assert decider(entree(), CONFIG)["statut"] == "intrus"   # risque 0,65 >= 0,5
    assert decider(entree(), config)["statut"] == "suspect"  # risque 0,65 < 0,7


def test_seuil_detection_vient_de_la_config():
    config = copy.deepcopy(CONFIG)
    config["regles"]["seuil_detection"] = 0.8
    assert decider(entree(score=0.7), CONFIG)["statut"] != "calme"
    assert decider(entree(score=0.7), config)["statut"] == "calme"


def test_criticite_vient_de_la_config():
    config = copy.deepcopy(CONFIG)
    config["zones"]["Z2"]["criticite"] = 0.5
    assert decider(entree(), config)["risque"] == 0.36


def test_droits_d_acces_viennent_de_la_config():
    config = copy.deepcopy(CONFIG)
    config["drones"]["D6"]["zones_autorisees"].append("Z1")
    assert decider(entree("Z1", 0.8, "D6"), CONFIG)["statut"] == "violation"
    assert decider(entree("Z1", 0.8, "D6"), config)["statut"] == "ami"


def test_reponse_de_la_zone_vient_de_la_config():
    config = copy.deepcopy(CONFIG)
    config["zones"]["Z2"]["reponse_intrus"] = ["alerte_pc"]
    assert decider(entree(), config)["actions"] == ["alerte_pc"]


def test_action_interdite_ne_sort_jamais():
    config = copy.deepcopy(CONFIG)
    config["zones"]["Z4"]["reponse_intrus"] = ["servo", "sirene", "led"]
    sortie = decider(entree("Z4", 0.8), config)
    assert "sirene" not in sortie["actions"]


def test_zone_inconnue_leve_une_erreur():
    with pytest.raises(ValueError):
        decider(entree("Z9"), CONFIG)


def test_remote_id_hors_flotte_traite_comme_inconnu_par_prudence():
    assert decider(entree(rid="D42"), CONFIG)["statut"] == "intrus"


def test_decider_est_pure():
    e = entree()
    copie = copy.deepcopy(e)
    avant = copy.deepcopy(CONFIG)
    assert decider(e, CONFIG) == decider(e, CONFIG)
    assert e == copie and CONFIG == avant


@pytest.mark.parametrize("score,crit,attendu", [
    (0.6, 0.95, 0.57),     # 0,5700000000000001 en flottant
    (0.55, 0.9, 0.5),      # 0,495 -> 0,50 : atteint le seuil d'intrus
    (0.72, 0.9, 0.65),
    (None, 0.9, 0.0),
    (0, 0.9, 0.0),
])
def test_arrondi_du_risque(score, crit, attendu):
    assert calculer_risque(score, crit) == attendu


def test_risque_arrondi_avant_comparaison_au_seuil():
    # 0,55 × 0,9 = 0,495 : arrondi à 0,50 avant le test, donc intrus.
    assert decider(entree(score=0.55), CONFIG)["statut"] == "intrus"


@pytest.mark.parametrize("heure,attendu", [
    ("05:59", False), ("06:00", True), ("12:00", True), ("21:59", True), ("22:00", False), ("23:30", False),
])
def test_creneau_de_jour_debut_inclus_fin_exclue(heure, attendu):
    assert dans_creneau(CONFIG["drones"]["D4"], "Z3", heure) is attendu


@pytest.mark.parametrize("heure,attendu", [("21:59", False), ("22:00", True), ("02:00", True), ("05:59", True), ("06:00", False)])
def test_creneau_de_nuit_passe_minuit(heure, attendu):
    drone = {"creneaux": {"Z3": ["22:00", "06:00"]}}
    assert dans_creneau(drone, "Z3", heure) is attendu


def test_pire_sortie_gravite_puis_risque():
    rouge = decider(entree(), CONFIG)
    orange = decider(entree(score=0.5), CONFIG)
    bleu = decider(entree(rid="D6"), CONFIG)
    assert pire_sortie([bleu, orange, rouge]) is rouge
    assert pire_sortie([bleu, orange]) is orange


def test_fmt_a_la_francaise():
    assert [fmt(x) for x in (0.72, 0.9, 0, 1, 0.05)] == ["0,72", "0,9", "0", "1", "0,05"]
