"""Tests du moteur (P3) : état des zones, incidents, commandes, accusés, rejets.

Couvre les tests de la matrice (tests/matrice_tests.md) qui relèvent du moteur :
T1 (sans Wokwi), T2, T3, T4, T5, T6 (côté moteur), T7, T8 (côté moteur), et le
scénario de la règle d'or. Aucun réseau : faux broker, fausse horloge, SQLite en mémoire.

Lancer depuis la racine du dépôt : pytest tests/
"""
import json
from datetime import datetime
from pathlib import Path

import pytest

from app.journal import Journal
from app.moteur import Moteur

RACINE = Path(__file__).resolve().parents[1]
CONFIG = json.loads((RACINE / "config" / "port_config.json").read_text(encoding="utf-8"))
ETAT_EXEMPLE = json.loads((RACINE / "twin" / "etat_exemple.json").read_text(encoding="utf-8"))

TOPIC = {"esp01": "esp01", "virt01": "virt"}


class Horloge:
    def __init__(self, heure=(14, 0, 0)):
        self.t = datetime(2026, 12, 11, *heure).timestamp()

    def __call__(self):
        return self.t

    def avancer(self, secondes):
        self.t += secondes


class Banc:
    """Moteur + faux broker + fausse horloge."""

    def __init__(self, heure=(14, 0, 0), broker_ok=True):
        self.horloge = Horloge(heure)
        self.publies = []
        self.etats = []
        self.broker_ok = broker_ok
        self.journal = Journal(":memory:", session=1)
        self.moteur = Moteur(CONFIG, self.journal, self._publier, horloge=self.horloge,
                             sur_changement=self.etats.append)

    def _publier(self, topic, charge, qos):
        if not self.broker_ok:
            return False
        self.publies.append((topic, charge, qos))
        return True

    def envoyer(self, genre, msg, noeud="esp01", brut=None):
        topic = f"portguard/{TOPIC[noeud]}/{genre}"
        self.moteur.on_message(topic, brut if brut is not None else json.dumps(msg).encode())

    def telemetrie(self, zone, son, rf, noeud="esp01", niveau="VERT", score=None):
        score = round(0.5 * son + 0.5 * rf, 4) if score is None else score
        self.envoyer("telemetry", {"node": noeud, "zone": zone, "son": son, "rf": rf, "score": score,
                                   "niveau_local": niveau, "ts": int(self.horloge())}, noeud)

    def rid(self, zone, rid, noeud="esp01"):
        self.envoyer("rid", {"node": noeud, "rid": rid, "zone": zone, "ts": int(self.horloge())}, noeud)

    def ack(self, id_, ok=True, detail="execute"):
        self.envoyer("ack", {"id": id_, "ok": ok, "detail": detail, "ts": int(self.horloge())})

    def etat(self):
        return self.moteur.etat()

    def types(self):
        return [e["type"] for e in self.journal.derniers_evenements(100)]

    def rejets(self):
        return [e for e in self.journal.derniers_evenements(100) if e["type"] == "DONNEE_REJETEE"]


@pytest.fixture
def banc():
    return Banc()


# ---------------------------------------------------------------- démarrage

def test_demarrage_tout_calme(banc):
    etat = banc.etat()
    assert all(z["couleur"] == "VERT" and z["statut"] == "calme" for z in etat["zones"].values())
    assert list(etat["zones"]) == ["Z1", "Z2", "Z3", "Z4", "Z5"]
    assert etat["noeuds"] == {"esp01": "offline", "virt01": "offline"}
    assert etat["drones"] == [] and etat["recommandations"] == [] and etat["commandes"] == []
    assert set(etat["flotte"]) == set(CONFIG["drones"])


# ---------------------------------------------------------------- T1 : règle d'or

