"""Validation des messages MQTT reçus par le moteur (P3).

Spécification : docs/backbone.md, section 8, et docs/contrat_mqtt.md.
Chaque fonction retourne le message nettoyé ou lève `Rejet` avec la raison. Rien
n'est écrit en dur : seuils, tolérances et appartenance des zones viennent de la config.

Principe : tout ce qui arrive du broker est une donnée non fiable. On vérifie le
type, la plage, la cohérence et l'origine avant de toucher à l'état du moteur.
"""
from __future__ import annotations

import math
import re

NIVEAUX = {"VERT", "ORANGE", "ROUGE"}
ETATS_NOEUD = {"online", "offline"}
FORMAT_ID_COMMANDE = re.compile(r"^C[0-9]{1,9}$")
FORMAT_ID_RECO = re.compile(r"^R[0-9]{1,9}$")


class Rejet(Exception):
    """Donnée refusée : le message est ignoré et l'événement DONNEE_REJETEE est journalisé."""

    def __init__(self, raison: str, zone: str | None = None):
        super().__init__(raison)
        self.raison = raison
        self.zone = zone


def _nombre(msg: dict, cle: str) -> float:
    """Lit un nombre fini (bool, texte, NaN et infini sont refusés)."""
    valeur = msg.get(cle)
    if isinstance(valeur, bool) or not isinstance(valeur, (int, float)):
        raise Rejet(f"{cle} absent ou non numérique")
    try:
        nombre = float(valeur)
    except OverflowError:  # entier gigantesque accepté par json.loads
        raise Rejet(f"{cle} hors limites") from None
    if not math.isfinite(nombre):
        raise Rejet(f"{cle} non fini")
    return nombre


def _zone(msg: dict, noeud: str, config: dict) -> str:
    zone = msg.get("zone")
    if not isinstance(zone, str) or zone not in config["zones"]:
        raise Rejet("zone inconnue")
    if config["zones"][zone]["source"] != noeud:
        raise Rejet(f"la zone {zone} n'appartient pas au noeud {noeud}", zone)
    return zone


def _noeud(msg: dict, noeud_topic: str) -> None:
    """Le noeud annoncé dans le message doit être celui du topic (anti-usurpation)."""
    if msg.get("node") != noeud_topic:
        raise Rejet("noeud du message différent de celui du topic")


def valider_telemetrie(msg: dict, noeud: str, config: dict) -> dict:
    _noeud(msg, noeud)
    zone = _zone(msg, noeud, config)
    regles = config["regles"]
    son, rf, score = _nombre(msg, "son"), _nombre(msg, "rf"), _nombre(msg, "score")
    for nom, valeur in (("son", son), ("rf", rf), ("score", score)):
        if not 0.0 <= valeur <= 1.0:
            raise Rejet(f"{nom} hors de [0, 1] ({valeur:g})", zone)
    attendu = regles["poids_son"] * son + regles["poids_rf"] * rf
    if abs(score - attendu) > regles["tolerance_score"]:
        raise Rejet(f"score {score:g} incohérent avec son et rf (attendu {attendu:.2f})", zone)
    niveau = msg.get("niveau_local")
    if niveau not in NIVEAUX:
        raise Rejet("niveau_local invalide", zone)
    return {"zone": zone, "son": son, "rf": rf, "score": score, "niveau_local": niveau}


def valider_rid(msg: dict, noeud: str, config: dict) -> dict:
    _noeud(msg, noeud)
    zone = _zone(msg, noeud, config)
    rid = msg.get("rid")
    if not isinstance(rid, str) or (rid != "UNKNOWN" and rid not in config["drones"]):
        raise Rejet("Remote ID ni dans la flotte ni UNKNOWN", zone)
    return {"zone": zone, "rid": rid}


def valider_statut(msg: dict, noeud: str) -> str:
    _noeud(msg, noeud)
    etat = msg.get("etat")
    if etat not in ETATS_NOEUD:
        raise Rejet("etat invalide (online ou offline attendu)")
    return etat


def valider_ack(msg: dict) -> dict:
    identifiant = msg.get("id")
    if not isinstance(identifiant, str) or not FORMAT_ID_COMMANDE.match(identifiant):
        raise Rejet("identifiant de commande invalide")
    if not isinstance(msg.get("ok"), bool):
        raise Rejet("ok doit être un booléen")
    detail = msg.get("detail")
    return {"id": identifiant, "ok": msg["ok"], "detail": detail if isinstance(detail, str) else ""}


def valider_message_twin(msg: object, config: dict) -> tuple[str, str]:
    """Messages acceptés du twin (backbone, section 10) :
      {"type": "executer", "reco_id": "R1"}  -> ("executer", "R1")
      {"type": "arreter", "zone": "Z2"}      -> ("arreter", "Z2")  (constat d'intégration n° 5)
    """
    if not isinstance(msg, dict) or msg.get("type") not in {"executer", "arreter"}:
        raise Rejet("type de message twin inconnu")
    if msg["type"] == "executer":
        reco_id = msg.get("reco_id")
        if not isinstance(reco_id, str) or not FORMAT_ID_RECO.match(reco_id):
            raise Rejet("reco_id invalide")
        return "executer", reco_id
    zone = msg.get("zone")
    if not isinstance(zone, str) or zone not in config["zones"]:
        raise Rejet("zone invalide pour l'arrêt de la dissuasion")
    return "arreter", zone


class DetecteurCapteurFige:
    """Détecte un capteur figé : mêmes `son` et `rf` exacts pendant plus de
    `capteur_fige_apres_s` alors que le score dépasse le seuil de détection.

    On compare des valeurs exactes parce qu'un vrai capteur bouge toujours un peu.
    Le temps est celui de la réception par le moteur, pas l'horodatage du message.
    """

    def __init__(self, config: dict):
        self._duree = config["regles"]["capteur_fige_apres_s"]
        self._seuil = config["regles"]["seuil_detection"]
        self._vu: dict[str, tuple[float, float, float]] = {}  # zone -> (son, rf, depuis)
        self._signale: set[str] = set()

    def est_fige(self, zone: str, son: float, rf: float, score: float, maintenant: float) -> bool:
        precedent = self._vu.get(zone)
        if precedent is None or (precedent[0], precedent[1]) != (son, rf):
            self._vu[zone] = (son, rf, maintenant)
            self._signale.discard(zone)
            return False
        fige = score > self._seuil and maintenant - precedent[2] > self._duree
        return fige

    def deja_signale(self, zone: str) -> bool:
        """Évite d'inonder le journal : un seul événement tant que les valeurs restent figées."""
        if zone in self._signale:
            return True
        self._signale.add(zone)
        return False
