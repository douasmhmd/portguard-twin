"""Moteur PortGuard Twin (P3) : état des zones, incidents, recommandations, commandes.

Ce module ne touche ni au réseau ni à l'horloge système directement : le broker est
représenté par la fonction `publier` et le temps par `horloge`. Cela permet de le tester
sans MQTT et avec une fausse horloge (tests/test_moteur.py).

Références : docs/backbone.md (sections 5 à 10) et docs/contrat_mqtt.md.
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
            self._recalculer()
            self._notifier_si_change()

    # ------------------------------------------------------------------ décision par zone

    def _recalculer(self) -> None:
        heure = self._heure()
        drones: list[dict] = []
        for zone in self.config["zones"]:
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
            self._gerer_incident(zone, pire)
        self._drones = sorted(drones, key=lambda d: (d["zone"], d["id"] or ""))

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
            "_signature": signature, "_executee": False,
        }
        self._recos[reco["id"]] = reco
        incident["reco"] = reco["id"]
        incident["etat"] = "RECOMMANDE"
        self._evt("RECOMMANDATION", zone, f"{reco['id']} : {', '.join(reco['actions'])}")
        if reco["mode"] == "automatique":
            self._envoyer(reco, automatique=True)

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
            self._envoyer(reco, automatique=False)
            self._notifier_si_change()
            return True

    def on_message_twin(self, message: object) -> bool:
        """Traite un message reçu du twin par WebSocket."""
        with self._verrou:
            try:
                reco_id = valider_message_twin(message)
            except Rejet as rejet:
                self._rejeter("twin", rejet.raison)
                self._notifier_si_change()
                return False
        return self.executer(reco_id)

    def _commande_terrain(self, reco: dict) -> tuple[str | None, str | None, list[str]]:
        """Construit la partie « terrain » d'une recommandation : (noeud, zone, actions).

        - Seules les actions dont la cible est un noeud sont envoyées (le reste reste chez l'opérateur).
        - Le servo vise la zone en alerte au risque le plus élevé (backbone, section 6).
        - Une action interdite dans la zone visée ou dans celle de la recommandation n'est jamais envoyée.
        """
        zones = self.config["zones"]
        actions = [a for a in reco["actions"] if self.config["actions"][a]["cible"] != "operateur"]
        if not actions:
            return None, None, []
        noeud = self.config["actions"][actions[0]]["cible"]
        actions = [a for a in actions if self.config["actions"][a]["cible"] == noeud]

        zone = reco["zone"] if zones[reco["zone"]]["source"] == noeud else None
        if "servo" in actions:
            en_alerte = [(z, s) for z, s in self._pire.items()
                         if s["couleur"] in (ORANGE, ROUGE) and zones[z]["source"] == noeud]
            if en_alerte:
                meilleure = max(en_alerte, key=lambda zs: (zs[1]["risque"], zs[0] == reco["zone"]))[0]
                if zone is None or self._pire[meilleure]["risque"] > self._pire.get(zone, {"risque": 0})["risque"]:
                    zone = meilleure
        if zone is None:
            return None, None, []
        interdites = set(zones[zone]["actions_interdites"]) | set(zones[reco["zone"]]["actions_interdites"])
        return noeud, zone, [a for a in actions if a not in interdites]

    def _envoyer(self, reco: dict, automatique: bool) -> None:
        maintenant = self._maintenant()
        incident = self._incidents.get(reco["zone"])
        noeud, zone, actions = self._commande_terrain(reco)
        commande = {"id": self._nouvel_id("C"), "recommandation": reco["id"], "statut": "envoyee",
                    "delai_ms": None, "_envoi": maintenant, "_zone": zone, "_actions": actions,
                    "_noeud": noeud}
        self._commandes[commande["id"]] = commande
        self._ordre_commandes.append(commande["id"])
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

        charge = {"id": commande["id"], "type": "action", "zone": zone, "actions": actions, "ts": int(maintenant)}
        self.journal.commande_envoyee(commande["id"], int(maintenant), reco["id"], zone, actions, "envoyee")
        self._evt("COMMANDE_ENVOYEE", zone,
                  f"{commande['id']} pour {reco['id']} ({origine}) : {', '.join(actions)}")
        if incident:
            incident["etat"] = "ENVOYE"
        try:
            parti = self._publier(f"{self.prefixe}/{noeud}/cmd", charge, 1)
        except Exception:
            log.exception("publication de %s impossible", commande["id"])
            parti = False
        if not parti:
            self._echec(commande, "broker injoignable : commande non envoyée")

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
        elif commande["statut"] == "envoyee":
            self._echec(commande, f"refusée par l'ESP32 : {ack['detail'] or 'sans détail'}")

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
