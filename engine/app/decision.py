"""Règles de décision PortGuard Twin (P3 · Ziyad).

Spécification : docs/backbone.md, section 5.
Contrôle : `pytest tests/` doit faire passer les 15 cas de tests/cas_reference.json.

Règle absolue : aucune valeur métier en dur ici. Seuils, criticités, réponses et
droits d'accès viennent tous de config/port_config.json (paramètre `config`).
"""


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
    raise NotImplementedError("TODO P3 : implémenter la table de décision (backbone.md, section 5)")
