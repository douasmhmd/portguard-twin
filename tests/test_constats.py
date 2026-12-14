"""Tests des corrections des constats d'intégration (tests/constats_integration.md).

Un bloc par constat. Même banc que tests/test_moteur.py : faux broker, fausse horloge,
SQLite en mémoire. Lancer depuis la racine du dépôt : pytest tests/
"""
import pytest

from test_moteur import CONFIG, Banc

GRACE = CONFIG["regles"]["delai_grace_auto_s"]
PERIME = CONFIG["regles"]["hors_ligne_apres_s"]


@pytest.fixture
def banc():
    return Banc()


def commandes(banc):
    return [charge for topic, charge, _ in banc.publies if topic.endswith("/cmd")]


def cycle(banc, secondes, pas=0.5):
    """Fait tourner le temporisateur comme main.py (deux fois par seconde)."""
    for _ in range(int(secondes / pas)):
        banc.horloge.avancer(pas)
        banc.moteur.tick()


# ---------------------------------------------------------------- n° 1 : délai de grâce de Z1

def test_c1_drone_ami_d1_sur_z1_pas_de_fausse_alarme(banc):
    banc.telemetrie("Z1", 0.7, 0.7)  # la télémétrie arrive avant le Remote ID
    assert banc.etat()["zones"]["Z1"]["statut"] == "intrus"
    cycle(banc, 1.0)
    banc.rid("Z1", "D1")             # Remote ID du drone des réservoirs, autorisé en Z1
    cycle(banc, GRACE + 1)
    banc.rid("Z1", "D1")
    assert banc.etat()["zones"]["Z1"]["statut"] == "ami"
    assert commandes(banc) == []     # aucune sirène
    assert banc.etat()["recommandations"] == []


def test_c1_vrai_intrus_reponse_apres_le_delai(banc):
    banc.telemetrie("Z1", 0.7, 0.7)
    cycle(banc, GRACE - 0.5)
    assert commandes(banc) == []
    cycle(banc, 1.0)
    assert [c["actions"] for c in commandes(banc)] == [["servo", "sirene", "projecteur"]]
    recommandation = [e for e in banc.journal.derniers_evenements() if e["type"] == "RECOMMANDATION"][0]
    assert "réponse automatique dans" in recommandation["texte"]


def test_c1_remote_id_unknown_reponse_immediate(banc):
    banc.rid("Z1", "UNKNOWN")        # drone qui s'annonce inconnu : intrus confirmé
    banc.telemetrie("Z1", 0.7, 0.7)
    assert len(commandes(banc)) == 1


def test_c1_violation_d6_sur_z1_pas_de_reponse_automatique(banc):
    banc.telemetrie("Z1", 0.8, 0.8)
    banc.rid("Z1", "D6")             # patrouille interdite en Z1 (zone ATEX)
    cycle(banc, GRACE + 1)
    banc.rid("Z1", "D6")
    assert banc.etat()["zones"]["Z1"]["statut"] == "violation"
    assert commandes(banc) == []     # violation : validation par l'opérateur


def test_c1_clic_pendant_le_delai_une_seule_commande(banc):
    banc.telemetrie("Z1", 0.7, 0.7)
    assert banc.moteur.executer("R1") is True
    cycle(banc, GRACE + 1)
    assert len(commandes(banc)) == 1


def test_c1_capteur_hors_ligne_pendant_le_delai_rien_ne_part(banc):
    banc.telemetrie("Z1", 0.7, 0.7)
    banc.envoyer("status", {"node": "esp01", "etat": "offline"})
    cycle(banc, GRACE + 1)
    assert commandes(banc) == []
    banc.envoyer("status", {"node": "esp01", "etat": "online"})  # retour : le délai repart
    cycle(banc, GRACE - 0.5)
    assert commandes(banc) == []
    cycle(banc, 1.0)
    assert len(commandes(banc)) == 1


def test_c1_delai_dans_la_config():
    assert isinstance(GRACE, (int, float)) and GRACE > 0


# ---------------------------------------------------------------- n° 3 : mesure périmée

def test_c3_zone_sans_telemetrie_perd_sa_mesure(banc):
    banc.telemetrie("Z2", 0.8, 0.64)
    assert banc.etat()["zones"]["Z2"]["couleur"] == "ROUGE"
    for _ in range(int(PERIME / 10) + 1):  # le noeud reste en ligne grâce à Z1, mais Z2 se tait
        banc.horloge.avancer(10)
        banc.telemetrie("Z1", 0.1 + 0.01 * _, 0.1)
        banc.moteur.tick()
    etat = banc.etat()
    assert etat["noeuds"]["esp01"] == "online"
    assert etat["zones"]["Z2"]["couleur"] == "VERT" and "Z2" not in etat["mesures"]
    assert "INCIDENT_CLOS" in banc.types()