def test_regle_d_or_intrus_z2_jusqu_a_l_ack(banc):
    banc.telemetrie("Z2", 0.8, 0.64, niveau="ROUGE")  # score 0,72, sans Remote ID

    etat = banc.etat()
    assert etat["zones"]["Z2"] == {"couleur": "ROUGE", "statut": "intrus", "risque": 0.65}
    assert etat["drones"] == [{"id": None, "zone": "Z2", "statut": "intrus"}]
    reco = etat["recommandations"][0]
    assert reco["id"] == "R1" and reco["incident"] == "I1" and reco["mode"] == "validation"
    assert reco["actions"] == ["servo", "sirene", "projecteur", "alerte_pc"]
    assert "0,72" in reco["justification"] and "sans Remote ID" in reco["justification"]
    assert banc.publies == []  # mode validation : rien ne part avant le clic

    assert banc.moteur.executer("R1") is True
    topic, charge, qos = banc.publies[0]
    assert topic == "portguard/esp01/cmd" and qos == 1
    # Seules les actions physiques partent vers l'ESP32 : alerte_pc reste chez l'opérateur.
    assert charge["type"] == "action" and charge["zone"] == "Z2"
    assert charge["actions"] == ["servo", "sirene", "projecteur"] and charge["id"] == "C1"
    assert banc.etat()["commandes"] == [
        {"id": "C1", "recommandation": "R1", "statut": "envoyee", "delai_ms": None}]

    banc.horloge.avancer(0.4)
    banc.ack("C1")
    etat = banc.etat()
    assert etat["commandes"][0]["statut"] == "executee" and etat["commandes"][0]["delai_ms"] == 400
    assert etat["recommandations"] == []  # exécutée : plus en attente
    assert {"RECOMMANDATION", "COMMANDE_ENVOYEE", "ACK_OK", "INTRUS"} <= set(banc.types())


def test_zone_rouge_diffusee_immediatement(banc):
    banc.telemetrie("Z2", 0.8, 0.64)
    assert banc.etats[-1]["zones"]["Z2"]["couleur"] == "ROUGE"


# ---------------------------------------------------------------- mode automatique (Z1)

def test_z1_intrus_mode_automatique_sans_clic(banc):
    banc.telemetrie("Z1", 0.6, 0.6)  # risque 0,57
    assert banc.etat()["zones"]["Z1"]["statut"] == "intrus"
    assert banc.publies == []  # délai de grâce : un Remote ID ami peut encore arriver (constat n° 1)
    banc.horloge.avancer(CONFIG["regles"]["delai_grace_auto_s"])
    banc.moteur.tick()
    topic, charge, _ = banc.publies[0]
    assert topic == "portguard/esp01/cmd" and charge["zone"] == "Z1"
    assert charge["actions"] == ["servo", "sirene", "projecteur"]
    assert banc.etat()["commandes"][0]["statut"] == "envoyee"


# ---------------------------------------------------------------- accusés : échec, délai, nouvel essai

def test_ack_absent_apres_3_s_puis_nouvel_essai(banc):
    banc.telemetrie("Z2", 0.8, 0.64)
    banc.moteur.executer("R1")
    banc.horloge.avancer(2.9)
    banc.moteur.tick()
    assert banc.etat()["commandes"][0]["statut"] == "envoyee"
    banc.horloge.avancer(0.2)
    banc.moteur.tick()
    assert banc.etat()["commandes"][0]["statut"] == "echec"
    assert "ACK_ECHEC" in banc.types()
    assert banc.etat()["recommandations"][0]["id"] == "R1"  # toujours disponible pour un nouvel essai

    assert banc.moteur.executer("R1") is True
    assert banc.publies[-1][1]["id"] == "C2"
    banc.ack("C2")
    assert [c["statut"] for c in banc.etat()["commandes"]] == ["echec", "executee"]


def test_ack_refuse_par_l_esp32(banc):
    banc.telemetrie("Z2", 0.8, 0.64)
    banc.moteur.executer("R1")
    banc.ack("C1", ok=False, detail="zone inconnue")
    assert banc.etat()["commandes"][0]["statut"] == "echec"
    echec = [e for e in banc.journal.derniers_evenements() if e["type"] == "ACK_ECHEC"][0]
    assert "zone inconnue" in echec["texte"]


def test_ack_tardif_accepte(banc):
    banc.telemetrie("Z2", 0.8, 0.64)
    banc.moteur.executer("R1")
    banc.horloge.avancer(3.5)
    banc.moteur.tick()
    banc.ack("C1")
    assert banc.etat()["commandes"][0]["statut"] == "executee"


def test_double_clic_une_seule_commande(banc):
    banc.telemetrie("Z2", 0.8, 0.64)
    assert banc.moteur.executer("R1") is True
    assert banc.moteur.executer("R1") is False
    assert len(banc.publies) == 1


def test_ack_en_double_ignore(banc):
    banc.telemetrie("Z2", 0.8, 0.64)
    banc.moteur.executer("R1")
    banc.ack("C1")
    banc.ack("C1")
    assert banc.rejets() == []


