"""Chargement et vérification de config/port_config.json (P3).

La config est modifiée par pull request par plusieurs personnes : le moteur refuse de
démarrer si elle est incohérente, avec un message clair, plutôt que de planter en pleine démo.
"""
from __future__ import annotations

import json
from pathlib import Path


class ConfigInvalide(Exception):
    pass


def verifier_config(config: dict) -> dict:
    erreurs: list[str] = []
    actions, zones, drones = config.get("actions", {}), config.get("zones", {}), config.get("drones", {})
    for cle in ("regles", "actions", "zones", "drones", "reponse_violation"):
        if cle not in config:
            erreurs.append(f"clé manquante : {cle}")
    if erreurs:
        raise ConfigInvalide("; ".join(erreurs))

    for nom in ("poids_son", "poids_rf", "tolerance_score", "seuil_detection", "seuil_intrus",
                "lectures_confirmation", "rid_validite_s", "ack_timeout_s", "delai_grace_auto_s", "heartbeat_s",
                "hors_ligne_apres_s", "capteur_fige_apres_s"):
        if not isinstance(config["regles"].get(nom), (int, float)):
            erreurs.append(f"règle absente ou non numérique : {nom}")
    for action in config["reponse_violation"]:
        if action not in actions:
            erreurs.append(f"reponse_violation : action inconnue {action}")
    for zone, conf in zones.items():
        for cle in ("criticite", "source", "mode", "reponse_intrus", "reponse_suspect", "actions_interdites"):
            if cle not in conf:
                erreurs.append(f"{zone} : clé manquante {cle}")
        if not 0 <= conf.get("criticite", 0) <= 1:
            erreurs.append(f"{zone} : criticité hors de [0, 1]")
        if conf.get("mode") not in {"automatique", "validation"}:
            erreurs.append(f"{zone} : mode inconnu {conf.get('mode')!r}")
        for cle in ("reponse_intrus", "reponse_suspect"):
            for action in conf.get(cle, []):
                if action not in actions:
                    erreurs.append(f"{zone}.{cle} : action inconnue {action}")
    for drone, conf in drones.items():
        for zone in conf.get("zones_autorisees", []):
            if zone not in zones:
                erreurs.append(f"{drone} : zone autorisée inconnue {zone}")
        for zone in conf.get("creneaux", {}):
            if zone not in zones:
                erreurs.append(f"{drone} : créneau sur une zone inconnue {zone}")
    if erreurs:
        raise ConfigInvalide("port_config.json invalide : " + " ; ".join(erreurs))
    return config


def charger_config(chemin: str | Path) -> dict:
    return verifier_config(json.loads(Path(chemin).read_text(encoding="utf-8")))
