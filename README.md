<p align="center"><img src="custom_components/pet_manager/brand/logo.png" alt="Logo Pet Manager" width="320"></p>

<h1 align="center">🐾 Pet Manager</h1>

<p align="center">
  <b>Le carnet de santé et de vie de vos animaux, directement dans Home Assistant.</b><br>
  Poids, repas, eau, calendrier de soins avec rappels, promenades géolocalisées 💧💩, carte Leaflet locale et résumé vétérinaire.
</p>

<p align="center">
  <a href="https://github.com/Dujonkev/pet-manager-home-assistant/releases/latest"><img src="https://img.shields.io/github/v/release/Dujonkev/pet-manager-home-assistant?label=version" alt="Dernière version"></a>
  <img src="https://img.shields.io/badge/Marketplace-ajout%20par%20lien-41BDF5.svg" alt="Marketplace : ajout par lien">
  <img src="https://img.shields.io/badge/Home%20Assistant-2025.1%2B-blue.svg" alt="Home Assistant 2025.1+">
  <a href="https://github.com/Dujonkev/pet-manager-home-assistant/actions/workflows/validate.yml"><img src="https://github.com/Dujonkev/pet-manager-home-assistant/actions/workflows/validate.yml/badge.svg?branch=main" alt="Validation"></a>
  <a href="LICENSE"><img src="https://img.shields.io/github/license/Dujonkev/pet-manager-home-assistant" alt="Licence MIT"></a>
  <a href="https://forum.hacf.fr/t/86724"><img src="https://img.shields.io/badge/forum-HACF-18BCF2" alt="Sujet sur le forum HACF"></a>
  <a href="https://buymeacoffee.com/mrdjango"><img src="https://img.shields.io/badge/M'offrir%20un%20caf%C3%A9-FF813F?logo=buymeacoffee&logoColor=white" alt="M'offrir un café"></a>
</p>

Pet Manager tient un dossier séparé pour chaque animal (chien, chat ou autre) : profil, journal, calendrier et rappels de soins, boutons rapides, capteurs binaires et promenades. Tout reste **stocké localement** dans Home Assistant. L'intégration enregistre automatiquement sa **carte Lovelace v2** (FR/EN, courbe de poids SVG, carte Leaflet locale des promenades, export vétérinaire) et inclut une **application Android** sécurisée.

<p align="center"><img src="docs/apercu.png" alt="Aperçu" width="900"></p>

## 🚀 Démarrage rapide

1. **Installer** : **Paramètres → Marketplace → Ajouter grâce à un lien** → collez `https://github.com/Dujonkev/pet-manager-home-assistant` → **Ajouter**, installez **Pet Manager** puis redémarrez Home Assistant.

