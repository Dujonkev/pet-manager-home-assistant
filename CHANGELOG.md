# Journal des versions

## 0.14.3 — application Android 2.4.1

- **Application Android 2.4.1** : blocage des redirections sur les requêtes authentifiées (`Bearer`), plafond mémoire sur les réponses HTTP et photos, fermeture garantie des connexions dans `loadPhoto()` et messages d'erreur Home Assistant plus clairs dans les widgets et le suivi de promenade.

## 0.14.2

- **Éditeur visuel** de la carte Pet Manager (`getConfigForm`).
- **Carte** : le bouton « Terminer la promenade » est masqué quand aucune balade n'est en cours.
- **Arrêt propre** : les minuteries d'actualisation sont annulées à l'arrêt de Home Assistant.

## 0.14.1

- **Photos privées et authentifiées** : les photos envoyées ne sont plus enregistrées dans `/config/www/pet_manager/` (accessible sans connexion via `/local/`). Elles sont déplacées automatiquement au démarrage vers `/config/pet_manager/` et servies par une nouvelle entité `image` authentifiée (utilisée par la carte Home Assistant). La suppression d'un animal depuis la page Intégrations supprime désormais aussi sa photo et son journal.
- **Événements système** : les résolutions de chemins sur disque liées aux photos s'exécutent uniquement dans l'exécuteur et plus sur la boucle d'événements.
- **Droits d'administration** : les actions `pet_manager.update_profile` et `pet_manager.delete_profile` sont désormais réservées aux administrateurs Home Assistant (`async_register_admin_service`).

## 0.14.0 — application Android 2.4

- **Son et lumière du collier dans l'appli** : boutons **Faire sonner** et **Lumière** sur la carte plein écran, pendant une promenade ou non, et sur la carte de l'accueil. Ils apparaissent quand un collier Tractive Plus est relié à l'animal.
- **Batterie du collier dans la bulle de l'animal**, sur la carte plein écran : verte, orange à 35 % et moins, rouge à 15 % et moins.
- **Écran « Retrouver »** : une flèche vers l'animal, la distance en grand, le son, la lumière et le suivi en direct du collier.
- **Alerte d'éloignement** : pendant une promenade suivie par le téléphone, il vibre quand l'animal est à plus de 50, 100 ou 200 m. Réglée sur 100 m au départ, elle se change ou se coupe dans les réglages de l'appli.
- **Lumière automatique la nuit** : pendant une promenade après le coucher du soleil, le collier s'éclaire quand l'animal est dans une zone de Home Assistant autre que la maison, et s'éteint quand il en sort ou à la fin. Se désactive dans les options.
- **Collier presque vide** : l'appli prévient avant de démarrer une promenade à 20 % de batterie ou moins.
- **Bouton « Sonner » dans la notification** de promenade, sans ouvrir l'appli.
- Nouvelle action `pet_manager.set_collar`, pour le son, la lumière et le suivi en direct du collier.

## 0.13.1

- **Home Assistant 2027** : la recherche du collier Tractive n'utilise plus une fonction que Home Assistant retire en 2027.8.
- **Reconfigurer** : l'intégration ne se recharge plus deux fois de suite après la modification.

## 0.13.0 — application Android 2.3

- **Carte à tout moment dans l'appli** : l'accueil montre où est l'animal grâce à son collier, même sans promenade. Un appui l'ouvre en plein écran.
- **Vue satellite** : photos aériennes de l'IGN (France), en un appui depuis la carte ou dans les réglages. Ailleurs, la carte garde les rues.
- **Zones de Home Assistant** sur la carte, avec leur nom et leur rayon. L'appli indique « Dans la zone Maison » ou la distance de la zone la plus proche. Le bouton **Zones** les masque.
- **Précision du collier** affichée autour de l'animal.
- Nouvelle action `pet_manager.get_map` : position des colliers et zones, avec ou sans promenade.

## 0.12.0 — application Android 2.2

- **Collier Tractive Plus** : un seul réglage relie la position, la batterie et l'activité du collier à l'animal (**Configurer → Collier Tractive Plus**).
- **Suivi en direct automatique** : il s'allume au départ de la promenade et s'éteint à la fin. S'il était déjà allumé, il n'est pas touché. Se désactive dans les options.
- **Carte en direct dans l'appli** : elle s'ouvre dès le départ, avec la position du téléphone, celle du collier, la distance entre les deux et le trajet. Zoom et déplacement au doigt.
- **Trajet suivi par le téléphone**, même écran éteint, avec une notification visible. Sans réseau, les positions sont gardées et envoyées plus tard.
- **Carte Home Assistant** : le plan d'une promenade en cours se met à jour tout seul et montre le collier.
- Nouvelle action `pet_manager.add_walk_points`, pour envoyer des positions à une promenade.