def test_broker_injoignable_echec_immediat():
    banc = Banc(broker_ok=False)
    banc.telemetrie("Z2", 0.8, 0.64)
    banc.moteur.executer("R1")
    assert banc.etat()["commandes"][0]["statut"] == "echec"
    assert banc.publies == []


# ---------------------------------------------------------------- T2 à T5 : amis, violations, suspects

def test_t2_patrouille_d6_sur_z2_ami(banc):
    banc.telemetrie("Z2", 0.7, 0.7)
    banc.rid("Z2", "D6")
    etat = banc.etat()
    assert etat["zones"]["Z2"] == {"couleur": "BLEU", "statut": "ami", "risque": 0.0}
    assert etat["drones"] == [{"id": "D6", "zone": "Z2", "statut": "ami"}]
    assert etat["recommandations"] == [] and banc.publies == []
    assert "DRONE_AMI" in banc.types()
    assert etat["flotte"]["D6"] == {"zone": "Z2", "vu_a": int(banc.horloge())}


def test_t3_patrouille_d6_sur_z1_violation(banc):
    banc.rid("Z1", "D6")
    banc.telemetrie("Z1", 0.8, 0.8)
    etat = banc.etat()
    assert etat["zones"]["Z1"] == {"couleur": "ORANGE", "statut": "violation", "risque": 0.76}
    reco = etat["recommandations"][0]
    assert reco["actions"] == ["alerte_pc", "retour_base"] and reco["mode"] == "validation"
    assert banc.publies == []  # le mode automatique de Z1 ne concerne que l'intrus

    assert banc.moteur.executer(reco["id"]) is True
    assert banc.publies == []  # actions opérateur : rien vers l'ESP32
    assert banc.etat()["commandes"][0]["statut"] == "executee"
    assert banc.etat()["recommandations"] == []


def test_t4_son_fort_rf_faible_suspect(banc):
    banc.telemetrie("Z2", 0.9, 0.1)  # score 0,5 -> risque 0,45
    etat = banc.etat()
    assert etat["zones"]["Z2"] == {"couleur": "ORANGE", "statut": "suspect", "risque": 0.45}
    assert etat["recommandations"][0]["actions"] == ["servo", "alerte_pc"]
    banc.moteur.executer("R1")
    assert banc.publies[0][1]["actions"] == ["servo"]  # caméra seulement, pas de sirène


def test_t5_intrus_z4_sans_sirene(banc):
    banc.telemetrie("Z4", 0.8, 0.8)
    reco = banc.etat()["recommandations"][0]
    assert reco["actions"] == ["servo", "led", "alerte_agents"] and "sirene" not in reco["actions"]
    banc.moteur.executer(reco["id"])
    charge = banc.publies[0][1]
    assert charge["zone"] == "Z4" and charge["actions"] == ["servo", "led"]


def test_commande_vise_la_zone_de_la_recommandation(banc):
    """Constat n° 4 : avant, le servo de Z2 visait Z4 (risque plus élevé) et emportait toute la commande."""
    banc.telemetrie("Z2", 0.8, 0.64)    # Z2 : risque 0,65
    banc.telemetrie("Z4", 0.95, 0.95)   # Z4 : risque 0,76
    banc.moteur.executer("R1")          # recommandation de Z2
    charge = banc.publies[0][1]
    assert charge["zone"] == "Z2"
    assert charge["actions"] == ["servo", "sirene", "projecteur"]
    banc.moteur.executer("R2")          # recommandation de Z4 : sa propre commande
    charge = banc.publies[1][1]
    assert charge["zone"] == "Z4" and charge["actions"] == ["servo", "led"]  # jamais de sirène en Z4


def test_plusieurs_remote_id_la_pire_sortie_gagne(banc):
    banc.telemetrie("Z2", 0.8, 0.64)
    banc.rid("Z2", "D6")
    banc.rid("Z2", "UNKNOWN")
    etat = banc.etat()
    assert etat["zones"]["Z2"]["couleur"] == "ROUGE"
    assert etat["drones"] == [{"id": None, "zone": "Z2", "statut": "intrus"},
                              {"id": "D6", "zone": "Z2", "statut": "ami"}]


