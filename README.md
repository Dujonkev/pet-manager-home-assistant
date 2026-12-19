<p align="center"><img src="https://raw.githubusercontent.com/Dujonkev/pet-manager-home-assistant/main/1797117130365.png" alt="Logo Pet Manager" width="420"></p>

<h1 align="center">🐾 Pet Manager</h1>

<p align="center">
  <b>Le carnet de santé et de vie de vos animaux, directement dans Home Assistant.</b><br>
  Poids, repas, eau, soins avec rappels, promenades géolocalisées 💧💩 et statistiques.
</p>

<p align="center">
  <a href="https://github.com/Dujonkev/pet-manager-home-assistant/releases/latest"><img src="https://img.shields.io/github/v/release/Dujonkev/pet-manager-home-assistant?label=version" alt="Dernière version"></a>
  <img src="https://img.shields.io/badge/Marketplace-ajout%20par%20lien-41BDF5.svg" alt="Marketplace : ajout par lien">
  <img src="https://img.shields.io/badge/Home%20Assistant-2025.1%2B-blue.svg" alt="Home Assistant 2025.1+">
  <a href="https://github.com/Dujonkev/pet-manager-home-assistant/actions/workflows/validate.yml"><img src="https://github.com/Dujonkev/pet-manager-home-assistant/actions/workflows/validate.yml/badge.svg?branch=main" alt="Validation"></a>
  <a href="LICENSE"><img src="https://img.shields.io/github/license/Dujonkev/pet-manager-home-assistant" alt="Licence MIT"></a>
</p>

Pet Manager tient un dossier séparé pour chaque animal (chien, chat ou autre) : profil, journal, rappels de soins et promenades. Tout reste **stocké localement** dans Home Assistant. L'intégration fournit des capteurs et des services utilisables dans vos automatisations, une **carte Lovelace** complète et une **application Android** pour les promenades.


<p align="center"><img src="docs/apercu.png" alt="Aperçu" width="900"></p>

## Sommaire

