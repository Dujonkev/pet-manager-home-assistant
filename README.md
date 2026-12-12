# Pet Manager — préversion 0.4.1

<p align="center">
  <img src="https://raw.githubusercontent.com/Dujonkev/pet-manager-home-assistant/main/1797117130365.png" alt="Logo Pet Manager" width="520">
</p>

Intégration personnalisée Home Assistant pour tenir un carnet indépendant par animal : profil, poids, repas et eau saisis manuellement, événements de santé, promenades et localisation ponctuelle des besoins.

> **Statut :** préversion 0.4.1. Les fichiers ont été mis à jour sur GitHub, mais cette révision n'a pas encore été testée sur une instance Home Assistant réelle. Sauvegarder Home Assistant avant installation et considérer cette version comme expérimentale.

## Fonctions

- Un profil indépendant par animal, avec espèce, race, date de naissance, poids initial et photo (URL ou chemin local).
- Historique local des poids, repas, eau, soins et promenades.
- Départ/fin de promenade et journal pipi/caca.
- Marqueurs GPS historiques au lieu exact du clic, si le téléphone ou le traceur fournit latitude/longitude. Aucun suivi GPS continu.
- Capteurs natifs Home Assistant pour le profil, les dernières valeurs, les événements santé et les promenades.
- Exposition facultative des capteurs batterie et activité Tractive sélectionnés dans les options.
- Stockage local Home Assistant séparé par animal.

## Configuration prévue pour cette maison

Créer trois entrées Pet Manager : Django et chacun des deux chats.

Pour Django :
- Position GPS prioritaire : entité device_tracker du Galaxy S24.
- Traceur de repli : device_tracker.tracker_oqufdqmc.
- Batterie Tractive : sensor.tracker_oqufdqmc_batterie.
- Activité Tractive : choisir le capteur d'activité correspondant s'il existe dans Home Assistant.

Les identifiants Tractive ci-dessus ont été communiqués précédemment et ne sont pas vérifiés en direct. Vérifier les entités dans **Outils de développement → États** avant de les sélectionner.

Le distributeur HGSmart/S30D et la fontaine Tuya restent des équipements partagés. Pet Manager ne commande pas le distributeur et n'attribue pas automatiquement les repas ou l'eau à un chat.

## Installation manuelle

1. Ouvrir la page du dépôt GitHub et choisir **Code → Download ZIP**.
2. Décompresser l'archive.
3. Dans l'archive, ouvrir custom_components et copier le dossier pet_manager vers /config/custom_components/pet_manager/.
4. Vérifier que le fichier /config/custom_components/pet_manager/manifest.json existe.
5. Redémarrer Home Assistant.
6. Aller dans **Paramètres → Appareils et services → Ajouter une intégration → Pet Manager**.
7. Créer le profil Django, puis les deux profils chats séparément.
8. Ouvrir les options de Django et sélectionner le téléphone, le traceur Tractive et les capteurs associés.

## Services

- pet_manager.log_weight : pet_id, weight_kg, note
- pet_manager.log_meal : pet_id, amount_g, note
- pet_manager.log_water : pet_id, amount_ml, note
- pet_manager.add_health_event : pet_id, category, title, description, due_date, note
- pet_manager.start_walk : pet_id
- pet_manager.log_potty : pet_id, potty_type (pee ou poop), note
- pet_manager.end_walk : pet_id, note

Exemple de pesée :

```yaml
action: pet_manager.log_weight
data:
  pet_id: django
  weight_kg: 24.5
  note: Pesée du matin
```

## Tableau de bord

Le fichier dashboard-promenades-django.yaml est un exemple Lovelace pour Django. Il utilise la carte HACS auto-entities pour afficher les marqueurs historiques. Installer cette carte depuis HACS avant d'utiliser cette partie du dashboard.

## Limites connues

- Pas encore d'interface graphique complète de gestion des profils ni de téléversement de photos.
- Pas d'édition/suppression d'un événement depuis l'interface.
- Pas d'attribution automatique de consommation aux chats depuis le S30D ou la fontaine.
- Pas de rappels automatiques de soins à échéance.
- Tests automatisés Home Assistant et test sur instance réelle encore nécessaires.