def test_creneau_d4_expire_pendant_le_vol():
    banc = Banc(heure=(21, 59, 58))
    banc.telemetrie("Z3", 0.8, 0.8, noeud="virt01")
    banc.rid("Z3", "D4", noeud="virt01")
    assert banc.etat()["zones"]["Z3"]["statut"] == "ami"
    banc.horloge.avancer(3)  # 22:00:01
    banc.rid("Z3", "D4", noeud="virt01")
    banc.moteur.tick()
    assert banc.etat()["zones"]["Z3"]["statut"] == "violation"


# ---------------------------------------------------------------- incidents et expirations

def test_incident_clos_quand_la_zone_redevient_calme(banc):
    banc.telemetrie("Z2", 0.8, 0.64)
    assert banc.etat()["recommandations"]
    banc.telemetrie("Z2", 0.1, 0.1)
    etat = banc.etat()
    assert etat["zones"]["Z2"]["couleur"] == "VERT" and etat["recommandations"] == []
    assert "INCIDENT_CLOS" in banc.types()


def test_changement_de_situation_remplace_la_recommandation(banc):
    banc.telemetrie("Z2", 0.9, 0.1)     # suspect
    assert banc.etat()["recommandations"][0]["id"] == "R1"
    banc.telemetrie("Z2", 0.8, 0.64)    # intrus
    recos = banc.etat()["recommandations"]
    assert [r["id"] for r in recos] == ["R2"] and recos[0]["incident"] == "I1"


def test_meme_situation_met_a_jour_le_risque_sans_nouvelle_reco(banc):
    banc.telemetrie("Z2", 0.8, 0.64)
    banc.telemetrie("Z2", 0.9, 0.9)
    recos = banc.etat()["recommandations"]
    assert len(recos) == 1 and recos[0]["id"] == "R1" and recos[0]["risque"] == 0.81


def test_remote_id_expire_apres_5_s(banc):
    banc.telemetrie("Z2", 0.1, 0.1)
    banc.rid("Z2", "D6")
    assert banc.etat()["zones"]["Z2"]["statut"] == "ami"
    banc.horloge.avancer(5.5)
    banc.moteur.tick()
    assert banc.etat()["zones"]["Z2"]["statut"] == "calme"
    assert banc.etat()["flotte"]["D6"]["zone"] == "Z2"  # dernière position connue conservée


# ---------------------------------------------------------------- T7 : données incohérentes

@pytest.mark.parametrize("genre,msg,motif", [
    ("telemetry", {"node": "esp01", "zone": "Z2", "son": 1.2, "rf": 0.5, "score": 0.85, "niveau_local": "ROUGE"}, "hors de"),
    ("telemetry", {"node": "esp01", "zone": "Z2", "son": 0.5, "rf": 0.5, "score": -0.1, "niveau_local": "VERT"}, "hors de"),
    ("telemetry", {"node": "esp01", "zone": "Z2", "son": 0.1, "rf": 0.1, "score": 0.9, "niveau_local": "ROUGE"}, "incohérent"),
    ("telemetry", {"node": "esp01", "zone": "Z3", "son": 0.5, "rf": 0.5, "score": 0.5, "niveau_local": "VERT"}, "n'appartient pas"),
    ("telemetry", {"node": "esp01", "zone": "Z9", "son": 0.5, "rf": 0.5, "score": 0.5, "niveau_local": "VERT"}, "zone inconnue"),
    ("telemetry", {"node": "virt01", "zone": "Z2", "son": 0.5, "rf": 0.5, "score": 0.5, "niveau_local": "VERT"}, "noeud"),
    ("telemetry", {"node": "esp01", "zone": "Z2", "son": "0.5", "rf": 0.5, "score": 0.5, "niveau_local": "VERT"}, "non numérique"),
    ("telemetry", {"node": "esp01", "zone": "Z2", "son": True, "rf": 0.5, "score": 0.5, "niveau_local": "VERT"}, "non numérique"),
    ("telemetry", {"node": "esp01", "zone": "Z2", "son": 0.5, "rf": 0.5, "score": 0.5, "niveau_local": "BLEU"}, "niveau_local"),
    ("telemetry", {"node": "esp01", "zone": "Z2", "son": 10 ** 400, "rf": 0.5, "score": 0.5, "niveau_local": "VERT"}, "hors limites"),
    ("rid", {"node": "esp01", "rid": "D9", "zone": "Z2"}, "Remote ID"),
    ("rid", {"node": "esp01", "rid": "D6", "zone": "Z3"}, "n'appartient pas"),
    ("status", {"node": "esp01", "etat": "dormant"}, "etat invalide"),
])
def test_t7_donnee_rejetee(banc, genre, msg, motif):
    banc.envoyer(genre, msg)
    rejets = banc.rejets()
    assert len(rejets) == 1 and motif in rejets[0]["texte"]
    assert banc.etat()["zones"]["Z2"]["couleur"] == "VERT"  # l'état n'a pas bougé
    assert banc.etat()["drones"] == []