def test_c3_signal_de_vie_garde_la_mesure(banc):
    for i in range(6):                   # signal de vie toutes les 10 s pendant 60 s
        banc.telemetrie("Z2", 0.8, 0.64 + 0.01 * (i % 2))
        banc.horloge.avancer(10)
        banc.moteur.tick()
    assert banc.etat()["zones"]["Z2"]["couleur"] == "ROUGE"


# ---------------------------------------------------------------- n° 4 : zone de la commande

def test_c4_led_de_z4_reste_en_z4_meme_si_z1_est_plus_risquee(banc):
    banc.rid("Z1", "UNKNOWN")
    banc.telemetrie("Z1", 0.9, 0.9)      # Z1 : risque 0,86, réponse automatique immédiate
    banc.telemetrie("Z4", 0.8, 0.8)      # Z4 : risque 0,64
    reco_z4 = [r for r in banc.etat()["recommandations"] if r["zone"] == "Z4"][0]
    banc.moteur.executer(reco_z4["id"])
    derniere = commandes(banc)[-1]
    assert derniere["zone"] == "Z4" and derniere["actions"] == ["servo", "led"]


# ---------------------------------------------------------------- n° 5 : arrêt de la dissuasion

def declencher_sirene_z2(banc):
    banc.telemetrie("Z2", 0.8, 0.64)
    banc.moteur.executer("R1")
    banc.ack("C1")
    assert banc.etat()["dissuasion"] == ["Z2"]


def test_c5_operateur_arrete_la_sirene(banc):
    declencher_sirene_z2(banc)
    assert banc.moteur.on_message_twin({"type": "arreter", "zone": "Z2"}) is True
    stop = commandes(banc)[-1]
    assert stop == {"id": "C2", "type": "action", "zone": "Z2", "actions": ["stop"], "ts": stop["ts"]}
    assert banc.etat()["commandes"][-1] == {"id": "C2", "recommandation": None, "statut": "envoyee",
                                           "delai_ms": None}
    assert banc.etat()["dissuasion"] == ["Z2"]   # tant que l'ESP32 n'a pas confirmé
    banc.horloge.avancer(0.3)
    banc.ack("C2")
    assert banc.etat()["dissuasion"] == []
    assert banc.etat()["commandes"][-1]["statut"] == "executee"


def test_c5_double_clic_un_seul_arret(banc):
    declencher_sirene_z2(banc)
    assert banc.moteur.arreter("Z2") is True
    assert banc.moteur.arreter("Z2") is False
    assert [c["actions"] for c in commandes(banc)].count(["stop"]) == 1


def test_c5_arret_echoue_bouton_conserve(banc):
    declencher_sirene_z2(banc)
    banc.moteur.arreter("Z2")
    cycle(banc, CONFIG["regles"]["ack_timeout_s"] + 0.5)
    assert banc.etat()["commandes"][-1]["statut"] == "echec"
    assert banc.etat()["dissuasion"] == ["Z2"]
    assert banc.moteur.arreter("Z2") is True     # nouvel essai possible


def test_c5_stop_automatique_a_la_cloture(banc):
    declencher_sirene_z2(banc)
    banc.telemetrie("Z2", 0.1, 0.1)              # le drone est parti
    stop = commandes(banc)[-1]
    assert stop["actions"] == ["stop"] and stop["zone"] == "Z2"
    cloture = [e for e in banc.journal.derniers_evenements() if e["type"] == "COMMANDE_ENVOYEE"][-1]
    assert "clôture de I1" in cloture["texte"]
    banc.ack(stop["id"])
    assert banc.etat()["dissuasion"] == []


def test_c5_pas_de_stop_si_une_autre_zone_a_encore_sa_sirene(banc):
    declencher_sirene_z2(banc)
    banc.rid("Z1", "UNKNOWN")
    banc.telemetrie("Z1", 0.9, 0.9)              # Z1 : réponse automatique, sirène
    banc.ack("C2")
    assert banc.etat()["dissuasion"] == ["Z1", "Z2"]
    banc.telemetrie("Z2", 0.1, 0.1)              # Z2 se calme, mais Z1 a toujours besoin de la sirène
    assert ["stop"] not in [c["actions"] for c in commandes(banc)]
    assert banc.etat()["dissuasion"] == ["Z1"]


def test_c5_pas_de_stop_si_aucune_dissuasion(banc):
    banc.telemetrie("Z4", 0.8, 0.8)              # Z4 : servo et LED, jamais de sirène
    banc.moteur.executer("R1")
    banc.ack("C1")
    assert banc.etat()["dissuasion"] == []
    banc.telemetrie("Z4", 0.1, 0.1)
    assert ["stop"] not in [c["actions"] for c in commandes(banc)]