2. **Ajouter un animal** (recommencez pour chaque animal) :

   [![Ajouter l'intégration](https://my.home-assistant.io/badges/config_flow_start.svg)](https://my.home-assistant.io/redirect/config_flow_start/?domain=pet_manager)

3. **Afficher la carte** : la ressource JavaScript est **enregistrée automatiquement** par l'intégration. Ajoutez simplement une carte manuelle :

   ```yaml
   type: custom:pet-manager-card
   pet_id: my_pet
   ```

## ✨ Fonctionnalités

| | |
| --- | --- |
| 🐾 **Profils & Reconfiguration** | Un profil par animal (nom, espèce, race, naissance, âge calculé, poids, photo validée). Toutes les entités sont regroupées sous un appareil à son nom et modifiables via *Reconfigurer*. |
| 📒 **Journal & Export véto** | Poids, repas, eau, soins, médicaments, vaccins et promenades. Recherche, filtres (y compris Pipi/Caca), export CSV et **résumé vétérinaire Markdown** copiable et imprimable. |
| 📅 **Calendrier & Rappels** | Entité native `calendar` affichant les soins à venir et leurs projections récurrentes, plus `binary_sensor` de retard et rappels à 08:00 (notification persistante + `notify`). |
| 🐕 **Promenades & Carte Leaflet** | Démarrer, enregistrer pipi/caca, terminer. Durée, distance filtrée contre les sauts GPS et **carte Leaflet 1.9.4 locale** avec tracé et marqueurs 💧/💩. |
| 🔘 **Boutons & NFC / Assist** | Boutons natifs (`start_walk`, `end_walk`, `log_pee`, `log_poop`) prêts pour les tags NFC, Assist et les tableaux de bord natifs. |
| 📊 **Statistiques quotidiennes** | Nourriture du jour (g), eau du jour (ml), promenades du jour (remise à zéro à minuit), dernier pipi/caca, bilan et distance sur 7 jours. |
| 🔗 **Appareils liés & Réparations** | Traceur GPS, distributeur et fontaine partagés. Des alertes *Réparations* préviennent si une entité associée disparaît. |
| 📡 **Collier et suivi en direct** | Un seul réglage relie un collier [Tractive Plus](https://github.com/Dujonkev/tractive-plus). Le suivi en direct s'allume au départ de la promenade et s'éteint à la fin. |
| 📱 **Application Android** | Jeton chiffré via Android Keystore (AES-GCM), HTTPS obligatoire, requêtes ciblées basse conso, distance en direct, soins récurrents et file d'attente hors ligne. |

## ⚙️ Configuration d'un animal

Ajoutez l'intégration une fois par animal. L'identifiant interne **`pet_id`** est créé à partir du nom : minuscules, sans accents, espaces remplacés par `_` (**Max** devient `max`, **Mon Chat** devient `mon_chat`).

Les **options** de chaque profil (bouton **Configurer**) permettent d'associer (et de vider librement) :

| Option | Rôle |
| --- | --- |
| Position GPS prioritaire pour les promenades | Entité lue lors d'un besoin et suivie pendant la promenade pour la distance (ex. `device_tracker` du téléphone). |
| **Collier Tractive Plus** | Relie d'un coup la position, la batterie et l'activité du collier [Tractive Plus](https://github.com/Dujonkev/tractive-plus). Il faut aussi l'intégration Tractive officielle, ou les entités autonomes de Tractive Plus. |
| Suivi en direct pendant les promenades | Allumé au départ, éteint à la fin (activé par défaut avec un collier relié). |
| Lumière automatique la nuit | En promenade après le coucher du soleil, le collier s'éclaire dans vos zones Home Assistant autres que la maison (activé par défaut avec un collier relié). |
| Traceur GPS de l'animal (repli) | Utilisé si aucune position prioritaire n'est choisie. |
| Batterie / activité du traceur | Exposées comme capteurs Pet Manager sur l'appareil de l'animal. |
| Distributeur et fontaine | Mesures partagées (non attribuées automatiquement à un animal). |
| Service de notification des rappels | Par exemple `notify.mobile_app_mon_telephone`. |

## 🎨 Carte Lovelace v2

<p align="center"><img src="docs/carte.png" alt="Carte Pet Manager, thèmes clair et sombre" width="720"></p>

La carte est enregistrée automatiquement via `/pet_manager/pet-manager-card.js?v=<version>` :

```yaml
type: custom:pet-manager-card
pet_id: my_pet
```

- **Multilingue automatique** (Français / Anglais selon `hass.language`).
- **Courbe de poids SVG** intégrée dès 2 mesures enregistrées.
- **Carte interactive des promenades** (Leaflet 1.9.4 hébergé localement) : cliquez sur **🗺️** sur la promenade active ou dans le journal pour afficher le tracé GPS et les marqueurs 💧/💩.
- **Historique complet** chargé via `pet_manager.get_events` (l'attribut `records` du capteur reste léger à 50 entrées récentes).
- **Bouton « 📋 Résumé véto »** : génère, copie ou imprime le rapport vétérinaire Markdown.

Des exemples de tableaux de bord natifs sont disponibles dans [`examples/dashboard-walks.yaml`](examples/dashboard-walks.yaml) et [`examples/carte-resume-jour.yaml`](examples/carte-resume-jour.yaml).

## 🧩 Entités créées

Pour chaque animal (exemple avec `my_pet`) :

| Plateforme | Suffixe (`unique_id`) | Rôle |
| --- | --- | --- |
| `sensor` | `profile` | Nom de l'animal (diagnostic) ; attributs du profil |
| `sensor` | `events` | Nombre total d'entrées ; 50 résumés récents (sans tracé GPS) |
| `sensor` | `weight_latest` | Dernier poids (`kg`, `WEIGHT`, `MEASUREMENT`) |
| `sensor` | `meal_latest` | Dernier repas (`g`, `WEIGHT`, `MEASUREMENT`) |
| `sensor` | `water_latest` | Dernière eau (`ml`, `VOLUME`, `TOTAL`) |
| `sensor` | `food_today` | Nourriture totale du jour (`g`, `TOTAL`, remise à zéro à minuit) |
| `sensor` | `water_today` | Eau totale du jour (`ml`, `VOLUME`, `TOTAL`, remise à zéro à minuit) |
| `sensor` | `age` | Âge calculé depuis la date de naissance (`yr` + attributs `years`, `months`) |
| `sensor` | `health_event_latest` | Nombre de soins enregistrés |
| `sensor` | `walk_status` | Statut de promenade (`ENUM` traduit : `active` / `idle`) |
| `sensor` | `walks_today` | Nombre de promenades aujourd'hui (remise à zéro à minuit) |
| `sensor` | `walk_time_today` | Temps de promenade du jour, promenade en cours comprise (`min`) |
| `sensor` | `last_meal` | Horodatage du dernier repas (`TIMESTAMP`), quantité en attribut |
| `sensor` | `last_pee` / `last_poop` | Horodatage du dernier pipi / caca (`TIMESTAMP`) |
| `sensor` | `walks_7d` | Promenades sur 7 jours glissants et bilan en attributs |
| `sensor` | `walk_distance_7d` | Distance parcourue sur 7 jours (`km`, `DISTANCE`) |
| `sensor` | `next_care` | Date du prochain soin (`DATE`) |
| `binary_sensor` | `walk_active` | Promenade active (`RUNNING`) |
| `binary_sensor` | `care_overdue` | Au moins un soin en retard (`PROBLEM`) |
| `button` | `start_walk`, `end_walk`, `log_pee`, `log_poop` | Actions rapides pour NFC, Assist et tableaux de bord |
| `calendar` | `care_calendar` | Calendrier natif des soins à venir et récurrents |
| `device_tracker` | `event_<hash>` | Marqueurs 💧 / 💩 des 30 derniers jours |

## 📋 Blueprints

| Blueprint | Rôle | Importer |
| --- | --- | --- |
| 💧 **Pas de pipi depuis trop longtemps** | Prévient après X heures sans pipi sur la plage horaire choisie | [![Importer](https://my.home-assistant.io/badges/blueprint_import.svg)](https://my.home-assistant.io/redirect/blueprint_import/?blueprint_url=https%3A%2F%2Fgithub.com%2FDujonkev%2Fpet-manager-home-assistant%2Fblob%2Fmain%2Fblueprints%2Fautomation%2Fpet_manager%2Fpas_de_pipi.yaml) |
| 🩺 **Rappel de soin avec bouton « Fait »** | Rappel avant/le jour J/en retard avec action « Fait » | [![Importer](https://my.home-assistant.io/badges/blueprint_import.svg)](https://my.home-assistant.io/redirect/blueprint_import/?blueprint_url=https%3A%2F%2Fgithub.com%2FDujonkev%2Fpet-manager-home-assistant%2Fblob%2Fmain%2Fblueprints%2Fautomation%2Fpet_manager%2Frappel_soin.yaml) |
| 🥣 **Croquettes ou eau presque vides** | Prévient quand le distributeur ou la fontaine passe sous un seuil | [![Importer](https://my.home-assistant.io/badges/blueprint_import.svg)](https://my.home-assistant.io/redirect/blueprint_import/?blueprint_url=https%3A%2F%2Fgithub.com%2FDujonkev%2Fpet-manager-home-assistant%2Fblob%2Fmain%2Fblueprints%2Fautomation%2Fpet_manager%2Freserve_basse.yaml) |

## 🛠️ Services Home Assistant

Domaine `pet_manager` ; `pet_id` est requis partout.

| Service | Rôle |
| --- | --- |
| `log_weight` / `log_meal` / `log_water` | Enregistrer un poids (`kg`), un repas (`g`) ou de l'eau (`ml`) |
| `add_health_event` / `complete_care` | Ajouter un soin (récurrent ou non) et le marquer comme fait |
| `edit_event` / `delete_event` | Modifier (y compris vider `due_date`) ou supprimer un événement |
| `start_walk` / `log_potty` / `end_walk` | Piloter les promenades et besoins géolocalisés |
| `add_walk_points` | Ajouter au trajet des positions relevées par un téléphone |
| `update_profile` / `delete_profile` | Mettre à jour (photo JPEG validée) ou supprimer un profil |
| `get_events` *(réponse)* | Renvoyer le journal filtré (sans tracé GPS) |
| `get_walk_track` *(réponse)* | Renvoyer le tracé GPS et les coordonnées des besoins d'une promenade |
| `set_collar` | Allumer ou éteindre le son (`buzzer`), la lumière (`led`) ou le suivi en direct (`live`) du collier |
| `get_map` *(réponse)* | Renvoyer la dernière position du collier de chaque animal et les zones |
| `export_summary` *(réponse)* | Générer un résumé vétérinaire complet au format Markdown |

## 📱 Application Android

![Aperçu de l'application Android](docs/appli-android.png)

![Carte en direct pendant une promenade](docs/appli-carte.png)

![Son, lumière et batterie du collier, et écran « Retrouver »](docs/appli-collier.png)

![Nouvelle icône et widgets de l'écran d'accueil](docs/appli-widgets.png)

- **Carte à tout moment** : position du collier, **vue satellite** (photos IGN, France) et zones de Home Assistant.
- **Son et lumière du collier** : faire sonner ou éclairer le collier depuis la carte ou la notification, avec sa batterie dans la bulle de l'animal.
- **Retrouver** : une flèche et la distance vers l'animal, avec les commandes du collier.
- **Alertes** : le téléphone vibre si l'animal s'éloigne en promenade, et prévient au départ si le collier est presque vide.
- **Carte en direct** pendant la promenade : votre position, celle du collier, la distance entre les deux et le trajet, enregistré même écran éteint.
- **Trois widgets** pour l'écran d'accueil : Mon animal, Prochains soins et Promenade.
- Santé, statistiques, journal et saisie rapide, en thème clair ou sombre, même hors ligne.

📥 **[Télécharger l'APK de la dernière version](https://github.com/Dujonkev/pet-manager-home-assistant/releases/latest)** (fichier `PetManager-x.y.z.apk` dans les *Assets*).

Application légère sans dépendance externe (`android/`), compilée en APK sur chaque release. Consultez [android/README.md](android/README.md) pour l'installation et la compilation.

## 🔒 Données et confidentialité

- Stockage 100 % local dans `/config/.storage/` et photos JPEG validées (<= 2 Mo, en-tête JPEG vérifié) dans `/config/www/pet_manager/`.
- Les sauvegardes GPS pendant les promenades sont temporisées (10 s) pour préserver la carte SD/SSD.
- Les diagnostics téléchargeables masquent notes, photos, positions et tracés.

## 📄 Aide, contribution et licence

- **Contribuer :** voir [`CONTRIBUTING.md`](CONTRIBUTING.md).
- **Nouveautés :** voir [`CHANGELOG.md`](CHANGELOG.md).
- **Licence :** [MIT](LICENSE).