@pytest.mark.parametrize("brut", [b"pas du json", b"[1, 2]", b'{"son": NaN', b"\xff\xfe", b"x" * 5000])
def test_t7_message_illisible_rejete(banc, brut):
    banc.envoyer("telemetry", None, brut=brut)
    assert len(banc.rejets()) == 1 and banc.etat()["zones"]["Z2"]["couleur"] == "VERT"


def test_t7_nan_et_infini_rejetes(banc):
    for brut in (b'{"node":"esp01","zone":"Z2","son":NaN,"rf":0.5,"score":0.5,"niveau_local":"VERT"}',
                 b'{"node":"esp01","zone":"Z2","son":0.5,"rf":Infinity,"score":0.5,"niveau_local":"VERT"}'):
        banc.envoyer("telemetry", None, brut=brut)
    assert len(banc.rejets()) == 2


def test_t7_capteur_fige_plus_de_60_s(banc):
    for _ in range(8):  # t = 0, 10, ..., 70 s : mêmes valeurs exactes, score au-dessus du seuil
        banc.telemetrie("Z2", 0.8, 0.64)
        banc.horloge.avancer(10)
    rejets = banc.rejets()
    assert len(rejets) == 1 and "capteur figé" in rejets[0]["texte"]
    banc.telemetrie("Z2", 0.81, 0.64)  # le capteur bouge de nouveau : accepté
    banc.telemetrie("Z2", 0.81, 0.64)
    assert len(banc.rejets()) == 1


def test_capteur_stable_sous_le_seuil_n_est_pas_fige(banc):
    for _ in range(10):
        banc.telemetrie("Z2", 0.1, 0.1)
        banc.horloge.avancer(10)
    assert banc.rejets() == []


def test_rejet_sans_zone_ne_laisse_pas_de_caractere_dangereux(banc):
    banc.envoyer("ack", {"id": "<script>alert(1)</script>", "ok": True})
    texte = banc.rejets()[0]["texte"]
    assert "<" not in texte and ">" not in texte


# ---------------------------------------------------------------- T6 côté moteur : messages invalides

@pytest.mark.parametrize("message", [
    {"type": "autre"}, {"type": "executer"}, {"type": "executer", "reco_id": 1},
    {"type": "executer", "reco_id": "R1; DROP TABLE evenements"}, {"type": "executer", "reco_id": "R999"},
    "texte", None, [],
])
def test_t6_message_twin_invalide(banc, message):
    banc.telemetrie("Z2", 0.8, 0.64)
    assert banc.moteur.on_message_twin(message) is False
    assert banc.publies == [] and len(banc.rejets()) == 1


def test_t6_ack_pour_commande_inconnue_ou_mal_forme(banc):
    banc.ack("C99")
    banc.envoyer("ack", {"id": "C1", "ok": "oui"})
    banc.envoyer("ack", {"ok": True})
    assert len(banc.rejets()) == 3


def test_t6_ack_d_un_autre_noeud_refuse(banc):
    banc.telemetrie("Z2", 0.8, 0.64)
    banc.moteur.executer("R1")
    banc.envoyer("ack", {"id": "C1", "ok": True}, noeud="virt01")
    assert banc.etat()["commandes"][0]["statut"] == "envoyee" and len(banc.rejets()) == 1


def test_topics_hors_contrat_ignores(banc):
    banc.moteur.on_message("autre/esp01/telemetry", b"{}")
    banc.moteur.on_message("portguard/inconnu/telemetry", b"{}")
    banc.moteur.on_message("portguard/esp01/cmd", b"{}")
    assert banc.rejets() == []


# ---------------------------------------------------------------- T8 côté moteur : noeuds

