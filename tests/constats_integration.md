# Constats des premiers tests de bout en bout (twin, P4)

> Tests du 12/12/2026 : broker local, moteur de Ziyad, nœuds virtuels et `engine/outils/faux_esp32.py`, page du twin pilotée dans un navigateur.
> Ce qui marche : scénario de la règle d'or (intrus Z2 → Exécuter → commande → `ack` affiché en **320 ms**), violation, suspect, échec d'`ack` après 3 s avec bouton « Réessayer », nœud hors ligne, zone passagers sans sirène.
> Ce qui suit est à transformer en issues GitHub. Aucun de ces points n'a été corrigé dans le code d'un autre membre.

| # | Constat | Impact en démo | Proposition | Pour |
|---|---|---|---|---|
| 1 | **La réponse automatique de Z1 part avant que le Remote ID arrive.** La télémétrie arrive avant le message `rid`, donc le moteur voit d'abord un intrus sans Remote ID et déclenche sirène et projecteur. Observé : D6 sur Z1 a d'abord provoqué la commande automatique C2, puis la violation. | Fausse alarme sirène sur le terminal énergie, même pour D1 qui y est autorisé. | Délai de grâce d'environ 1 s (ou `rid_validite_s`) avant une réponse **automatique** sans Remote ID. À ajouter au backbone, section 5, puis au moteur. | Ziyad, validation de l'équipe |
| 2 | **Un Remote ID envoyé une seule fois expire après 5 s.** Le squelette du firmware publie le Remote ID à l'appui du bouton. Ensuite le drone ami redevient « sans Remote ID », donc intrus. | Un drone ami devient intrus après 5 s, avec sirène automatique sur Z1. | Boutons B1 à B3 **en bascule** : un appui active la diffusion du Remote ID (republiée toutes les 3 s, affichée sur l'OLED), un second appui l'arrête. C'est ce que font déjà le faux ESP32 et les nœuds virtuels. | Omar |
| 3 | **La dernière mesure d'une zone n'expire pas tant que le nœud est en ligne.** Une zone qui ne reçoit plus de télémétrie garde sa couleur. | Zone bloquée en rouge. Sans risque avec le vrai firmware, qui envoie un signal de vie pour ses 3 zones toutes les 10 s, mais fragile. | Mesure considérée périmée après `hors_ligne_apres_s` (30 s) sans mise à jour de la zone. | Ziyad |
| 4 | **Le servo change la zone de toute la commande.** Pour un intrus sur Z4 alors que Z1 avait un risque plus élevé, la commande C4 est partie avec `zone: Z1` et les actions `servo, led` de Z4. | La LED et la caméra visent Z1 alors que la recommandation concerne Z4. | Appliquer la règle « le servo vise la zone au risque le plus élevé » au servo seulement, par exemple avec deux commandes (servo, puis actions de la zone). À préciser dans le backbone, section 6. | Ziyad, validation d'Omar |
| 5 | **Aucune commande `stop` n'est jamais envoyée.** Une fois la sirène déclenchée, rien ne l'arrête quand l'incident est clos. | La sirène sonne jusqu'à l'acquittement local (B4). | Envoyer `stop` à la clôture d'un incident qui avait déclenché sirène ou projecteur, ou ajouter un bouton « Arrêter » dans le twin, ce qui demande une évolution du message twin → moteur. | Ziyad, Mohamed |
| 6 | **Le caractère « < » devient « ? » dans le journal** (filtre anti-injection du journal), par exemple « risque 0,41 ? 0,5 ». | Cosmétique. | Écrire « sous le seuil 0,5 » dans la justification, ou accepter « < » dans le filtre : le twin insère tout le texte avec `textContent`, sans risque d'injection. | Ziyad |

## Preuves associées

Captures dans `tests/preuves/`, toutes faites avec le **faux ESP32** (avant l'intégration du firmware Wokwi). À refaire avec Wokwi au jalon S4 :
- `prealable_T1a_intrus_Z2_avant_execution.png`
- `prealable_T1b_commande_executee_ack.png`
- `prealable_T3_violation_D6_Z1_suspect_Z5.png`
- `prealable_T6_T8_echec_ack_Z4_sans_sirene_virt01_hors_ligne.png`
