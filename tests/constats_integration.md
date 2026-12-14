# Constats des premiers tests de bout en bout (twin, P4)

> Tests du 12/12/2026 : broker local, moteur de Ziyad, nœuds virtuels et `engine/outils/faux_esp32.py`, page du twin pilotée dans un navigateur.
> Ce qui marche : scénario de la règle d'or (intrus Z2 → Exécuter → commande → `ack` affiché en **320 ms**), violation, suspect, échec d'`ack` après 3 s avec bouton « Réessayer », nœud hors ligne, zone passagers sans sirène.
> Ce qui suit est à transformer en issues GitHub. Aucun de ces points n'a été corrigé dans le code d'un autre membre.

## Suivi (14/12/2026)

Ziyad étant pris, Mohamed a repris la partie moteur sur la branche `feat/moteur-constats`. Chaque correction est couverte par `tests/test_constats.py`.

| # | État | Correction |
|---|---|---|
| 1 | Corrigé | Délai de grâce `delai_grace_auto_s` (3 s, dans `port_config.json`) avant une réponse automatique quand la zone n'a aucun Remote ID ; immédiate si `UNKNOWN` ; le délai repart au retour d'un nœud. Backbone, section 7 |
| 2 | Corrigé (Omar, PR #4) | Boutons en bascule, Remote ID republié toutes les 3 s |
| 3 | Corrigé | Mesure retirée après `hors_ligne_apres_s` sans télémétrie de la zone. Backbone, section 5 |
| 4 | Corrigé | La commande vise la zone de la recommandation, servo compris. Backbone, section 6 ; contrat v0.5 |
| 5 | Corrigé | Message twin `arreter`, commande `stop`, `stop` automatique à la clôture, champ `dissuasion` de l'état, bouton dans le twin. Backbone, sections 6 et 10 |
| 6 | Corrigé | Justification « risque 0,45 sous le seuil d'intrus 0,5 » au lieu de « < » |
| 7 | Corrigé | Zones d'un nœud hors ligne figées sur leur dernier état, sans nouvelle décision ; « Exécuter » refusé (bouton « Exécution suspendue » dans le twin). Backbone, section 5 |
| 8 | Corrigé | Champ `mesures` dans l'état ; le twin affiche « Son · RF · score » |

À valider par Omar : le contrat v0.5 (zone de `cmd`, commande `stop`), sans changement côté firmware.

## Constats d'origine (12/12/2026)

| # | Constat | Impact en démo | Proposition | Pour |
|---|---|---|---|---|
| 1 | **La réponse automatique de Z1 part avant que le Remote ID arrive.** La télémétrie arrive avant le message `rid`, donc le moteur voit d'abord un intrus sans Remote ID et déclenche sirène et projecteur. Observé : D6 sur Z1 a d'abord provoqué la commande automatique C2, puis la violation. | Fausse alarme sirène sur le terminal énergie, même pour D1 qui y est autorisé. | Délai de grâce d'environ 1 s (ou `rid_validite_s`) avant une réponse **automatique** sans Remote ID. À ajouter au backbone, section 5, puis au moteur. | Ziyad, validation de l'équipe |
| 2 | **Un Remote ID envoyé une seule fois expire après 5 s.** Le squelette du firmware publie le Remote ID à l'appui du bouton. Ensuite le drone ami redevient « sans Remote ID », donc intrus. | Un drone ami devient intrus après 5 s, avec sirène automatique sur Z1. | Boutons B1 à B3 **en bascule** : un appui active la diffusion du Remote ID (republiée toutes les 3 s, affichée sur l'OLED), un second appui l'arrête. C'est ce que font déjà le faux ESP32 et les nœuds virtuels. | Omar |
| 3 | **La dernière mesure d'une zone n'expire pas tant que le nœud est en ligne.** Une zone qui ne reçoit plus de télémétrie garde sa couleur. | Zone bloquée en rouge. Sans risque avec le vrai firmware, qui envoie un signal de vie pour ses 3 zones toutes les 10 s, mais fragile. | Mesure considérée périmée après `hors_ligne_apres_s` (30 s) sans mise à jour de la zone. | Ziyad |
| 4 | **Le servo change la zone de toute la commande.** Pour un intrus sur Z4 alors que Z1 avait un risque plus élevé, la commande C4 est partie avec `zone: Z1` et les actions `servo, led` de Z4. | La LED et la caméra visent Z1 alors que la recommandation concerne Z4. | Appliquer la règle « le servo vise la zone au risque le plus élevé » au servo seulement, par exemple avec deux commandes (servo, puis actions de la zone). À préciser dans le backbone, section 6. | Ziyad, validation d'Omar |
| 5 | **Aucune commande `stop` n'est jamais envoyée, et l'opérateur ne peut pas arrêter la dissuasion.** Une fois la sirène déclenchée, rien ne l'arrête quand l'incident est clos. | La sirène sonne jusqu'à l'acquittement local (B4) ; impossible de réarmer proprement une zone pendant la démo. | Ajouter au contrat un second message twin → moteur : `{"type": "arreter", "zone": "Z2"}`. Le moteur le valide et publie `{"type": "action", "zone": "Z2", "actions": ["stop"]}`. Envoyer aussi `stop` à la clôture d'un incident qui avait déclenché sirène ou projecteur. Le bouton « Arrêter la dissuasion » sera ajouté au twin dès que le moteur accepte ce message. | Ziyad (moteur, contrat), Mohamed (bouton), validation d'Omar |
| 6 | **Le caractère « < » devient « ? » dans le journal** (filtre anti-injection du journal), par exemple « risque 0,41 ? 0,5 ». | Cosmétique. | Écrire « sous le seuil 0,5 » dans la justification, ou accepter « < » dans le filtre : le twin insère tout le texte avec `textContent`, sans risque d'injection. | Ziyad |
| 7 | **Quand un capteur passe hors ligne, ses zones gardent leur dernier état et leurs recommandations restent exécutables.** Testé : `esp01` coupé brutalement, le broker publie bien le LWT (« hors ligne » immédiat), mais Z2 reste « Intrus » avec un bouton Exécuter actif. | L'opérateur décide sur des données figées. Le twin l'affiche maintenant (zones grisées, « capteur hors ligne », avertissement sur la recommandation), mais c'est au moteur de trancher. | Dans le moteur : zones d'un nœud hors ligne en statut « inconnu » (gris) et recommandations suspendues. À ajouter au backbone (sections 5 et 10). | Ziyad, validation de l'équipe |
| 8 | **Le message d'état ne contient pas les valeurs des capteurs** (son, RF, score) : elles n'apparaissent que dans le texte du journal. | Le jury ne voit pas que le jumeau reflète la télémétrie réelle. | Ajouter un champ optionnel `mesures` à l'état : `{"Z2": {"son": 0.8, "rf": 0.64, "score": 0.72}}`, construit à partir des mesures que le moteur garde déjà. **Le twin est déjà prêt** : il affiche « Son 80 % · RF 64 % · score 0,72 » dans chaque zone dès que le champ existe. | Ziyad, puis section 10 du backbone |

