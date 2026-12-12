# Pet Manager — préversion 0.4.0

Intégration personnalisée Home Assistant pour tenir un carnet indépendant par animal : profil, poids, repas et eau saisis manuellement, événements de santé, promenades et localisation ponctuelle des besoins.

> **Statut :** code préparé et vérifié localement (syntaxe Python et structure du paquet). Il n'a pas encore été installé ni exécuté sur l'instance Home Assistant réelle. Cette version ne doit pas être considérée comme validée en production.

## Principes de conception

- Une entrée d'intégration par animal. Créer une entrée pour Django et une entrée pour chacun des deux chats ; les noms des chats sont à saisir dans Home Assistant.
- Les événements de carnet sont stockés localement dans le stockage Home Assistant, séparément par `pet_id`.
- Les événements pipi/caca prennent une position **au moment du clic**, si l'entité choisie expose `latitude` et `longitude`. Aucun suivi GPS continu ni historique de trajet n'est effectué.
- Pour Django, sélectionner le Galaxy S24 comme « Position GPS prioritaire » et le Tractive comme « Traceur GPS de l'animal (repli) ».
- Les appareils partagés ne sont pas attachés aux profils individuels : distributeur HGSmart/S30D et fontaine Tuya restent des équipements communs. Les événements de bols ne sont pas attribués à un chat sans identification fiable de l'animal. Le niveau du réservoir de la fontaine n'est pas une mesure de consommation.
- Les actions de distribution restent pilotées par l'intégration HGSmart existante. Pet Manager ne commande pas le distributeur.

## Entités Tractive Django connues

- `device_tracker.tracker_oqufdqmc`
- `sensor.tracker_oqufdqmc_batterie`
- `binary_sensor.tracker_oqufdqmc_en_charge`
- `binary_sensor.tracker_oqufdqmc_power_saving`
- `sensor.tracker_oqufdqmc_statut`
- `sensor.django_objectif_quotidien`
- `sensor.django_sommeil_de_jour`
- `sensor.django_sommeil_de_nuit`
- `sensor.django_temps_d_activite`
- `sensor.django_temps_de_repos`

Ces entités proviennent d'une configuration précédemment communiquée, pas d'une lecture en direct. Vérifier les identifiants dans **Outils de développement → États** avant de les sélectionner.

## Installation manuelle

1. Décompresser l'archive.
2. Copier le dossier `custom_components/pet_manager` dans `/config/custom_components/pet_manager/` sur Home Assistant.
3. Vérifier que le fichier final est `/config/custom_components/pet_manager/manifest.json`.
4. Redémarrer Home Assistant.
5. Aller dans **Paramètres → Appareils et services → Ajouter une intégration → Pet Manager**.
6. Créer le profil Django, puis les deux profils chats séparément.
7. Dans les options du profil Django, choisir le Galaxy S24 comme GPS prioritaire et le Tractive comme traceur de repli. Pour les chats, ne renseigner que les capteurs propres à chaque animal, s'ils existent.

## Services

- `pet_manager.log_weight` : `pet_id`, `weight_kg`, `note`
- `pet_manager.log_meal` : `pet_id`, `amount_g`, `note`
- `pet_manager.log_water` : `pet_id`, `amount_ml`, `note`
- `pet_manager.add_health_event` : `pet_id`, `category`, `title`, `description`, `due_date`, `note`
- `pet_manager.start_walk` : `pet_id`
- `pet_manager.log_potty` : `pet_id`, `potty_type` (`pee` ou `poop`), `note`
- `pet_manager.end_walk` : `pet_id`, `note`

Exemple de pesée :

```yaml
action: pet_manager.log_weight
data:
  pet_id: django
  weight_kg: 24.5
  note: Pesée du matin
```

## Tableau de bord

Le fichier `dashboard-promenades-django.yaml` est un exemple Lovelace pour Django. Il utilise la carte HACS `auto-entities` pour afficher les marqueurs historiques. Installer cette carte depuis HACS avant d'utiliser cette partie du dashboard. Les capteurs de carnet et de santé sont natifs.

## Limites connues de cette préversion

- Pas encore d'interface graphique complète de gestion des profils ni de téléversement de photos.
- Pas d'édition/suppression d'un événement depuis l'interface.
- Pas d'attribution automatique de consommation aux chats depuis le S30D ou la fontaine.
- Pas de rappel automatique des soins à échéance dans cette version.
- Tests automatisés Home Assistant et test sur instance réelle encore nécessaires.
