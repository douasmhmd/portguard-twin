"""Règles de décision PortGuard Twin (P3 · Ziyad).

Spécification : docs/backbone.md, section 5.
Contrôle : `pytest tests/` doit faire passer les 15 cas de tests/cas_reference.json.

Règle absolue : aucune valeur métier en dur ici. Seuils, criticités, réponses et
droits d'accès viennent tous de config/port_config.json (paramètre `config`).
Seuls les identifiants de la table du backbone (noms de statuts, de couleurs et
l'action `journaliser` du cas « ami ») sont des constantes de ce module.
"""
from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal

# Identifiants fixés par le backbone (sections 5 et 11).
CALME, AMI, VIOLATION, SUSPECT, INTRUS = "calme", "ami", "violation", "suspect", "intrus"
VERT, BLEU, ORANGE, ROUGE = "VERT", "BLEU", "ORANGE", "ROUGE"
RID_INCONNU = "UNKNOWN"
ACTION_AMI = "journaliser"

# Gravité des couleurs : sert à garder la pire sortie d'une zone (backbone, section 5).
GRAVITE = {VERT: 0, BLEU: 1, ORANGE: 2, ROUGE: 3}


def fmt(valeur: float) -> str:
    """Nombre à la française pour les justifications : 0.72 -> '0,72', 0.9 -> '0,9'."""
    texte = f"{float(valeur):.2f}".rstrip("0").rstrip(".")
    return (texte or "0").replace(".", ",")


def calculer_risque(score: float | None, criticite: float) -> float:
    """Risque = score × criticité, arrondi à 2 décimales (demi vers le haut).

    Le calcul passe par Decimal : 0,6 × 0,95 donne bien 0,57 et pas 0,5700000000000001,
    et un 0,495 est arrondi à 0,50 (donc compté dans le seuil d'intrus de 0,5).
    """
    if score is None:
        return 0.0
    produit = Decimal(str(score)) * Decimal(str(criticite))
    return float(produit.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))


def _minutes(hhmm: str) -> int:
    heures, minutes = hhmm.split(":")
    return int(heures) * 60 + int(minutes)


def dans_creneau(drone: dict, zone: str, heure: str) -> bool:
    """Vrai si le drone a le droit d'être dans la zone à cette heure (début inclus, fin exclue).

    Sans créneau déclaré pour la zone, aucune restriction horaire. Un créneau qui
    passe minuit (par exemple 22:00 à 06:00) est géré.
    """
    creneau = drone.get("creneaux", {}).get(zone)
    if not creneau:
        return True
    debut, fin, maintenant = _minutes(creneau[0]), _minutes(creneau[1]), _minutes(heure)
    if debut <= fin:
        return debut <= maintenant < fin
    return maintenant >= debut or maintenant < fin


def _sortie(zone, statut, couleur, risque, actions, mode, justification, config) -> dict:
    """Assemble la sortie et retire toute action interdite dans la zone (garde-fou)."""
    interdites = set(config["zones"][zone]["actions_interdites"])
    return {
        "zone": zone,
        "statut": statut,
        "couleur": couleur,
        "risque": risque,
        "actions": [a for a in actions if a not in interdites],
        "mode": mode,
        "justification": justification,
    }


def decider(entree: dict, config: dict) -> dict:
    """Décide du statut d'une zone. Fonction pure : aucun état, aucun accès réseau.

    entree = {"zone": "Z2", "score": 0.72 ou None, "rid": "D6" | "UNKNOWN" | None, "heure": "14:00"}

    Retourne :
    {"zone", "statut", "couleur", "risque", "actions", "mode", "justification"}

    Règles, dans l'ordre (la première qui s'applique gagne) :
      R1 pas de présence                      -> calme     / VERT
      R2 drone de la flotte, dans ses droits  -> ami       / BLEU
      R3 drone de la flotte, hors de ses droits -> violation / ORANGE
      R4 sinon, risque >= seuil_intrus        -> intrus    / ROUGE
      R5 sinon                                -> suspect   / ORANGE
    """
    zone = entree["zone"]
    zones = config["zones"]
    if zone not in zones:
        raise ValueError(f"zone inconnue : {zone!r}")
    regles = config["regles"]
    conf_zone = zones[zone]
    flotte = config["drones"]

    score = entree.get("score")
    rid = entree.get("rid")
    heure = entree["heure"]

    nom = f"{zone} {conf_zone['nom']}"
    criticite = conf_zone["criticite"]
    risque = calculer_risque(score, criticite)
    texte_score = f"score {fmt(score)}" if score is not None else "aucun score"

    # R1 : pas de présence (score sous le seuil de détection ou absent, et pas de Remote ID).
    if rid is None and (score is None or score < regles["seuil_detection"]):
        detail = f"score {fmt(score)}" if score is not None else "aucun score"
        return _sortie(
            zone, CALME, VERT, 0.0, [], "aucun",
            f"{detail} sous le seuil de détection {fmt(regles['seuil_detection'])}, "
            f"pas de Remote ID · {nom}",
            config,
        )

    if rid in flotte:
        drone = flotte[rid]
        libelle = f"{rid} ({drone['nom']})"
        zone_ok = zone in drone["zones_autorisees"]
        creneau_ok = dans_creneau(drone, zone, heure)

        # R2 : drone de la flotte dans ses droits.
        if zone_ok and creneau_ok:
            return _sortie(
                zone, AMI, BLEU, 0.0, [ACTION_AMI], "journal",
                f"{libelle} autorisé en {nom} · {texte_score} · journalisation",
                config,
            )

        # R3 : drone de la flotte hors de ses droits (zone interdite ou hors créneau).
        if not zone_ok:
            motif = f"{libelle} hors de ses zones autorisées : {nom}"
        else:
            debut, fin = drone["creneaux"][zone]
            motif = f"{libelle} hors de son créneau {debut}-{fin} en {zone} (il est {heure})"
        return _sortie(
            zone, VIOLATION, ORANGE, risque, config["reponse_violation"], "validation",
            f"{motif} · {texte_score} · risque {fmt(risque)}",
            config,
        )

    # Ici : Remote ID inconnu (UNKNOWN), absent, ou valeur hors flotte traitée par prudence
    # comme inconnue. Le moteur rejette en amont les valeurs hors flotte (backbone, section 8).
    origine = "Remote ID inconnu" if rid is not None else "sans Remote ID"
    base = f"{texte_score} · {origine} · {nom} (criticité {fmt(criticite)})"

    # R4 : risque au-dessus du seuil d'intrus -> réponse de la zone, dans le mode de la zone.
    if risque >= regles["seuil_intrus"]:
        return _sortie(
            zone, INTRUS, ROUGE, risque, conf_zone["reponse_intrus"], conf_zone["mode"],
            f"{base} · risque {fmt(risque)} ≥ {fmt(regles['seuil_intrus'])}",
            config,
        )

    # R5 : présence détectée mais risque faible -> vérification.
    return _sortie(
        zone, SUSPECT, ORANGE, risque, conf_zone["reponse_suspect"], "validation",
        # « sous le seuil » plutôt que « < » : le journal remplace « < » par « ? » (constat n° 6).
        f"{base} · risque {fmt(risque)} sous le seuil d'intrus {fmt(regles['seuil_intrus'])}",
        config,
    )


def pire_sortie(sorties: list[dict]) -> dict:
    """Parmi plusieurs sorties d'une même zone, garde la plus grave (ROUGE > ORANGE > BLEU > VERT).

    À gravité égale, le risque le plus élevé l'emporte (backbone, section 5).
    """
    return max(sorties, key=lambda s: (GRAVITE[s["couleur"]], s["risque"]))