## Preuves associées

Captures dans `tests/preuves/`, toutes faites avec le **faux ESP32** (avant l'intégration du firmware Wokwi). À refaire avec Wokwi au jalon S4 :
- `prealable_T1a_intrus_Z2_avant_execution.png`
- `prealable_T1b_commande_executee_ack.png`
- `prealable_T3_violation_D6_Z1_suspect_Z5.png`
- `prealable_T6_T8_echec_ack_Z4_sans_sirene_virt01_hors_ligne.png`
- `prealable_T8_esp01_hors_ligne_zones_figees.png` (LWT de `esp01` après une coupure brutale)
- `prealable_T8b_commande_pendant_coupure_echec.png` (clic sur Exécuter pendant la coupure : commande C1 envoyée, échec affiché après 3 s, bouton « Réessayer »)

Après les corrections du 14/12/2026 (même banc, faux ESP32) :
- `prealable_C1_D1_sur_Z1_sans_fausse_alarme.png` (Remote ID de D1 arrivé 1 s après la télémétrie : Z1 « ami », aucune commande)
- `prealable_C5_bouton_arreter_la_sirene.png` (sirène déclenchée sur Z2 : bouton « Arrêter la sirène et le projecteur », valeurs des capteurs dans les zones)
- `prealable_C5_stop_automatique_a_la_cloture.png` (le drone part : incident clos, `stop` envoyé et acquitté sans clic)
- `prealable_C7_capteur_hors_ligne_execution_suspendue.png` (coupure brutale de l'ESP32 : zones figées, bouton « Exécution suspendue », exécution refusée par le moteur ; remplace `prealable_T8b`)
