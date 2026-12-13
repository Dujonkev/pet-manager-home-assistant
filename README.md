# Pet Manager — préversion 0.5.0

<p align="center">
  <img src="https://raw.githubusercontent.com/Dujonkev/pet-manager-home-assistant/main/1797117130365.png" alt="Logo Pet Manager" width="520">
</p>

Intégration Home Assistant pour gérer un carnet distinct par animal : profil, photo, poids, repas, eau, soins, rappels, promenades et historique GPS ponctuel.

> **Statut :** version de développement 0.5.0. Les contrôles statiques et tests de dépôt passent dans GitHub Actions. Une validation fonctionnelle sur une instance Home Assistant réelle reste obligatoire avant utilisation quotidienne.

## Fonctionnalités

- Création d'un profil par animal via le flux natif d'ajout d'intégration.
- Carte Lovelace de gestion : modification/suppression du profil, téléversement de photo, ajout de soins, saisie du poids/repas/eau, édition et suppression des événements.
- Photos redimensionnées en JPEG (max. 640 px) puis enregistrées dans les données du profil.
- Historique local séparé par animal.
- Rappels de soins : notification persistante Home Assistant à 08:00 à partir de la date d'échéance ; une notification par événement, réarmable si l'échéance est modifiée.
- Promenades, événements pipi/caca et coordonnées GPS ponctuelles si une entité de localisation fournit latitude/longitude.
- Capteurs natifs Home Assistant pour le profil, le journal complet, les dernières valeurs et les promenades.
- Capteurs Tractive batterie/activité facultatifs.

## Installation

1. Installer le dépôt via HACS (catégorie Intégration) ou copier `custom_components/pet_manager` dans `/config/custom_components/pet_manager/`.
2. Redémarrer Home Assistant.
3. Ajouter **Pet Manager** depuis Paramètres → Appareils et services.
4. Créer un profil pour chaque animal. L'identifiant `pet_id` est le nom transformé en minuscules sans accents (ex. Django → `django`).
5. Pour Django, sélectionner dans les options l'entité GPS prioritaire du Galaxy S24, puis le traceur Tractive en repli et les capteurs de batterie/activité s'ils existent. Vérifier les entités dans Outils de développement → États.

## Carte graphique Pet Manager

L'intégration expose automatiquement le fichier JavaScript à :

`/pet_manager/pet-manager-card.js`

Ajouter cette ressource une seule fois dans Paramètres → Tableaux de bord → Ressources :

```yaml
url: /pet_manager/pet-manager-card.js
type: module
```

Puis ajouter une carte manuelle dans un tableau de bord :

```yaml
type: custom:pet-manager-card
pet_id: django
```

Ajouter une carte par animal en remplaçant `django` par son identifiant. La carte retrouve automatiquement les capteurs de profil et de journal à partir de leur attribut `pet_id`, sans supposer leurs identifiants générés par Home Assistant. Elle permet de modifier le nom, l'espèce, la race, la date de naissance, le poids et la photo. Les photos sont compressées en JPEG (640 px maximum), limitées à 2 Mo et stockées dans `/config/www/pet_manager/` ; le profil conserve uniquement le chemin `/local/pet_manager/...`. La photo locale est supprimée avec le profil. Le bouton de suppression du profil supprime également son historique : confirmation obligatoire dans l'interface.

## Rappels de soins

Créer un soin depuis la carte et renseigner sa date d'échéance. À 08:00, Home Assistant crée une notification persistante si la date est arrivée ou dépassée. Les événements déjà notifiés ne génèrent pas de doublons. Modifier la date d'échéance réarme le rappel.

Ces notifications sont visibles dans Home Assistant. Elles ne sont pas automatiquement envoyées au Galaxy S24 : un service de notification mobile pourra être ajouté après validation du nom exact du service `notify` dans l'installation.

## Distributeur HGSmart S30D et fontaine Tuya

Les capteurs partagés connus sont préconfigurés dans les options du profil Django : nourriture restante, batterie et portions du S30D, niveau d'eau et détection de fuite de la fontaine. Deux sélecteurs supplémentaires permettent de choisir les capteurs des bols S30D (leurs identifiants n'ont pas encore été confirmés). Ils sont exposés comme capteurs Pet Manager et peuvent être affichés dans la carte. Les identifiants sont vérifiés dans la liste des entités au moment de la configuration.

Le service de notification des rappels peut être choisi dans les options parmi les services `notify` présents dans Home Assistant, par exemple le service mobile du Galaxy S24 s'il est installé. Une notification persistante Home Assistant est toujours créée en complément.

Exemple de carte Django avec les mesures communes :

```yaml
type: custom:pet-manager-card
pet_id: django
shared_entities:
  - sensor.s30d_food_remaining
  - sensor.s30d_battery
  - number.s30d_manual_feed_portions
  - sensor.fontaine_a_eaux_niveau_d_eau
  - binary_sensor.fuite_gamelle_water_leak
  # Ajouter ici les deux entités des bols choisies dans les options
```

Les consommations peuvent être enregistrées manuellement dans la carte de chaque animal. L'attribution automatique n'est pas activée : il faut une donnée identifiant réellement l'animal (RFID, gamelle connectée individuelle ou capteur propre à chaque animal). Un compteur global du distributeur ou de la fontaine ne permet pas de savoir quel chat a mangé ou bu.

## Services

- `pet_manager.log_weight` : `pet_id`, `weight_kg`, `note`
- `pet_manager.log_meal` : `pet_id`, `amount_g`, `note`
- `pet_manager.log_water` : `pet_id`, `amount_ml`, `note`
- `pet_manager.add_health_event` : `pet_id`, `category`, `title`, `description`, `due_date`, `note`
- `pet_manager.edit_event` : `pet_id`, `event_id` et champs à modifier
- `pet_manager.delete_event` : `pet_id`, `event_id`
- `pet_manager.update_profile` : `pet_id` et champs du profil
- `pet_manager.delete_profile` : `pet_id` (supprime le profil et son historique)
- `pet_manager.start_walk`, `pet_manager.log_potty`, `pet_manager.end_walk`

## Tableau de bord des promenades

Le fichier `dashboard-promenades-django.yaml` fournit les commandes de promenade et l'historique cartographique. Il nécessite la carte HACS auto-entities.

## Vérification

GitHub Actions vérifie la compilation Python, les tests de dépôt, le JSON et le YAML. Le JavaScript de la carte est également vérifié par Node.js.

Les tests statiques ne remplacent pas un test de démarrage et d'utilisation sur une instance de test Home Assistant. Sauvegarder Home Assistant avant installation ou mise à jour.

## Limites restantes

- Tests d'intégration Home Assistant et validation sur instance réelle.
- Attribution automatique des consommations S30D/fontaine uniquement si des capteurs identifiants chaque animal sont disponibles. Les données communes sont déjà exposées séparément.
- Notifications push mobiles : nécessite de sélectionner un service notify réellement présent dans cette installation.
