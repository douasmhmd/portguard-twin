# Matrice de tests PortGuard Twin

> Rédaction et collecte des preuves : P1 (Salma) · Exécution de bout en bout : P4 (Mohamed) · Chaque membre teste son bloc.
> Les identifiants d'exigences (E1, E2…) doivent correspondre au chapitre « conception » du rapport.
> Les résultats attendus suivent [`docs/backbone.md`](../docs/backbone.md). Chaque preuve est enregistrée dans `tests/preuves/` sous le nom `T<n>_<description>.png` (ou `.log`, `.mp4`).

| ID | Exigence | Test | Résultat attendu | Observé | Preuve | Resp. |
|---|---|---|---|---|---|---|
| T1 | E1 | **Nominal** : intrus sans Remote ID sur Z2 (silos) | Z2 rouge en moins de 2 s, Exécuter, servo à 90° et sirène dans Wokwi, `ack` affiché | | | P4 |
| T2 | E3 | Cas spécifique : B2 (`D6`, patrouille) en montant Z2 | Drone bleu (ami), aucune alarme | | | P3 |
| T3 | E3 | Cas spécifique : B2 (`D6`) en montant Z1, zone ATEX | Orange (violation), recommandation « alerte PC + retour à la base » | | | P3 |
| T4 | E3 | Cas spécifique : son fort, RF faible sur Z2 | Suspect (orange), vérification caméra, pas de sirène | | | P3 |
| T5 | — | Cas spécifique : intrus sur Z4 (passagers) | Recommandation **sans sirène** | | | P3 |
| T6 | E6 | Commande invalide : JSON malformé, zone inconnue, action non autorisée, seuil hors de 0 à 1 | Commande rejetée, `ack` à `false`, entrée au journal | | | P2 + P3 |
| T7 | — | Donnée incohérente : score > 1, score différent de 0,5 son + 0,5 rf, capteur figé pendant 60 s | Donnée rejetée, événement `DONNEE_REJETEE` | | | P2 + P3 |
| T8 | E2, E4 | Perte réseau : broker coupé pendant une détection rouge | Alarme locale maintenue, nœud « hors ligne » en moins de 30 s, zones figées sur leur dernier état et « Exécuter » suspendu, reconnexion automatique | | | P2 |
| T9 | E5 | Redémarrage : reset de l'ESP32 | Seuils et état restaurés depuis la NVS en moins de 15 s | | | P2 |
| T10 | — | Logique de décision : `pytest tests/` | Les 15 cas de référence passent | | | P3 |
