# Pet Manager

<p align="center">
  <img src="https://raw.githubusercontent.com/Dujonkev/pet-manager-home-assistant/main/1797117130365.png" alt="Logo Pet Manager" width="420">
</p>

<p align="center">
  Carnet de santé et de vie pour vos animaux, intégré à Home Assistant.
</p>

<p align="center">
  <a href="https://github.com/hacs/integration"><img src="https://img.shields.io/badge/HACS-dépôt%20personnalisé-41BDF5.svg" alt="Dépôt personnalisé HACS"></a>
  <img src="https://img.shields.io/badge/Home%20Assistant-2025.1%2B-blue.svg" alt="Home Assistant 2025.1 ou ultérieur">
  <a href="https://github.com/Dujonkev/pet-manager-home-assistant/actions/workflows/validate.yml"><img src="https://github.com/Dujonkev/pet-manager-home-assistant/actions/workflows/validate.yml/badge.svg?branch=main" alt="Validation GitHub Actions"></a>
  <img src="https://img.shields.io/badge/version-0.5.3-blue" alt="Version 0.5.3 publiée">
  <img src="https://img.shields.io/badge/langue-fran%C3%A7ais-blue" alt="Interface en français">
</p>

Pet Manager garde un dossier séparé pour chaque animal : profil, poids, repas, eau, soins, rappels et promenades. L'intégration fournit aussi une carte Lovelace pour consulter et modifier ces informations depuis Home Assistant.

> [!NOTE]
> La version 0.5.3 est publiée sur la branche `main`. Les contrôles automatisés ne remplacent pas la vérification sur une instance Home Assistant de test. Faites une sauvegarde avant toute mise à jour.

## Sommaire