- [Démarrage rapide](#-démarrage-rapide)
- [Fonctionnalités](#-fonctionnalités)
- [Installation](#-installation)
- [Configuration d'un animal](#️-configuration-dun-animal)
- [Carte Lovelace](#-carte-lovelace)
- [Promenades, carte et distance](#-promenades-carte-et-distance)
- [Soins et rappels](#-soins-et-rappels)
- [Entités créées](#-entités-créées)
- [Blueprints](#-blueprints)
- [Exemples d'automatisations](#-exemples-dautomatisations)
- [Application Android](#-application-android)
- [Appareils partagés](#️-appareils-partagés)
- [Services Home Assistant](#️-services-home-assistant)
- [Données et confidentialité](#-données-et-confidentialité)
- [Dépannage](#-dépannage)
- [Aide, contribution et licence](#-aide-contribution-et-licence)

## 🚀 Démarrage rapide

1. **Installer** : **Paramètres → Marketplace → Ajouter grâce à un lien** → collez `https://github.com/Dujonkev/pet-manager-home-assistant` → **Ajouter**, installez **Pet Manager** puis redémarrez Home Assistant.

2. **Ajouter un animal** (recommencez pour chaque animal) :

   [![Ajouter l'intégration](https://my.home-assistant.io/badges/config_flow_start.svg)](https://my.home-assistant.io/redirect/config_flow_start/?domain=pet_manager)

3. **Afficher la carte** : ajoutez la ressource `/pet_manager/pet-manager-card.js` (type *module*), puis une carte manuelle :

   ```yaml
   type: custom:pet-manager-card
   pet_id: django
   ```

C'est tout. Les sections suivantes détaillent chaque étape et les options.

## ✨ Fonctionnalités

| | |
| --- | --- |
| 🐾 **Profils** | Un profil par animal : nom, espèce, race, date de naissance, poids et photo. Toutes ses entités sont regroupées sous un appareil à son nom. |
| 📒 **Journal** | Poids, repas, eau, soins, médicaments, vaccins et rendez-vous vétérinaires. Recherche, filtre par type, modification et suppression depuis la carte. |
| 🩺 **Soins et rappels** | Échéances avec notification persistante et, si configuré, notification `notify` (téléphone). **Soins récurrents** : un clic sur « ✓ Fait » planifie automatiquement le suivant. |
| 🐕 **Promenades** | Démarrer, enregistrer pipi/caca, terminer. Durée et **distance parcourue** calculées automatiquement. |
| 🗺️ **Carte des besoins** | Chaque besoin géolocalisé apparaît sur la carte Home Assistant avec un **💧** (pipi) ou un **💩** (caca). |
| 📊 **Statistiques** | Dernier pipi, dernier caca, bilan des promenades sur 7 jours, distance hebdomadaire, prochain soin : des capteurs prêts pour vos automatisations. |
| 🔗 **Appareils liés** | Traceur GPS (par exemple Tractive) avec batterie et activité, distributeur de croquettes et fontaine partagés entre plusieurs animaux. |
| 📱 **Application Android** | Promenades avec la position GPS du téléphone, saisie rapide et journal. |

## 📦 Installation

### Avec le Marketplace (recommandé)

Prérequis : Home Assistant **2025.1 ou ultérieur**.

1. Ouvrez **Paramètres → Marketplace**, puis **Ajouter grâce à un lien**.
2. Collez `https://github.com/Dujonkev/pet-manager-home-assistant`, puis **Ajouter**.
3. Installez **Pet Manager**, puis redémarrez Home Assistant.

Le Marketplace installe la dernière [release publiée](https://github.com/Dujonkev/pet-manager-home-assistant/releases) et vous propose les mises à jour suivantes.

### Installation manuelle

1. Téléchargez l'archive de la [dernière release](https://github.com/Dujonkev/pet-manager-home-assistant/releases/latest).
2. Copiez le dossier `custom_components/pet_manager` dans `/config/custom_components/`.
3. Redémarrez Home Assistant.

> [!TIP]
> Faites une sauvegarde de Home Assistant avant chaque mise à jour, et videz le cache du navigateur après une mise à jour pour recharger la carte.

## ⚙️ Configuration d'un animal

Ajoutez l'intégration une fois par animal. L'identifiant interne **`pet_id`** est créé à partir du nom : minuscules, sans accents, espaces remplacés par `_` (**Django** devient `django`). C'est lui que vous utiliserez dans la carte et les services.

Les **options** de chaque profil (bouton **Configurer**) permettent de choisir :

| Option | Rôle |
| --- | --- |
| Position GPS prioritaire pour les promenades | Entité lue au moment d'un pipi/caca et suivie pendant la promenade pour la distance (souvent le `device_tracker` de votre téléphone). |
| Traceur GPS de l'animal (repli) | Utilisé si aucune position prioritaire n'est choisie. |
| Batterie / activité du traceur | Affichées dans la carte et exposées comme capteurs Pet Manager. |
| Distributeur et fontaine | Mesures partagées (voir [Appareils partagés](#️-appareils-partagés)). |
| Service de notification des rappels | Par exemple `notify.mobile_app_mon_telephone`, pour recevoir les rappels de soins sur le téléphone. |

Vérifiez les noms des entités dans **Outils de développement → États** avant de les choisir.

## 🎨 Carte Lovelace

La ressource JavaScript est servie automatiquement par l'intégration. Ajoutez-la une seule fois dans **Paramètres → Tableaux de bord → ⋮ → Ressources** :

```yaml
url: /pet_manager/pet-manager-card.js
type: module
```

Puis ajoutez une carte par animal :

```yaml
type: custom:pet-manager-card
pet_id: django
```

La carte affiche le profil, les chiffres du jour, les soins à venir (avec le bouton **✓ Fait**), la promenade en cours (durée, distance, besoins) ou l'heure du dernier pipi et du dernier caca, les actions rapides (poids, repas, eau, soin), les équipements liés et le journal complet. Elle permet aussi de modifier ou supprimer le profil.

<details>
<summary>Options avancées de la carte</summary>

La carte retrouve seule les entités de l'animal grâce à leur attribut `pet_id`. Si besoin, vous pouvez les forcer :

| Option | Description |
| --- | --- |
| `profile_entity` | Capteur « Profil » |
| `events_entity` | Capteur « Événements » (journal) |
| `walk_entity` | Capteur « Promenade en cours » |
| `shared_entities` | Liste d'entités d'équipements à afficher |

La carte est compatible avec la disposition en sections des tableaux de bord.
</details>

**Carte native « Résumé du jour »** (sans la carte personnalisée, pratique sur une tablette ou un Nest Hub) : promenades, derniers pipi et caca, prochain soin, poids, repas et eau, boutons **Pipi** / **Caca** et graphiques des promenades et du poids. YAML : [`examples/carte-resume-jour.yaml`](examples/carte-resume-jour.yaml).

## 🦮 Promenades, carte et distance

1. **▶ Démarrer** lance la promenade.
2. **Pipi** et **Caca** enregistrent le besoin avec la position du moment (celle de l'entité de localisation, ou celle envoyée par l'application Android).
3. **■ Terminer** archive la promenade avec sa durée, sa distance et ses besoins.

**Carte 🗺️** — Chaque besoin géolocalisé des 30 derniers jours devient une entité `device_tracker` affichée avec un 💧 ou un 💩. Pour une carte des besoins d'un animal avec [auto-entities](https://github.com/thomasloven/lovelace-auto-entities) :

```yaml
type: custom:auto-entities
card:
  type: map
  title: Carte des besoins
  hours_to_show: 168
  auto_fit: true
filter:
  include:
    - domain: device_tracker
      integration: pet_manager
      attributes:
        pet_id: django
sort:
  method: last_changed
  reverse: true
  count: 30
card_param: entities
```

Un exemple de tableau de bord complet est fourni dans [`dashboard-promenades-django.yaml`](dashboard-promenades-django.yaml).

**Distance 📏** — Pendant une promenade, et seulement à ce moment-là, Pet Manager suit l'entité de localisation pour calculer la distance. Les positions imprécises (plus de 50 m) et les déplacements de moins de 10 m sont ignorés pour éviter le bruit GPS. Le suivi s'arrête à la fin de la promenade. Le tracé est conservé localement (300 points au plus) et n'apparaît pas dans les attributs des capteurs.

Sans position disponible, le besoin est tout de même enregistré, simplement sans point sur la carte.

## 💊 Soins et rappels

Ajoutez un soin depuis la carte (**Soin**) ou avec le service `add_health_event` : catégorie (vaccin, vermifuge, antiparasitaire, vétérinaire…), intitulé, échéance et, si besoin, **Répéter tous les (jours)**.

- Les échéances sont vérifiées au démarrage et chaque jour à **08:00**. Une notification persistante est créée, et le service `notify` choisi dans les options reçoit aussi le rappel.
- Chaque échéance ne déclenche qu'un seul rappel. Modifier le titre ou la date le réarme.
- **✓ Fait** (ou le service `complete_care`) marque le soin comme effectué et retire sa notification. Pour un soin récurrent, le suivant est créé automatiquement à la date « fait le + N jours ».

Exemple : un vermifuge tous les 90 jours, fait le 2 janvier, est replanifié au 2 avril.

## 🧩 Entités créées

Pour chaque animal (exemple avec `django`) :

| Entité | Contenu |
| --- | --- |
| `sensor.django_profil` | Nom de l'animal; espèce, race, naissance, poids et photo en attributs |
| `sensor.django_evenements` | Nombre d'entrées du journal; journal complet en attribut `records` |
| `sensor.django_dernier_poids` | Dernier poids (kg) |
| `sensor.django_dernier_repas_enregistre` | Dernier repas (g) |
| `sensor.django_derniere_eau_enregistree` | Dernière eau (ml) |
| `sensor.django_evenements_sante` | Nombre de soins enregistrés |
| `sensor.django_promenade_en_cours` | `En cours` ou `À l'arrêt`; départ, besoins et distance en attributs |
| `sensor.django_promenades_aujourd_hui` | Nombre de promenades du jour |
| `sensor.django_dernier_pipi` | Heure du dernier pipi; `minutes_since` et position en attributs |
| `sensor.django_dernier_caca` | Heure du dernier caca; `minutes_since` et position en attributs |
| `sensor.django_promenades_7_jours` | Promenades sur 7 jours glissants; durée totale, moyenne, plus longue, distance, besoins en attributs |
| `sensor.django_distance_promenades_7_jours` | Distance parcourue sur 7 jours (km) |
| `sensor.django_prochain_soin` | Date du prochain soin; intitulé, jours restants, soins en retard en attributs |
| `device_tracker.django_pipi_…` / `…_selles_…` | Un marqueur 💧 / 💩 par besoin géolocalisé des **30 derniers jours** (les plus anciens sont retirés automatiquement, l'historique reste dans le journal) |

S'y ajoutent les capteurs des appareils liés (traceur, distributeur, fontaine) lorsqu'ils sont configurés.

> [!NOTE]
> Les identifiants exacts dépendent de votre installation : les profils créés avant la version 0.5.3 ont des entités sans le nom de l'animal (par exemple `sensor.promenade_en_cours_2`). Vérifiez-les dans **Paramètres → Appareils et services → Pet Manager**.

Le **dernier poids**, les **promenades (7 jours)** et leur **distance** gardent un historique à long terme (statistiques) : courbe de poids sur plusieurs mois avec une carte « Graphique de statistiques ».

## 📋 Blueprints

| Blueprint | Rôle | Importer |
| --- | --- | --- |
| 💧 **Pas de pipi depuis trop longtemps** | Prévient après X heures sans pipi, seulement sur la plage horaire choisie (silencieux la nuit), sans répéter l'alerte | [![Importer](https://my.home-assistant.io/badges/blueprint_import.svg)](https://my.home-assistant.io/redirect/blueprint_import/?blueprint_url=https%3A%2F%2Fgithub.com%2FDujonkev%2Fpet-manager-home-assistant%2Fblob%2Fmain%2Fblueprints%2Fautomation%2Fpet_manager%2Fpas_de_pipi.yaml) |
| 🩺 **Rappel de soin avec bouton « Fait »** | Rappel X jours avant et le jour J, puis chaque jour en cas de retard; le bouton « Fait » de la notification enregistre le soin | [![Importer](https://my.home-assistant.io/badges/blueprint_import.svg)](https://my.home-assistant.io/redirect/blueprint_import/?blueprint_url=https%3A%2F%2Fgithub.com%2FDujonkev%2Fpet-manager-home-assistant%2Fblob%2Fmain%2Fblueprints%2Fautomation%2Fpet_manager%2Frappel_soin.yaml) |
| 🥣 **Croquettes ou eau presque vides** | Prévient quand le distributeur ou la fontaine passe sous un seuil | [![Importer](https://my.home-assistant.io/badges/blueprint_import.svg)](https://my.home-assistant.io/redirect/blueprint_import/?blueprint_url=https%3A%2F%2Fgithub.com%2FDujonkev%2Fpet-manager-home-assistant%2Fblob%2Fmain%2Fblueprints%2Fautomation%2Fpet_manager%2Freserve_basse.yaml) |

Après l'import : **Paramètres → Automatisations et scènes → Blueprints**, puis créez l'automatisation (une par animal ou par capteur).

## 🤖 Exemples d'automatisations

<details>
<summary>💧 Prévenir si pas de pipi depuis 6 heures</summary>

```yaml
alias: Django — sortie nécessaire
triggers:
  - trigger: template
    value_template: >
      {{ now() - states('sensor.django_dernier_pipi') | as_datetime > timedelta(hours=6) }}
actions:
  - action: notify.notify
    data:
      message: Django n'a pas fait pipi depuis plus de 6 h. 🐕
```
</details>

<details>
<summary>🩺 Annoncer la veille qu'un soin arrive</summary>

```yaml
alias: Django — soin demain
triggers:
  - trigger: time
    at: "19:00:00"
conditions:
  - condition: template
    value_template: "{{ state_attr('sensor.django_prochain_soin', 'days_left') == 1 }}"
actions:
  - action: notify.notify
    data:
      message: "Demain : {{ state_attr('sensor.django_prochain_soin', 'title') }} pour Django."
```
</details>

<details>
<summary>🏃 Bilan de la semaine le dimanche soir</summary>

```yaml
alias: Django — bilan hebdomadaire
triggers:
  - trigger: time
    at: "20:00:00"
conditions:
  - condition: time
    weekday: [sun]
actions:
  - action: notify.notify
    data:
      message: >
        Cette semaine : {{ states('sensor.django_promenades_7_jours') }} promenades,
        {{ state_attr('sensor.django_promenades_7_jours', 'total_duration_min') }} min,
        {{ states('sensor.django_distance_promenades_7_jours') }} km.
```
</details>

## 📱 Application Android

Une petite application Android (sans dépendance externe) permet de suivre les promenades depuis le téléphone : **Pipi** et **Caca** sont enregistrés avec la position GPS du téléphone. Elle gère aussi le poids, les repas, l'eau, les soins, le résumé du jour et le journal.

📥 **[Télécharger l'APK de la dernière version](https://github.com/Dujonkev/pet-manager-home-assistant/releases/latest)** (fichier `PetManager-x.y.z.apk` dans les *Assets*).

Au premier lancement, saisissez l'adresse de Home Assistant et un jeton d'accès longue durée (**Profil → Sécurité → Jetons d'accès longue durée**). Détails et compilation : [android/README.md](android/README.md).

## 🍽️ Appareils partagés

Les options de chaque animal permettent d'associer un distributeur de croquettes et une fontaine (par exemple HGSmart S30D et fontaine Tuya) : nourriture restante, batterie, portions réglées, deux bols, niveau d'eau et détection de fuite. Ces mesures deviennent des capteurs Pet Manager et apparaissent dans la carte.

Un appareil partagé ne sait pas quel animal a mangé ou bu : Pet Manager n'attribue donc jamais automatiquement une portion ou une quantité d'eau. Saisissez les consommations dans le journal de chaque animal.

## 🛠️ Services Home Assistant

Domaine `pet_manager`; `pet_id` est requis partout.

| Service | Champs principaux |
| --- | --- |
| `log_weight` | `weight_kg` requis; `note` |
| `log_meal` | `amount_g` requis; `note` |
| `log_water` | `amount_ml` requis; `note` |
| `add_health_event` | `category` et `title` requis; `description`, `due_date`, `repeat_days`, `note` |
| `complete_care` | `event_id` requis; `done_date`, `note`. Planifie le suivant si le soin est récurrent |
| `edit_event` | `event_id` requis; champs à modifier (`repeat_days: 0` retire la récurrence) |
| `delete_event` | `event_id` requis |
| `update_profile` | champs du profil à modifier |
| `get_events` | `type` et `limit` facultatifs ; renvoie le journal (réponse), du plus récent au plus ancien |
| `delete_profile` | supprime le profil, son journal et sa photo locale |
| `start_walk` | démarre une promenade |
| `log_potty` | `potty_type` requis (`pee` ou `poop`); `latitude`, `longitude`, `gps_accuracy`, `source` facultatifs. Promenade active requise |
| `end_walk` | termine et archive la promenade; `note` |

```yaml
action: pet_manager.add_health_event
data:
  pet_id: django
  category: deworming
  title: Vermifuge
  due_date: "2027-01-15"
  repeat_days: 90
```

## 🔒 Données et confidentialité

- Les journaux sont stockés **localement** dans `/config/.storage/`, un fichier par animal. Rien n'est envoyé à un service externe.
- Les photos envoyées depuis la carte sont compressées (640 px, 2 Mo maximum) et enregistrées dans `/config/www/pet_manager/`.
- Les positions GPS ne sont enregistrées qu'au moment d'un besoin et, pour la distance, uniquement pendant une promenade.
- Les diagnostics téléchargeables masquent les notes, photos, positions et tracés.

Pensez à inclure `/config/.storage/` et `/config/www/pet_manager/` dans vos sauvegardes.

## 🩺 Dépannage

<details>
<summary>La carte affiche « Custom element doesn't exist: pet-manager-card »</summary>

Vérifiez que la ressource `/pet_manager/pet-manager-card.js` est ajoutée en type **module**, puis videz le cache du navigateur (ou de l'application mobile).
</details>

<details>
<summary>La carte indique qu'aucune entité ne correspond au pet_id</summary>

Le `pet_id` est en minuscules et sans accents. Retrouvez-le dans les attributs du capteur « Profil » de l'animal.
</details>

<details>
<summary>Les besoins sont enregistrés sans position / la distance reste à 0</summary>

Choisissez une **position GPS prioritaire pour les promenades** dans les options de l'animal, avec une entité qui expose `latitude` et `longitude` (le `device_tracker` de l'application Home Assistant de votre téléphone, par exemple). Vérifiez que la localisation haute précision est activée sur le téléphone pendant la promenade.
</details>

<details>
<summary>Je ne reçois pas les rappels sur mon téléphone</summary>

Sélectionnez votre service `notify.mobile_app_…` dans les options de l'animal. La notification persistante, elle, est toujours créée dans Home Assistant.
</details>

## 📄 Aide, contribution et licence

- **Un problème ?** Ouvrez une [issue](https://github.com/Dujonkev/pet-manager-home-assistant/issues) avec vos versions de Home Assistant et de Pet Manager et les étapes pour le reproduire. Retirez jetons, adresses et données personnelles des journaux.
- **Contribuer :** voir [`CONTRIBUTING.md`](CONTRIBUTING.md). Chaque modification est vérifiée automatiquement (Hassfest, HACS, Ruff, tests, compilation Android).
- **Nouveautés :** voir le [journal des versions](CHANGELOG.md).
- **Licence :** [MIT](LICENSE).