## 0.11.0 — application Android 2.1

- **Trois widgets pour l'écran d'accueil** :
  - **Mon animal** : dernière sortie, pipi et caca, chrono de la promenade, et boutons pour tout noter. Un appui sur la photo passe à l'animal suivant. Pour un chat qui ne sort pas : repas, eau et poids ;
  - **Prochains soins** de tous les animaux, retards en rouge, en clair ou en sombre ;
  - **Promenade** : un seul bouton pour démarrer ou terminer.
- Les widgets s'actualisent toutes les 15 minutes environ, à chaque action dans l'appli, ou avec leur bouton ↻. Hors ligne, ils gardent les dernières données et leur heure.
- **Ajout en un appui** : Réglages → « Widgets de l'écran d'accueil ».
- **Nouvelle icône** : un chien et un chat, compatible avec les icônes à thème d'Android 13 et plus.

## 0.10.3

- **Correction** : les repères Pipi / Selles affichent l'heure à la seconde. Deux repères de la même minute n'ont plus le même nom.

## 0.10.2

- **Correction** : le rappel quotidien des soins est arrêté proprement à l'arrêt de Home Assistant.
- Les tests tournent aussi sur la version actuelle de Home Assistant.

## 0.10.1

- **Correction** : le plan s'affiche de nouveau. OpenStreetMap renvoyait une image « Access blocked » à la place du fond de carte.

## 0.10.0

- **Deux nouveaux capteurs** : « Temps de promenade aujourd'hui » (promenade en cours comprise) et « Dernier repas ».
- **Carte modernisée** : bandeau coloré, promenade en cours mise en avant, textes et boutons plus grands, dernier repas et temps de promenade du jour.

## 0.9.1 — application Android 2.0

- **Nouveau design** : quatre onglets (Accueil, Santé, Stats, Journal), thème clair ou sombre, fiches qui remontent du bas de l'écran, et affichage qui ne passe plus sous la barre d'état d'Android 15.
- **Plan des promenades** : tracé GPS avec les pipis et cacas, pendant la promenade ou depuis le journal.
- **Statistiques** sur 7 ou 30 jours : temps de promenade, distance, besoins, nourriture et eau.
- **Santé** : courbe de poids, soins en retard signalés, historique, et carnet en français à partager avec le vétérinaire.
- **Journal** filtrable par type, avec modification des lignes (quantité, note, échéance, répétition).
- **Profil modifiable** : nom, espèce, race et date de naissance.
- **Notification de promenade** avec chrono et boutons Pipi / Caca, et raccourcis sur l'icône de l'appli.
- **Saisie rapide** : les dernières quantités sont proposées d'un appui.
- **Hors ligne** : l'appli s'ouvre avec les dernières données connues (chiffrées) et montre tout de suite les actions en attente.

## 0.9.0 — fiabilité, sécurité, calendrier, boutons et carte v2

### Fiabilité et sécurité
- **Verrou par animal et écritures temporisées** : protège les sauvegardes concurrentes et limite l'usure SD/SSD lors du suivi GPS des promenades (flush automatique au déchargement).
- **Correction des rappels en double au démarrage** : chaque profil vérifie uniquement ses propres soins et marque `reminder_sent` sous verrou avant l'envoi des notifications.
- **Validation stricte des photos** : vérification des octets magiques JPEG, taille <= 2 Mo, confinement dans `/config/www/pet_manager/` et restriction des URL à `/local/` ou `https://`.
- **Filtre anti-sauts GPS** : rejette les sauts irréalistes (> 50 km/h ou > 500 m en moins de 10 s) pendant les promenades.
- **Normalisation UTC** des horodatages naïfs, remise à zéro à minuit pour `walks_today`, sélecteurs vidables dans les options et nettoyage automatique des capteurs liés orphelins.
- **Application Android 1.1.0** : suppression de l'URL personnelle par défaut et du trafic HTTP en clair, chiffrement du jeton via Android Keystore (AES/GCM), polling ciblé via `get_events` et états d'entités, distance en direct/historique, bouton « ✓ Fait », récurrence `repeat_days` et file d'attente hors ligne.
- **Application Android 1.2.0** : photo de l'animal dans l'en-tête, à ajouter, changer ou retirer d'un appui (envoyée à Home Assistant, visible aussi sur la carte).