- [Fonctionnalités](#fonctionnalités)
- [Prérequis](#prérequis)
- [Installation](#installation)
- [Première configuration](#première-configuration)
- [Carte Lovelace](#carte-lovelace)
- [Promenades et localisation](#promenades-et-localisation)
- [Appareils partagés](#appareils-partagés)
- [Services Home Assistant](#services-home-assistant)
- [Données et confidentialité](#données-et-confidentialité)
- [Vérifications et limites](#vérifications-et-limites)
- [Aide et contribution](#aide-et-contribution)

## Fonctionnalités

- Un profil indépendant par animal : nom, espèce, race, date de naissance, poids et photo.
- Un journal de poids, repas, eau, soins, médicaments, vaccins et rendez-vous vétérinaires.
- Une carte de gestion pour ajouter, modifier ou supprimer les profils et les événements.
- Des rappels de soins sous forme de notification persistante Home Assistant et, si configuré, via un service `notify`.
- Des promenades avec durée, distance parcourue et événements pipi/caca.
- Des capteurs « Dernier pipi » / « Dernier caca », un bilan des promenades sur 7 jours et le prochain soin à faire, utilisables dans les automatisations.
- Des soins récurrents (vermifuge, antiparasitaire, vaccin…) : un clic sur « Fait » planifie automatiquement le suivant.
- Les besoins géolocalisés apparaissent sur la carte Home Assistant avec un 💧 (pipi) ou un 💩 (caca).
- Des coordonnées GPS ponctuelles au moment d'un besoin, si le traceur sélectionné fournit latitude et longitude.
- Des capteurs Home Assistant pour les profils, les journaux, les dernières valeurs et les promenades.
- La possibilité d'associer des capteurs Tractive de batterie et d'activité à un profil.

## Prérequis

- Home Assistant **2025.1 ou ultérieur**.
- Pour l'installation par HACS : HACS installé et accès au dépôt GitHub.
- Pour la carte des promenades : la carte HACS [auto-entities](https://github.com/thomasloven/lovelace-auto-entities).

## Installation

### Avec HACS

[![Ouvrir dans HACS](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=Dujonkev&repository=pet-manager-home-assistant&category=integration)

Ajoutez le dépôt comme dépôt personnalisé HACS ([instructions HACS](https://hacs.dev/docs/faq/custom_repositories/)) :

1. Ouvrez **HACS → Intégrations**.
2. Ouvrez le menu **⋮**, choisissez **Dépôts personnalisés**.
3. Ajoutez `Dujonkev/pet-manager-home-assistant`, avec la catégorie **Intégration**.
4. Recherchez **Pet Manager**, installez-le, puis redémarrez Home Assistant.

HACS installe la version publiée depuis la branche par défaut `main`.

### Installation manuelle

1. Téléchargez l'archive ZIP de la branche souhaitée et décompressez-la.
2. Copiez `custom_components/pet_manager` dans `/config/custom_components/pet_manager/`.
3. Vérifiez la présence de `manifest.json` dans ce dossier.
4. Redémarrez Home Assistant.

Après l'installation :

1. Ouvrez **Paramètres → Appareils et services → Ajouter une intégration**.
2. Recherchez **Pet Manager** et créez un profil par animal.
3. Ouvrez les options de chaque profil pour sélectionner ses entités de localisation ou ses capteurs facultatifs.

## Première configuration

L'identifiant interne `pet_id` est créé à partir du nom : minuscules, accents retirés et espaces remplacés par des traits de soulignement (par exemple, **Django** devient `django`). Utilisez cet identifiant dans les cartes et les appels de service.

Chaque profil expose des options facultatives pour un traceur GPS (par exemple Tractive), sa batterie et son activité. L'entité de localisation choisie dans l'option « localisation de promenade » est consultée en premier; le traceur général sert de repli. Vérifiez les noms réels dans **Outils de développement → États** avant de les choisir.

## Carte Lovelace

L'intégration expose automatiquement la ressource JavaScript :

```text
/pet_manager/pet-manager-card.js
```

Ajoutez-la une fois dans **Paramètres → Tableaux de bord → Ressources** :

```yaml
url: /pet_manager/pet-manager-card.js
type: module
```

Ajoutez ensuite une **carte manuelle** pour chaque animal :

```yaml
type: custom:pet-manager-card
pet_id: django
```

Options facultatives : `profile_entity`, `events_entity`, `walk_entity` (capteur « Promenade en cours ») et `shared_entities` (liste d'entités), si la détection automatique ne convient pas.

Remplacez `django` par le `pet_id` voulu pour les autres animaux. La carte retrouve automatiquement le profil et le journal à partir de l'attribut `pet_id` des capteurs, sans dépendre de leurs identifiants générés par Home Assistant.

La carte permet de modifier le profil, de saisir le poids, les repas et l'eau, et de gérer les soins et autres événements. La suppression d'un profil efface aussi son journal; l'interface demande confirmation.

## Application Android

Le dossier [`android/`](android/) contient une petite application Android pour suivre les promenades depuis le téléphone : Pipi et Caca y sont enregistrés avec la position GPS du téléphone. L'APK est joint aux releases GitHub; voir [android/README.md](android/README.md) pour l'installation et la compilation.

## Promenades et localisation

Le fichier [`dashboard-promenades-django.yaml`](dashboard-promenades-django.yaml) est un exemple Lovelace avec commandes de promenade et historique cartographique. Il nécessite la carte HACS auto-entities indiquée dans les prérequis.

Lors de l'enregistrement d'un besoin pendant une promenade, Pet Manager lit les coordonnées disponibles à cet instant. Si aucune entité sélectionnée ne fournit de latitude et de longitude, l'événement est tout de même enregistré sans position.

**Distance :** uniquement pendant une promenade active, Pet Manager suit l'entité de localisation choisie (« localisation de promenade », sinon le traceur) pour calculer la distance parcourue. Les positions imprécises (plus de 50 m) et les déplacements de moins de 10 m sont ignorés. Le suivi s'arrête dès la fin de la promenade; le tracé est conservé localement (300 points au plus) et n'est pas exposé dans les attributs des capteurs.

Exemple d'automatisation avec le capteur « Dernier pipi » :

```yaml
triggers:
  - trigger: template
    value_template: >
      {{ now() - states('sensor.django_dernier_pipi') | as_datetime > timedelta(hours=6) }}
actions:
  - action: notify.notify
    data:
      message: Django n'a pas fait pipi depuis plus de 6 h.
```

## Appareils partagés

Pour chaque animal, les options permettent d'associer les mesures d'un distributeur de croquettes et d'une fontaine (par exemple un HGSmart S30D et une fontaine Tuya) : nourriture restante, batterie, portions réglées, niveau d'eau et détection de fuite. Deux capteurs de bol peuvent aussi être sélectionnés; leur rôle doit être vérifié sur l'installation avant de les interpréter.

Ces mesures sont exposées comme capteurs Pet Manager et apparaissent dans la carte de l'animal lorsqu'elles sont configurées. Vérifiez chaque entité proposée dans **Outils de développement → États**.

Les mesures d'un compteur partagé ne permettent pas de déterminer quel animal a mangé ou bu. Pet Manager n'attribue donc pas automatiquement une portion ou une quantité d'eau à un animal. Saisissez les consommations manuellement dans le journal individuel.

## Services Home Assistant

Les services sont disponibles sous le domaine `pet_manager`. `pet_id` est requis pour chaque service.

| Service | Champs principaux |
| --- | --- |
| `log_weight` | `weight_kg` requis; `note` facultatif |
| `log_meal` | `amount_g` requis; `note` facultatif |
| `log_water` | `amount_ml` requis; `note` facultatif |
| `add_health_event` | `category` et `title` requis; `description`, `due_date`, `repeat_days` (soin récurrent), `note` facultatifs |
| `complete_care` | `event_id` requis; marque le soin comme fait et planifie le suivant s'il est récurrent; `done_date`, `note` facultatifs |
| `edit_event` | `event_id` requis; champs de l'événement à modifier |
| `delete_event` | `event_id` requis |
| `update_profile` | champs du profil à modifier |
| `delete_profile` | supprime le profil, son journal et ses données photo locales |
| `start_walk` | démarre une promenade |
| `log_potty` | `potty_type` requis : `pee` ou `poop`; nécessite une promenade active |
| `end_walk` | termine la promenade et archive sa durée et sa distance; `note` facultatif |

Exemple pour enregistrer le poids :

```yaml
action: pet_manager.log_weight
data:
  pet_id: django
  weight_kg: 35
  note: Pesée du matin
```

Les rappels de soins sont contrôlés au démarrage de l'intégration et chaque jour à **08:00**. Une échéance dépassée est aussi signalée au prochain contrôle. Une notification persistante est toujours créée; un service `notify` sélectionné dans les options reçoit également le rappel s'il est disponible. La notification est envoyée une seule fois par échéance. Modifier le titre ou la date réarme le rappel.

## Données et confidentialité

Les journaux sont stockés localement dans le stockage de Home Assistant, dans un espace distinct par animal. Les données ne sont pas envoyées à un service externe par cette intégration. Les photos téléversées depuis la carte sont compressées en JPEG, limitées à 640 pixels et 2 Mo, puis enregistrées dans `/config/www/pet_manager/`; le profil conserve leur chemin `/local/pet_manager/...`. Les photos fournies sous forme d'URL restent des liens externes.

Incluez le dossier `/config/.storage/` et les éventuelles photos sous `/config/www/pet_manager/` dans vos sauvegardes Home Assistant.

## Vérifications et limites

GitHub Actions compile les fichiers Python, exécute les tests du dépôt et d'intégration, vérifie le JavaScript de la carte, valide les fichiers JSON et analyse les fichiers YAML. Consultez l'onglet **Actions** pour l'état du dernier passage.

Ces contrôles automatisés ne valident pas chaque installation, entité ou appareil réel. Avant un usage quotidien, testez l'ajout d'un profil, les modifications et suppressions, un rappel, et une promenade sur une instance de test.

- L'attribution automatique des repas et de l'eau nécessite une mesure qui identifie réellement l'animal.
- Les rappels push dépendent d'un service `notify` présent et sélectionné dans les options du profil.
- La carte des promenades dépend de la carte HACS auto-entities.

## Versions

Consultez le [journal des versions](CHANGELOG.md). La fiche HACS est présentée dans [`info.md`](info.md).

## Aide et contribution

Pour signaler un problème, ouvrez une [issue](https://github.com/Dujonkev/pet-manager-home-assistant/issues) en indiquant votre version de Home Assistant, la version de Pet Manager et les étapes pour reproduire le problème. Retirez les jetons, adresses et données personnelles des journaux partagés.

Les étapes de développement et les vérifications à lancer sont décrites dans [`CONTRIBUTING.md`](CONTRIBUTING.md).

## Licence

Pet Manager est distribué sous licence [MIT](LICENSE).
