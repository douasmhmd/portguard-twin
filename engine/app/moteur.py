"""Moteur PortGuard Twin (P3) : état des zones, incidents, recommandations, commandes.

Ce module ne touche ni au réseau ni à l'horloge système directement : le broker est
représenté par la fonction `publier` et le temps par `horloge`. Cela permet de le tester
sans MQTT et avec une fausse horloge (tests/test_moteur.py).

Références : docs/backbone.md (sections 5 à 10) et docs/contrat_mqtt.md.

Corrections des constats d'intégration (tests/constats_integration.md), v0.3 :
  1. délai de grâce avant une réponse automatique sans Remote ID (`delai_grace_auto_s`) ;
  3. une mesure sans mise à jour depuis `hors_ligne_apres_s` est périmée ;
  4. la commande vise la zone de la recommandation exécutée (servo compris) ;
  5. arrêt de la dissuasion : message twin `arreter`, et `stop` automatique à la clôture ;
  7. zones d'un capteur hors ligne figées : dernier état connu, aucune nouvelle décision,
     recommandations suspendues ;
  8. valeurs des capteurs (`mesures`) dans le message d'état.
"""
from __future__ import annotations

import json
import logging
import threading
import time
from datetime import datetime
from typing import Callable

from .decision import ORANGE, RID_INCONNU, ROUGE, VERT, decider, pire_sortie
from .journal import Journal
from .validation import (
    DetecteurCapteurFige, Rejet, valider_ack, valider_message_twin, valider_rid,
    valider_statut, valider_telemetrie,
)

log = logging.getLogger("portguard.moteur")

# Segment de topic -> nom du noeud (docs/contrat_mqtt.md, section 1).
TOPIC_NOEUD = {"esp01": "esp01", "virt": "virt01"}
TAILLE_MAX_MESSAGE = 2048  # octets : un message légitime du contrat fait moins de 300 octets
NB_COMMANDES_AFFICHEES = 10
NB_EVENEMENTS_AFFICHES = 20

# Identifiants du catalogue des actions (backbone, section 6), comme ACTION_AMI dans decision.py.
ACTION_ARRET = "stop"
ACTIONS_DISSUASION = {"sirene", "projecteur"}  # ce que `stop` arrête sur l'ESP32

EVENEMENT_PAR_STATUT = {"ami": "DRONE_AMI", "violation": "VIOLATION", "suspect": "SUSPECT", "intrus": "INTRUS"}

# Publication MQTT : (topic complet, charge JSON, qos) -> True si le message est parti.
Publier = Callable[[str, dict, int], bool]