def test_noeud_en_ligne_puis_hors_ligne_apres_30_s(banc):
    banc.telemetrie("Z2", 0.1, 0.1)
    assert banc.etat()["noeuds"]["esp01"] == "online" and "NOEUD_EN_LIGNE" in banc.types()
    banc.horloge.avancer(29)
    banc.moteur.tick()
    assert banc.etat()["noeuds"]["esp01"] == "online"
    banc.horloge.avancer(2)
    banc.moteur.tick()
    assert banc.etat()["noeuds"]["esp01"] == "offline" and "NOEUD_HORS_LIGNE" in banc.types()
    banc.telemetrie("Z2", 0.1, 0.1)  # reconnexion automatique
    assert banc.etat()["noeuds"]["esp01"] == "online"


def test_statut_lwt(banc):
    banc.envoyer("status", {"node": "esp01", "etat": "online"})
    assert banc.etat()["noeuds"]["esp01"] == "online"
    banc.envoyer("status", {"node": "esp01", "etat": "offline"})
    assert banc.etat()["noeuds"]["esp01"] == "offline"
    banc.envoyer("status", {"node": "virt01", "etat": "online"}, noeud="virt01")
    assert banc.etat()["noeuds"] == {"esp01": "offline", "virt01": "online"}


# ---------------------------------------------------------------- contrat du message d'état et journal

def _cles(valeur):
    """Structure (clés imbriquées) d'un message, pour comparer au format de l'exemple."""
    if isinstance(valeur, dict):
        return {k: _cles(v) for k, v in valeur.items()}
    return None


def test_etat_suit_exactement_etat_exemple_json(banc):
    banc.telemetrie("Z2", 0.8, 0.64)
    banc.rid("Z1", "D1")
    banc.moteur.executer("R1")
    banc.ack("C1")
    banc.telemetrie("Z2", 0.8, 0.64, niveau="ROUGE")
    etat = banc.etat()
    assert set(etat) == set(ETAT_EXEMPLE)
    assert _cles(etat["zones"]) == _cles(ETAT_EXEMPLE["zones"])
    assert _cles(etat["flotte"]) == _cles(ETAT_EXEMPLE["flotte"])
    assert _cles(etat["noeuds"]) == _cles(ETAT_EXEMPLE["noeuds"])
    assert set(etat["drones"][0]) == set(ETAT_EXEMPLE["drones"][0])
    assert set(etat["commandes"][0]) == {"id", "recommandation", "statut", "delai_ms"}
    assert set(etat["journal"][0]) == set(ETAT_EXEMPLE["journal"][0])
    assert set(etat["recommandations"][0]) == set(ETAT_EXEMPLE["recommandations"][0]) if etat["recommandations"] else True
    json.dumps(etat)  # sérialisable tel quel pour le WebSocket


def test_format_reco_identique_a_l_exemple(banc):
    banc.telemetrie("Z2", 0.8, 0.64)
    assert set(banc.etat()["recommandations"][0]) == set(ETAT_EXEMPLE["recommandations"][0])


def test_journal_20_derniers_evenements_dans_l_ordre(banc):
    for i in range(30):
        banc.envoyer("telemetry", {"node": "esp01", "zone": "Z2", "son": 2, "rf": 0, "score": 1})
    journal = banc.etat()["journal"]
    assert len(journal) == 20
    assert [e["ts"] for e in journal] == sorted(e["ts"] for e in journal)


def test_diffusion_seulement_quand_l_etat_change(banc):
    banc.telemetrie("Z2", 0.1, 0.1)
    avant = len(banc.etats)
    banc.telemetrie("Z2", 0.1, 0.1)  # même valeurs : aucun changement d'état
    assert len(banc.etats) == avant
    banc.telemetrie("Z2", 0.8, 0.64)
    assert len(banc.etats) == avant + 1


def test_sqlite_garde_evenements_commandes_et_acks(banc):
    banc.telemetrie("Z2", 0.8, 0.64)
    banc.moteur.executer("R1")
    banc.ack("C1", detail="<b>ok</b>")
    commandes, acks = banc.journal.lignes("commandes"), banc.journal.lignes("acks")
    assert commandes[0][2] == "C1" and commandes[0][7] == "executee"  # colonnes id et statut
    assert len(acks) == 1 and "<" not in acks[0][5]
    assert {e[3] for e in banc.journal.lignes("evenements")} >= {"INTRUS", "RECOMMANDATION", "COMMANDE_ENVOYEE", "ACK_OK"}
