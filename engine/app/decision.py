"""Règles de décision PortGuard Twin (P3).

Les valeurs (seuils, criticités, matrice d'accès) viennent de config/port_config.json.
Aucune valeur ne doit être écrite en dur ici.
"""


def classer(rid, zone, heure, config):
    """Statut du drone : 'ami', 'violation', 'inconnu' (Remote ID absent ou inconnu).

    - rid dans drones_autorises, zone autorisée, créneau respecté -> 'ami'
    - rid dans drones_autorises mais hors de ses droits            -> 'violation'
    - sinon                                                         -> 'inconnu'
    """
    raise NotImplementedError  # TODO P3


def risque(score, zone, config):
    """Risque = score de détection x criticité de la zone."""
    raise NotImplementedError  # TODO P3


def recommander(statut, valeur_risque, zone, config):
    """Recommandation adaptée à la zone : actions + justification lisible par l'opérateur.

    Exemple de justification : "son 0,78 · RF 0,66 · sans Remote ID · zone silos (criticité 0,9)"
    """
    raise NotImplementedError  # TODO P3