@pytest.mark.parametrize("message,motif", [
    ({"type": "arreter", "zone": "Z3"}, "aucune dissuasion physique"),  # zone des noeuds virtuels
    ({"type": "arreter", "zone": "Z9"}, "zone invalide"),
    ({"type": "arreter"}, "zone invalide"),
    ({"type": "arreter", "zone": ["Z2"]}, "zone invalide"),
])
def test_c5_arret_refuse(banc, message, motif):
    banc.telemetrie("Z2", 0.1, 0.1)
    assert banc.moteur.on_message_twin(message) is False
    assert commandes(banc) == [] and motif in banc.rejets()[0]["texte"]


def test_c5_arret_refuse_si_esp32_hors_ligne(banc):
    declencher_sirene_z2(banc)
    banc.envoyer("status", {"node": "esp01", "etat": "offline"})
    assert banc.moteur.arreter("Z2") is False
    assert "hors ligne" in banc.rejets()[0]["texte"]


# ---------------------------------------------------------------- n° 6 : « < » dans le journal

def test_c6_justification_du_suspect_lisible_dans_le_journal(banc):
    banc.telemetrie("Z2", 0.9, 0.1)              # suspect : risque 0,45 sous le seuil 0,5
    suspect = [e for e in banc.journal.derniers_evenements() if e["type"] == "SUSPECT"][0]
    assert "sous le seuil d'intrus 0,5" in suspect["texte"] and "?" not in suspect["texte"]


# ---------------------------------------------------------------- n° 7 : capteur hors ligne

def test_c7_zone_figee_garde_son_dernier_etat(banc):
    banc.telemetrie("Z2", 0.7, 0.7)
    banc.rid("Z2", "D6")
    assert banc.etat()["zones"]["Z2"]["statut"] == "ami"
    banc.envoyer("status", {"node": "esp01", "etat": "offline"})   # LWT
    cycle(banc, 10)                                # le Remote ID expire pendant la coupure
    etat = banc.etat()
    assert etat["zones"]["Z2"]["statut"] == "ami"  # pas d'intrus inventé sur des données figées
    assert etat["drones"] == [{"id": "D6", "zone": "Z2", "statut": "ami"}]
    assert etat["recommandations"] == [] and commandes(banc) == []


def test_c7_alerte_conservee_mais_execution_suspendue(banc):
    banc.telemetrie("Z2", 0.8, 0.64)
    banc.envoyer("status", {"node": "esp01", "etat": "offline"})
    etat = banc.etat()
    assert etat["zones"]["Z2"]["statut"] == "intrus"           # on ne masque pas l'alerte
    assert [r["id"] for r in etat["recommandations"]] == ["R1"]
    assert banc.moteur.executer("R1") is False
    assert commandes(banc) == [] and "suspendue" in banc.rejets()[0]["texte"]


def test_c7_reprise_au_retour_du_capteur(banc):
    banc.telemetrie("Z2", 0.8, 0.64)
    banc.envoyer("status", {"node": "esp01", "etat": "offline"})
    banc.envoyer("status", {"node": "esp01", "etat": "online"})
    assert banc.moteur.executer("R1") is True
    assert commandes(banc)[0]["zone"] == "Z2"


def test_c7_l_autre_noeud_continue(banc):
    banc.telemetrie("Z2", 0.1, 0.1)
    banc.envoyer("status", {"node": "esp01", "etat": "offline"})
    banc.telemetrie("Z3", 0.9, 0.9, noeud="virt01")  # risque 0,54
    assert banc.etat()["zones"]["Z3"]["statut"] == "intrus"


def test_c7_coupure_longue_la_mesure_perimee_ne_declenche_rien_au_retour(banc):
    banc.telemetrie("Z1", 0.7, 0.7)
    banc.rid("Z1", "D1")
    banc.envoyer("status", {"node": "esp01", "etat": "offline"})
    cycle(banc, PERIME + 5)
    banc.envoyer("status", {"node": "esp01", "etat": "online"})
    cycle(banc, GRACE + 1)
    assert banc.etat()["zones"]["Z1"]["statut"] == "calme"
    assert commandes(banc) == []


# ---------------------------------------------------------------- n° 8 : mesures dans l'état

def test_c8_mesures_dans_l_etat(banc):
    banc.telemetrie("Z2", 0.8, 0.64)
    banc.telemetrie("Z3", 0.512345, 0.6, noeud="virt01", score=0.5561725)
    mesures = banc.etat()["mesures"]
    assert mesures["Z2"] == {"son": 0.8, "rf": 0.64, "score": 0.72}
    assert mesures["Z3"] == {"son": 0.51, "rf": 0.6, "score": 0.56}
    assert set(mesures) == {"Z2", "Z3"}


def test_c8_nouvelles_valeurs_diffusees_au_twin(banc):
    banc.telemetrie("Z2", 0.8, 0.64)
    avant = len(banc.etats)
    banc.telemetrie("Z2", 0.82, 0.64)               # même statut, valeurs différentes
    assert len(banc.etats) == avant + 1
    assert banc.etats[-1]["mesures"]["Z2"]["son"] == 0.82