### Standards Home Assistant 2025/2026 & Nouveautés
- Migration vers `entry.runtime_data`, `Platform`, unités typées, `PARALLEL_UPDATES = 0`, `icons.json`, `ServiceValidationError` traduites, `async_step_reconfigure`, `repairs.py` et enregistrement automatique de la carte Lovelace.
- **Nouvelles plateformes et entités** : `calendar` (soins à venir et projections récurrentes), `binary_sensor` (`walk_active`, `care_overdue`), `button` (`start_walk`, `end_walk`, `log_pee`, `log_poop`), capteurs `food_today`, `water_today` et `age`, statut `walk_status` en `ENUM` traduit.
- **Nouveaux services** : `pet_manager.get_walk_track` et `pet_manager.export_summary` (rapport vétérinaire Markdown).
- **Carte Lovelace v2** : multilingue FR/EN, historique complet via `get_events`, courbe de poids SVG, carte interactive Leaflet 1.9.4 locale des promenades, filtre Pipi/Caca fonctionnel, édition corrigée et résumé vétérinaire copiable/imprimable.

## 0.8.0 — journal allégé, export et noms traduits

- **Le journal complet n'est plus enregistré dans l'historique de Home Assistant** : il y était recopié à chaque événement, avec un avertissement au-delà de 16 Ko. La carte et l'appli le voient toujours.
- **Nouvelle action `pet_manager.get_events`** : renvoie le journal, filtré par type si besoin.
- **Bouton « ⇩ CSV »** dans le journal de la carte : le carnet s'ouvre dans un tableur, pratique pour le vétérinaire. Sans position GPS.
- **Noms des capteurs traduits** en français et en anglais. Les identifiants d'entités existants ne changent pas.

## 0.7.0 — blueprints, carte native et moins d'entités

- **Marqueurs 💧/💩 limités aux 30 derniers jours** : chaque besoin géolocalisé créait un `device_tracker` qui n'était jamais supprimé (des milliers d'entités au bout de quelques mois). Les plus anciens sont maintenant retirés automatiquement ; l'historique reste intact dans le journal de l'animal.
- **Statistiques à long terme** pour le dernier poids, les promenades (7 jours) et leur distance : courbes sur plusieurs mois.
- **Blueprints** : « Pas de pipi depuis trop longtemps », « Rappel de soin avec bouton Fait » et « Croquettes ou eau presque vides ».
- **Carte native « Résumé du jour »** (`examples/carte-resume-jour.yaml`), avec boutons Pipi / Caca.

## 0.6.1 — correctif

- Correction d'une erreur « async_write_ha_state from a thread other than the event loop » toutes les 5 minutes, introduite en 0.6.0 par le rafraîchissement des capteurs « Dernier pipi / caca », « Promenades (7 jours) », distance et « Prochain soin ».
- Le contrôle quotidien des rappels de soins de 08:00 s'exécute lui aussi dans la boucle d'événements.

## 0.6.0 — statistiques, distance et soins récurrents

- **Carte :** les besoins géolocalisés s'affichent avec un 💧 (pipi) ou un 💩 (caca) au lieu des initiales.
- **Nouveaux capteurs :** « Dernier pipi » et « Dernier caca » (horodatage, minutes écoulées, position), « Promenades (7 jours) » avec durée totale, moyenne, plus longue, distance et besoins en attributs, « Distance promenades (7 jours) » et « Prochain soin » (titre, jours restants, soins en retard).
- **Distance des promenades :** pendant une promenade, l'entité de localisation est suivie pour calculer la distance parcourue (positions imprécises et micro-déplacements filtrés). Distance affichée en direct dans la carte et archivée avec la promenade.
- **Soins récurrents :** champ « Répéter tous les (jours) » et nouveau service `complete_care`. Le bouton « ✓ Fait » de la carte marque le soin comme effectué, retire sa notification et planifie le suivant.
- La carte affiche l'heure du dernier pipi et du dernier caca quand aucune promenade n'est en cours.
- Le tracé GPS n'apparaît pas dans les attributs des capteurs et est masqué dans les diagnostics.

## 0.5.3 — carte Lovelace corrigée