class Moteur:
    def __init__(self, config: dict, journal: Journal, publier: Publier,
                 horloge: Callable[[], float] = time.time,
                 sur_changement: Callable[[dict], None] | None = None,
                 prefixe: str = "portguard"):
        self.config = config
        self.journal = journal
        self._publier = publier
        self._horloge = horloge
        self.sur_changement = sur_changement
        self.prefixe = prefixe
        self._verrou = threading.RLock()

        self._mesures: dict[str, dict] = {}           # zone -> dernière télémétrie valide
        self._rids: dict[str, dict[str, float]] = {z: {} for z in config["zones"]}  # zone -> rid -> vu à
        self._noeuds = {z["source"]: {"etat": "offline", "vu": None} for z in config["zones"].values()}
        self._flotte = {d: {"zone": None, "vu_a": None} for d in config["drones"]}
        self._pire: dict[str, dict] = {}              # zone -> sortie de decider() la plus grave
        self._drones: list[dict] = []
        self._drones_zone: dict[str, list[dict]] = {}  # zone -> drones vus au dernier calcul
        self._dissuasion: dict[str, set[str]] = {}    # noeud -> zones où sirène ou projecteur a été déclenché
        self._incidents: dict[str, dict] = {}         # zone -> incident ouvert
        self._recos: dict[str, dict] = {}             # id -> recommandation
        self._commandes: dict[str, dict] = {}         # id -> commande
        self._ordre_commandes: list[str] = []
        self._n = {"I": 0, "R": 0, "C": 0}
        self._detecteur = DetecteurCapteurFige(config)
        self._dernier_etat: str | None = None

        with self._verrou:
            self._recalculer()

    # ------------------------------------------------------------------ utilitaires

    def _maintenant(self) -> float:
        return self._horloge()

    def _heure(self) -> str:
        return datetime.fromtimestamp(self._maintenant()).strftime("%H:%M")

    def _evt(self, type_: str, zone: str | None, texte: str) -> None:
        self.journal.evenement(int(self._maintenant()), type_, zone, texte)

    def _nouvel_id(self, lettre: str) -> str:
        self._n[lettre] += 1
        return f"{lettre}{self._n[lettre]}"

    def _noeud_de(self, zone: str) -> str:
        return self.config["zones"][zone]["source"]

    def _hors_ligne(self, zone: str) -> bool:
        """Le capteur de la zone est hors ligne : ses données sont figées (constat n° 7)."""
        return self._noeuds[self._noeud_de(zone)]["etat"] == "offline"

    def _rejeter(self, source: str, raison: str, zone: str | None = None) -> None:
        log.warning("donnée rejetée (%s) : %s", source, raison)
        self._evt("DONNEE_REJETEE", zone, f"{source} : {raison}")

    # ------------------------------------------------------------------ entrées MQTT

    def on_message(self, topic: str, payload: bytes) -> None:
        """Point d'entrée unique des messages MQTT reçus (appelé par le thread paho)."""
        with self._verrou:
            try:
                self._traiter(topic, payload)
            except Exception:  # un message ne doit jamais arrêter le moteur
                log.exception("erreur inattendue sur %s", topic)
            self._notifier_si_change()

    def _traiter(self, topic: str, payload: bytes) -> None:
        morceaux = topic.split("/")
        if len(morceaux) != 3 or morceaux[0] != self.prefixe or morceaux[1] not in TOPIC_NOEUD:
            return  # pas un topic du contrat : ignoré sans bruit
        noeud, genre = TOPIC_NOEUD[morceaux[1]], morceaux[2]
        source = f"{noeud}/{genre}"
        if genre not in {"telemetry", "rid", "status", "ack"}:
            return
        if len(payload) > TAILLE_MAX_MESSAGE:
            return self._rejeter(source, "message trop volumineux")
        try:
            msg = json.loads(payload)
        except (ValueError, RecursionError):
            return self._rejeter(source, "JSON invalide")
        if not isinstance(msg, dict):
            return self._rejeter(source, "le message doit être un objet JSON")
        try:
            if genre == "telemetry":
                self._telemetrie(msg, noeud, source)
            elif genre == "rid":
                self._rid(msg, noeud)
            elif genre == "status":
                self._statut(msg, noeud)
            else:
                self._ack(msg, noeud)
        except Rejet as rejet:
            self._rejeter(source, rejet.raison, rejet.zone)

    def _vivant(self, noeud: str) -> None:
        """Tout message valide d'un noeud prouve qu'il est en ligne."""
        etat = self._noeuds[noeud]
        etat["vu"] = self._maintenant()
        if etat["etat"] != "online":
            etat["etat"] = "online"
            self._evt("NOEUD_EN_LIGNE", None, f"{noeud} en ligne")
            # Retour après une coupure : on laisse au drone ami le temps de republier son Remote ID
            # avant toute réponse automatique en attente sur ses zones (constat n° 1).
            for reco in self._recos.values():
                if reco["_auto_a"] is not None and self._noeud_de(reco["zone"]) == noeud:
                    reco["_auto_a"] = etat["vu"] + self.config["regles"]["delai_grace_auto_s"]

    def _telemetrie(self, msg: dict, noeud: str, source: str) -> None:
        mesure = valider_telemetrie(msg, noeud, self.config)
        self._vivant(noeud)
        maintenant = self._maintenant()
        zone = mesure["zone"]
        if self._detecteur.est_fige(zone, mesure["son"], mesure["rf"], mesure["score"], maintenant):
            if not self._detecteur.deja_signale(zone):
                self._rejeter(source, f"capteur figé en {zone} : mêmes valeurs depuis plus de "
                                      f"{self.config['regles']['capteur_fige_apres_s']} s", zone)
            return
        self._mesures[zone] = {**mesure, "vu": maintenant}
        self._recalculer()

    def _rid(self, msg: dict, noeud: str) -> None:
        rid = valider_rid(msg, noeud, self.config)
        self._vivant(noeud)
        maintenant = self._maintenant()
        self._rids[rid["zone"]][rid["rid"]] = maintenant
        if rid["rid"] != RID_INCONNU:
            self._flotte[rid["rid"]] = {"zone": rid["zone"], "vu_a": int(maintenant)}
        self._recalculer()

    def _statut(self, msg: dict, noeud: str) -> None:
        etat = valider_statut(msg, noeud)
        courant = self._noeuds[noeud]
        if etat == "online":
            self._vivant(noeud)
        elif courant["etat"] != "offline":
            courant["etat"] = "offline"
            self._evt("NOEUD_HORS_LIGNE", None, f"{noeud} hors ligne (signalé par le broker)")

    # ------------------------------------------------------------------ temporisateur

    def tick(self) -> None:
        """À appeler environ deux fois par seconde : expirations et délais."""
        with self._verrou:
            maintenant = self._maintenant()
            regles = self.config["regles"]
            for zone, vus in self._rids.items():
                for rid in [r for r, t in vus.items() if maintenant - t > regles["rid_validite_s"]]:
                    del vus[rid]
            for noeud, etat in self._noeuds.items():
                if (etat["etat"] == "online" and etat["vu"] is not None
                        and maintenant - etat["vu"] > regles["hors_ligne_apres_s"]):
                    etat["etat"] = "offline"
                    self._evt("NOEUD_HORS_LIGNE", None,
                              f"{noeud} sans signal depuis plus de {regles['hors_ligne_apres_s']} s")
            for commande in list(self._commandes.values()):
                if (commande["statut"] == "envoyee"
                        and maintenant - commande["_envoi"] > regles["ack_timeout_s"]):
                    self._echec(commande, f"pas d'accusé de réception après {regles['ack_timeout_s']} s")
            # Constat n° 3 : une zone sans télémétrie depuis `hors_ligne_apres_s` perd sa mesure.
            # Les sources envoient un signal de vie par zone toutes les `heartbeat_s` (10 s).
            for zone in [z for z, m in self._mesures.items() if maintenant - m["vu"] > regles["hors_ligne_apres_s"]]:
                del self._mesures[zone]
                log.info("mesure de %s périmée : aucune télémétrie depuis %s s", zone, regles["hors_ligne_apres_s"])
            self._recalculer()
            self._reponses_automatiques(maintenant)
            self._notifier_si_change()

    def _reponses_automatiques(self, maintenant: float) -> None:
        """Envoie les réponses automatiques dont le délai de grâce est écoulé (constat n° 1).

        Pendant le délai, un Remote ID de la flotte qui arrive change la situation (ami ou
        violation) : la recommandation automatique est alors retirée et rien ne part.
        """
        for reco in list(self._recos.values()):
            if reco["_auto_a"] is None or maintenant < reco["_auto_a"] or self._hors_ligne(reco["zone"]):
                continue
            reco["_auto_a"] = None
            deja = any(c["recommandation"] == reco["id"] for c in self._commandes.values())
            if not reco["_executee"] and not deja:  # l'opérateur a pu cliquer pendant le délai
                self._envoyer(reco, automatique=True)

    # ------------------------------------------------------------------ décision par zone

    def _recalculer(self) -> None:
        heure = self._heure()
        for zone in self.config["zones"]:
            if zone in self._pire and self._hors_ligne(zone):
                # Constat n° 7 : capteur hors ligne. La zone garde son dernier état connu (on ne
                # masque pas une alerte parce que le capteur s'est tu), mais aucune nouvelle
                # décision n'est prise sur des données figées : pas de recommandation, pas de commande.
                continue
            drones: list[dict] = []
            mesure = self._mesures.get(zone)
            score = mesure["score"] if mesure else None
            rids = sorted(self._rids[zone])
            if rids:
                sorties = [(rid, decider({"zone": zone, "score": score, "rid": rid, "heure": heure}, self.config))
                           for rid in rids]
            else:
                sorties = [(None, decider({"zone": zone, "score": score, "rid": None, "heure": heure}, self.config))]
            pire = pire_sortie([s for _, s in sorties])

            for rid, sortie in sorties:
                if rid is None and sortie["couleur"] == VERT:
                    continue  # rien dans la zone
                drones.append({"id": None if rid in (None, RID_INCONNU) else rid,
                               "zone": zone, "statut": sortie["statut"]})

            avant = self._pire.get(zone)
            self._pire[zone] = pire
            if avant is None or avant["statut"] != pire["statut"]:
                type_ = EVENEMENT_PAR_STATUT.get(pire["statut"])
                if type_:
                    self._evt(type_, zone, pire["justification"])
            self._drones_zone[zone] = drones
            self._gerer_incident(zone, pire)
        self._drones = sorted((d for liste in self._drones_zone.values() for d in liste),
                              key=lambda d: (d["zone"], d["id"] or ""))

    # ------------------------------------------------------------------ incidents (backbone, section 7)

    def _gerer_incident(self, zone: str, sortie: dict) -> None:
        incident = self._incidents.get(zone)

        if sortie["couleur"] not in (ORANGE, ROUGE):
            if incident:  # retour au vert ou au bleu : l'incident se termine
                for reco_id in [r for r, v in self._recos.items() if v["incident"] == incident["id"]]:
                    del self._recos[reco_id]
                incident["etat"] = "CLOS"
                del self._incidents[zone]
                self._evt("INCIDENT_CLOS", zone, f"{incident['id']} clos : la zone est revenue en {sortie['couleur']}")
                self._arret_a_la_cloture(zone, incident["id"])
            return

        if not incident:
            incident = {"id": self._nouvel_id("I"), "zone": zone, "etat": "OUVERT", "reco": None}
            self._incidents[zone] = incident

        signature = (sortie["statut"], tuple(sortie["actions"]), sortie["mode"])
        reco = self._recos.get(incident["reco"]) if incident["reco"] else None
        if reco and reco["_signature"] == signature:
            # Même situation : on met à jour le risque et la justification sans nouvelle reco.
            reco["risque"], reco["justification"] = sortie["risque"], sortie["justification"]
            return

        if reco:  # la situation a changé : l'ancienne recommandation est remplacée
            del self._recos[reco["id"]]
        reco = {
            "id": self._nouvel_id("R"), "incident": incident["id"], "zone": zone,
            "statut": sortie["statut"], "risque": sortie["risque"], "actions": list(sortie["actions"]),
            "mode": sortie["mode"], "justification": sortie["justification"],
            "_signature": signature, "_executee": False, "_auto_a": None,
        }
        self._recos[reco["id"]] = reco
        incident["reco"] = reco["id"]
        incident["etat"] = "RECOMMANDE"
        texte = f"{reco['id']} : {', '.join(reco['actions'])}"
        if reco["mode"] == "automatique":
            # Constat n° 1 : la télémétrie peut arriver avant le Remote ID d'un drone ami. Sans
            # aucun Remote ID dans la zone, on attend `delai_grace_auto_s` avant d'agir ; un
            # Remote ID UNKNOWN déjà reçu confirme l'intrus : la réponse part tout de suite.
            delai = 0 if self._rids[zone] else self.config["regles"]["delai_grace_auto_s"]
            if delai > 0:
                reco["_auto_a"] = self._maintenant() + delai
                texte += f" · réponse automatique dans {delai:g} s si aucun Remote ID ami n'arrive"
            self._evt("RECOMMANDATION", zone, texte)
            if delai <= 0:
                self._envoyer(reco, automatique=True)
            return
        self._evt("RECOMMANDATION", zone, texte)

    # ------------------------------------------------------------------ « Exécuter » (backbone, section 6)

    def executer(self, reco_id: str) -> bool:
        """Clic sur « Exécuter » dans le twin. Retourne True si une commande est partie."""
        with self._verrou:
            reco = self._recos.get(reco_id)
            if reco is None or reco["_executee"]:
                self._rejeter("twin", f"exécution refusée : recommandation {reco_id} inconnue ou terminée")
                self._notifier_si_change()
                return False
            if any(c["recommandation"] == reco_id and c["statut"] == "envoyee"
                   for c in self._commandes.values()):
                return False  # double clic : une commande est déjà en attente d'accusé
            if self._hors_ligne(reco["zone"]):
                # Constat n° 7 : la décision reposerait sur des données figées, et la commande
                # ne pourrait pas atteindre le noeud. Elle reprend dès le retour du capteur.
                self._rejeter("twin", f"exécution de {reco_id} suspendue : capteur "
                                      f"{self._noeud_de(reco['zone'])} hors ligne, données figées", reco["zone"])
                self._notifier_si_change()
                return False
            self._envoyer(reco, automatique=False)
            self._notifier_si_change()
            return True

    def on_message_twin(self, message: object) -> bool:
        """Traite un message reçu du twin par WebSocket."""
        with self._verrou:
            try:
                genre, valeur = valider_message_twin(message, self.config)
            except Rejet as rejet:
                self._rejeter("twin", rejet.raison)
                self._notifier_si_change()
                return False
        if genre == "arreter":
            return self.arreter(valeur)
        return self.executer(valeur)

    # ------------------------------------------------------------------ « Arrêter la dissuasion » (constat n° 5)

    def arreter(self, zone: str) -> bool:
        """Bouton « Arrêter la sirène et le projecteur » du twin. True si la commande `stop` est partie."""
        with self._verrou:
            noeud = self._noeud_de(zone)
            if self.config["actions"].get(ACTION_ARRET, {}).get("cible") != noeud:
                self._rejeter("twin", f"arrêt refusé : aucune dissuasion physique en {zone}", zone)
            elif self._noeuds[noeud]["etat"] == "offline":
                self._rejeter("twin", f"arrêt refusé : {noeud} hors ligne", zone)
            elif any(c["_noeud"] == noeud and c["_actions"] == [ACTION_ARRET] and c["statut"] == "envoyee"
                     for c in self._commandes.values()):
                return False  # double clic : un arrêt est déjà en attente d'accusé
            else:
                parti = self._envoyer_arret(noeud, zone, "demandé par l'opérateur")
                self._notifier_si_change()
                return parti
            self._notifier_si_change()
            return False

    def _arret_a_la_cloture(self, zone: str, incident_id: str) -> None:
        """Clôture d'un incident qui avait déclenché sirène ou projecteur : `stop` automatique,
        sauf si une autre zone du même noeud en a encore besoin (sirène et projecteur sont
        uniques sur l'ESP32)."""
        actives = self._dissuasion.get(self._noeud_de(zone))
        if not actives or zone not in actives:
            return
        if actives == {zone}:
            # La zone reste dans la liste jusqu'à l'accusé du `stop` : si l'arrêt échoue,
            # le twin garde le bouton pour réessayer.
            self._envoyer_arret(self._noeud_de(zone), zone, f"clôture de {incident_id}")
        else:
            actives.discard(zone)

    def _envoyer_arret(self, noeud: str, zone: str, motif: str) -> bool:
        commande = self._creer_commande(None, noeud, zone, [ACTION_ARRET])
        self.journal.commande_envoyee(commande["id"], int(commande["_envoi"]), None, zone, [ACTION_ARRET],
                                      "envoyee", motif)
        self._evt("COMMANDE_ENVOYEE", zone, f"{commande['id']} : arrêt de la sirène et du projecteur ({motif})")
        return self._publier_commande(commande)

    def _commande_terrain(self, reco: dict) -> tuple[str | None, str | None, list[str]]:
        """Construit la partie « terrain » d'une recommandation : (noeud, zone, actions).

        - Seules les actions dont la cible est le noeud de la zone sont envoyées (le reste reste
          chez l'opérateur).
        - La commande vise la zone de la recommandation exécutée, servo compris (constat n° 4) :
          l'opérateur obtient ce que la carte affiche. Une autre zone en alerte a sa propre
          recommandation.
        - Une action interdite dans la zone n'est jamais envoyée (défense en profondeur :
          decider() les retire déjà).
        """
        zone = reco["zone"]
        noeud = self._noeud_de(zone)
        interdites = set(self.config["zones"][zone]["actions_interdites"])
        actions = [a for a in reco["actions"]
                   if self.config["actions"][a]["cible"] == noeud and a not in interdites]
        if not actions:
            return None, None, []
        return noeud, zone, actions

    def _creer_commande(self, reco_id: str | None, noeud: str | None, zone: str | None,
                        actions: list[str]) -> dict:
        commande = {"id": self._nouvel_id("C"), "recommandation": reco_id, "statut": "envoyee",
                    "delai_ms": None, "_envoi": self._maintenant(), "_zone": zone, "_actions": actions,
                    "_noeud": noeud}
        self._commandes[commande["id"]] = commande
        self._ordre_commandes.append(commande["id"])
        return commande

    def _publier_commande(self, commande: dict) -> bool:
        """Publie la commande sur `<prefixe>/<noeud>/cmd`. En cas d'échec : statut `echec` tout de suite."""
        charge = {"id": commande["id"], "type": "action", "zone": commande["_zone"],
                  "actions": commande["_actions"], "ts": int(commande["_envoi"])}
        try:
            parti = self._publier(f"{self.prefixe}/{commande['_noeud']}/cmd", charge, 1)
        except Exception:
            log.exception("publication de %s impossible", commande["id"])
            parti = False
        if not parti:
            self._echec(commande, "broker injoignable : commande non envoyée")
        return parti

    def _envoyer(self, reco: dict, automatique: bool) -> None:
        maintenant = self._maintenant()
        incident = self._incidents.get(reco["zone"])
        noeud, zone, actions = self._commande_terrain(reco)
        commande = self._creer_commande(reco["id"], noeud, zone, actions)
        origine = "automatique" if automatique else "validée par l'opérateur"

        if noeud is None:  # actions réservées à l'opérateur : rien à envoyer sur le terrain
            commande.update(statut="executee", delai_ms=0)
            self.journal.commande_envoyee(commande["id"], int(maintenant), reco["id"], reco["zone"],
                                          reco["actions"], "executee", "actions opérateur")
            self._evt("COMMANDE_ENVOYEE", reco["zone"],
                      f"{commande['id']} pour {reco['id']} ({origine}) : actions opérateur {', '.join(reco['actions'])}")
            self._evt("ACK_OK", reco["zone"], f"{commande['id']} : aucune commande terrain à exécuter")
            reco["_executee"] = True
            if incident:
                incident["etat"] = "EXECUTE"
            return

        self.journal.commande_envoyee(commande["id"], int(maintenant), reco["id"], zone, actions, "envoyee")
        self._evt("COMMANDE_ENVOYEE", zone,
                  f"{commande['id']} pour {reco['id']} ({origine}) : {', '.join(actions)}")
        if incident:
            incident["etat"] = "ENVOYE"
        self._publier_commande(commande)

    def _echec(self, commande: dict, detail: str) -> None:
        commande.update(statut="echec")
        reco = self._recos.get(commande["recommandation"])
        incident = self._incidents.get(reco["zone"]) if reco else None
        if incident:
            incident["etat"] = "ECHEC"
        self.journal.commande_resultat(commande["id"], "echec", None, detail)
        self._evt("ACK_ECHEC", commande["_zone"] or (reco["zone"] if reco else None),
                  f"{commande['id']} : {detail}")

    # ------------------------------------------------------------------ accusés de réception

    def _ack(self, msg: dict, noeud: str) -> None:
        ack = valider_ack(msg)
        commande = self._commandes.get(ack["id"])
        if commande is None:
            raise Rejet(f"accusé pour une commande inconnue ({ack['id']})")
        if commande["_noeud"] != noeud:
            raise Rejet(f"accusé de {noeud} pour une commande destinée à {commande['_noeud']}")
        self._vivant(noeud)
        self.journal.ack(int(self._maintenant()), ack["id"], ack["ok"], ack["detail"])
        if commande["statut"] == "executee":
            return  # doublon (QoS 1 peut livrer deux fois)
        reco = self._recos.get(commande["recommandation"])
        incident = self._incidents.get(reco["zone"]) if reco else None
        zone = commande["_zone"]
        if ack["ok"]:
            delai = int((self._maintenant() - commande["_envoi"]) * 1000)
            tardif = commande["statut"] == "echec"
            commande.update(statut="executee", delai_ms=delai)
            self.journal.commande_resultat(commande["id"], "executee", delai, ack["detail"])
            self._evt("ACK_OK", zone, f"{commande['id']} exécutée en {delai} ms" + (" (accusé tardif)" if tardif else ""))
            if reco:
                reco["_executee"] = True
            if incident:
                incident["etat"] = "EXECUTE"
            self._suivre_dissuasion(commande)
        elif commande["statut"] == "envoyee":
            self._echec(commande, f"refusée par l'ESP32 : {ack['detail'] or 'sans détail'}")

    def _suivre_dissuasion(self, commande: dict) -> None:
        """Retient les zones où sirène ou projecteur tournent, pour le bouton d'arrêt du twin."""
        noeud, actions = commande["_noeud"], set(commande["_actions"])
        if ACTION_ARRET in actions:
            self._dissuasion.pop(noeud, None)
        elif actions & ACTIONS_DISSUASION:
            self._dissuasion.setdefault(noeud, set()).add(commande["_zone"])

    # ------------------------------------------------------------------ message d'état (backbone, section 10)

    def etat(self) -> dict:
        with self._verrou:
            return self._construire_etat()

    def _construire_etat(self) -> dict:
        recos = [{k: v for k, v in r.items() if not k.startswith("_")}
                 for r in sorted(self._recos.values(), key=lambda r: int(r["id"][1:])) if not r["_executee"]]
        commandes = [{k: c[k] for k in ("id", "recommandation", "statut", "delai_ms")}
                     for c in (self._commandes[i] for i in self._ordre_commandes[-NB_COMMANDES_AFFICHEES:])]
        return {
            "type": "etat",
            "ts": int(self._maintenant()),
            "zones": {z: {"couleur": s["couleur"], "statut": s["statut"], "risque": s["risque"]}
                      for z, s in self._pire.items()},
            "drones": [dict(d) for d in self._drones],
            "flotte": {d: dict(p) for d, p in self._flotte.items()},
            "noeuds": {n: e["etat"] for n, e in sorted(self._noeuds.items())},
            "recommandations": recos,
            "commandes": commandes,
            "journal": self.journal.derniers_evenements(NB_EVENEMENTS_AFFICHES),
            # Constat n° 8 : valeurs des capteurs de chaque zone qui a une mesure valide.
            "mesures": {z: {k: round(m[k], 2) for k in ("son", "rf", "score")}
                        for z, m in sorted(self._mesures.items())},
            # Constat n° 5 : zones où sirène ou projecteur ont été déclenchés et pas encore arrêtés.
            "dissuasion": sorted(z for zones in self._dissuasion.values() for z in zones),
        }

    def _notifier_si_change(self) -> None:
        etat = self._construire_etat()
        signature = json.dumps({k: v for k, v in etat.items() if k != "ts"}, sort_keys=True)
        if signature != self._dernier_etat:
            self._dernier_etat = signature
            if self.sur_changement:
                try:
                    self.sur_changement(etat)
                except Exception:
                    log.exception("diffusion de l'état impossible")