- La carte ne se redessine plus à chaque changement d'état dans Home Assistant (plusieurs fois par seconde) : seuls les blocs concernés sont mis à jour, et uniquement quand une entité de l'animal change. Les formulaires ouverts, les valeurs saisies, la recherche et les sections dépliées ne sont plus perdus.
- Correction de l'état de la promenade : la carte ne trouvait pas le capteur « Promenade en cours » (identifiant sans le nom de l'animal) et affichait toujours « À l'arrêt ». Le capteur expose maintenant `pet_id` et `walk_active`.
- Promenade en cours : heure de départ, durée mise à jour en direct, nombre de pipis, cacas et points GPS.
- Les boutons de promenade sont réellement grisés quand ils sont inutilisables et bloqués pendant l'envoi pour éviter les doubles clics.
- Modification d'un événement dans un formulaire intégré à la carte, au lieu d'une suite de fenêtres `prompt()` (bloquées dans certaines versions de l'application mobile).
- Messages de réussite et d'erreur affichés en bas de l'écran Home Assistant au lieu de fenêtres `alert()`.
- Les promenades du journal affichent la durée et le nombre de besoins ; une promenade de moins d'une minute n'affiche plus « 0 min ».
- Journal paginé (30 entrées, bouton « Afficher plus ») et recherche qui filtre aussi les entrées non affichées.
- Les échéances de soins sont interprétées en heure locale.
- Avertissement visible si aucun animal ne correspond au `pet_id` configuré.
- Prise en charge de la disposition en sections (`getGridOptions`) et option `walk_entity` pour forcer le capteur de promenade.

### Intégration

- Toutes les entités d'un animal sont regroupées sous un appareil à son nom. Les identifiants d'entités existants ne changent pas; les nouvelles installations obtiennent des noms comme `sensor.django_promenade_en_cours`.
- Le distributeur et la fontaine partagés peuvent être configurés pour chaque animal, et plus seulement pour Django. Aucune entité personnelle n'est plus proposée par défaut. Les entités déjà configurées sont conservées.
- Traduction anglaise et `strings.json` ajoutés; `integration_type` et la dépendance `http` déclarés dans le manifest.
- Icônes de marque redimensionnées (256 et 512 px au lieu d'une image de 6,8 Mo) et logo du README allégé.

### Application Android

- Nouvelle application Android (dossier `android/`) : promenade avec Pipi / Caca géolocalisés par le téléphone, poids, repas, eau, soins, résumé et journal.
- Le service `log_potty` accepte `latitude`, `longitude`, `gps_accuracy` et `source` pour enregistrer la position envoyée par un appareil.

### Dépôt

- Licence MIT.
- Contrôles automatiques hassfest, HACS et Ruff, en plus des tests existants.
- Publication automatique d'une release GitHub à chaque tag `vX.Y.Z`, avec l'APK Android joint si la clé de signature est configurée en secret.
- Compilation de l'application Android vérifiée à chaque PR.
- Diagnostics téléchargeables (notes, photos et positions masquées).
- Formulaires d'issues (bug, idée) et mises à jour automatiques des actions GitHub par Dependabot.

## 0.5.2 — fiabilisation

- Déclenchement immédiat des rappels lors de l'ajout ou de la modification d'un soin arrivé à échéance.
- Conversion des capteurs liés en valeurs numériques lorsque leur source expose une unité.
- Identifiants dédiés pour les événements GPS afin d'éviter les collisions de marqueurs enregistrés à la même seconde.
- Correction des tests de version et de la validation continue.


## 0.5.1 — correctif de la carte

- Correction du bouton « Supprimer le profil » : il ne déclenche plus par erreur la suppression d'un événement.
- La suppression d'un événement reste limitée aux boutons de l'historique.


Les changements de la version en cours de développement peuvent évoluer avant publication.

## 0.4.1 — branche principale

- Ajout des mesures de poids, des repas, de l'eau, des événements de santé et des promenades par animal.
- Ajout des services pour démarrer et terminer une promenade et enregistrer les besoins.
- Enregistrement local des données dans Home Assistant.
- Ajout d'une entité de localisation pour les événements géolocalisés pendant une promenade active.
- Ajout d'un exemple de tableau de bord des promenades et d'une validation GitHub Actions.
- Documentation française revue pour décrire la configuration et les limites actuelles.

> Cette version de la branche `main` est une préversion. Consultez le README pour connaître les fonctions non disponibles et les limites de validation.
