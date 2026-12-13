# Pet Manager

<p align="center">
  <img src="https://raw.githubusercontent.com/Dujonkev/pet-manager-home-assistant/main/1797117130365.png" alt="Logo Pet Manager" width="420">
</p>

<p align="center">Un carnet local pour suivre le quotidien et les promenades de vos animaux dans Home Assistant.</p>

<p align="center">
  <a href="https://github.com/hacs/integration"><img src="https://img.shields.io/badge/HACS-dépôt%20personnalisé-41BDF5.svg" alt="Dépôt personnalisé HACS"></a>
  <img src="https://img.shields.io/badge/Home%20Assistant-2025.1%2B-blue.svg" alt="Home Assistant 2025.1 ou ultérieur">
  <a href="https://github.com/Dujonkev/pet-manager-home-assistant/actions/workflows/validate.yml"><img src="https://github.com/Dujonkev/pet-manager-home-assistant/actions/workflows/validate.yml/badge.svg?branch=main" alt="Validation GitHub Actions"></a>
  <img src="https://img.shields.io/badge/version-0.4.1--preview-orange" alt="Version 0.4.1 en préversion">
  <img src="https://img.shields.io/badge/langue-fran%C3%A7ais-blue" alt="Documentation en français">
</p>

Pet Manager est une intégration personnalisée Home Assistant. Elle crée un carnet distinct par animal pour ses mesures de poids, repas, eau, événements de santé et promenades. Les données sont conservées localement dans Home Assistant.

> [!WARNING]
> La version 0.4.1 de `main` est une préversion. La CI vérifie la syntaxe et les fichiers de configuration, mais ne remplace pas un essai sur une instance Home Assistant. Faites une sauvegarde et essayez l'intégration sur une instance de test avant un usage quotidien. Une évolution 0.5.0 est en cours dans la [pull request nº 1](https://github.com/Dujonkev/pet-manager-home-assistant/pull/1); cette version n'est pas encore la version de `main`.

## Sommaire

- [Fonctionnalités](#fonctionnalités)
- [Prérequis](#prérequis)
- [Installation](#installation)
- [Créer les profils](#créer-les-profils)
- [Services](#services)
- [Tableau de bord des promenades](#tableau-de-bord-des-promenades)
- [Données et limites](#données-et-limites)
- [Vérifications](#vérifications)
- [Aide et contribution](#aide-et-contribution)

## Fonctionnalités

- Un profil par animal : espèce, race, date de naissance, poids initial et photo sous forme d'URL ou de chemin local.
- Journal de poids, repas, eau, soins et promenades.
- Départ et fin de promenade, avec événements pipi/caca.
- Position GPS ponctuelle d'un besoin, si une entité de localisation Home Assistant fournit latitude et longitude. Aucun suivi continu.
- Capteurs Home Assistant pour le profil, les dernières valeurs enregistrées, les événements de santé et les promenades.
- Sélection facultative d'entités Tractive pour la batterie et l'activité.

La branche `main` ne comprend pas encore de carte graphique Pet Manager, de téléversement de photos, de modification/suppression d'événements ni de rappels automatiques.

## Prérequis

- Home Assistant **2025.1 ou ultérieur**.
- Pour afficher les marqueurs historiques de l'exemple de tableau de bord, installez aussi la carte HACS [auto-entities](https://github.com/thomasloven/lovelace-auto-entities).

## Installation

### Avec HACS

Le dépôt n'étant pas dans la liste officielle HACS, ajoutez-le comme dépôt personnalisé :

1. Ouvrez **HACS → Intégrations**.
2. Choisissez **⋮ → Dépôts personnalisés**.
3. Ajoutez l'adresse `https://github.com/Dujonkev/pet-manager-home-assistant` et choisissez la catégorie **Intégration**.
4. Installez **Pet Manager**, puis redémarrez Home Assistant.

Consultez au besoin les [instructions HACS sur les dépôts personnalisés](https://hacs.dev/docs/faq/custom_repositories/).

### Installation manuelle

1. Téléchargez l'archive ZIP de la branche `main` depuis la page du [dépôt GitHub](https://github.com/Dujonkev/pet-manager-home-assistant).
2. Décompressez l'archive et copiez le dossier `custom_components/pet_manager` dans `/config/custom_components/pet_manager/`.
3. Vérifiez que `manifest.json` se trouve bien dans ce dossier.
4. Redémarrez Home Assistant.

## Créer les profils

1. Ouvrez **Paramètres → Appareils et services → Ajouter une intégration**.
2. Recherchez **Pet Manager** et créez un profil distinct pour chaque animal.
3. Dans les options du profil, sélectionnez si besoin une entité `device_tracker` et des capteurs de batterie ou d'activité.

L'identifiant `pet_id` est généré depuis le nom, en minuscules sans accents et avec des traits de soulignement à la place des espaces (ex. Django devient `django`). Il est utilisé par les services et le tableau de bord.

Les noms d'entités varient d'une installation à l'autre. Vérifiez-les dans **Outils de développement → États** avant de les sélectionner. La documentation précédente contenait des identifiants propres à une maison; ils ne sont pas nécessaires à l'intégration et ont été retirés de ce guide.

## Services

Tous les services utilisent le domaine `pet_manager` et demandent le champ `pet_id`.

| Service | Champs spécifiques |
| --- | --- |
| `log_weight` | `weight_kg` requis; `note` facultatif |
| `log_meal` | `amount_g` requis; `note` facultatif |
| `log_water` | `amount_ml` requis; `note` facultatif |
| `add_health_event` | `category` et `title` requis; `description`, `due_date`, `note` facultatifs |
| `start_walk` | démarre une promenade |
| `log_potty` | `potty_type` requis : `pee` ou `poop`; nécessite une promenade active |
| `end_walk` | termine la promenade; `note` facultatif |

Exemple de pesée dans une action Home Assistant :

```yaml
action: pet_manager.log_weight
data:
  pet_id: django
  weight_kg: 35
  note: Pesée du matin
```

## Tableau de bord des promenades

Le fichier [`dashboard-promenades-django.yaml`](dashboard-promenades-django.yaml) fournit des boutons pour démarrer ou terminer une promenade et enregistrer pipi/caca. Il affiche également les marqueurs GPS historiques à l'aide d'auto-entities.

Pour l'utiliser, ouvrez le tableau de bord Home Assistant en mode édition, ajoutez une carte manuelle et collez le contenu du fichier YAML. Installez d'abord auto-entities depuis HACS. Remplacez `django` dans le YAML si l'identifiant de votre animal est différent.

## Données et limites

- Les journaux sont stockés localement dans le stockage de Home Assistant, séparément par animal.
- Pet Manager ne commande pas le distributeur HGSmart S30D ni la fontaine Tuya.
- Les mesures globales d'un distributeur ou d'une fontaine ne permettent pas de savoir quel animal a mangé ou bu. Aucune consommation n'est attribuée automatiquement.
- La version 0.4.1 ne propose pas encore de rappels automatiques de soins.
- Les positions ne sont enregistrées qu'au moment d'un besoin, pendant une promenade active, et uniquement si le traceur fournit des coordonnées.

## Vérifications

La GitHub Action compile les fichiers Python, valide le JSON, puis analyse les fichiers YAML. Elle n'exécute pas de tests fonctionnels Home Assistant. Consultez l'onglet [Actions](https://github.com/Dujonkev/pet-manager-home-assistant/actions) pour le résultat courant. Un test manuel sur une instance Home Assistant reste nécessaire.

## Aide et contribution

Pour signaler un problème, ouvrez une [issue](https://github.com/Dujonkev/pet-manager-home-assistant/issues) avec la version de Home Assistant, les étapes de reproduction et le résultat attendu. Retirez les jetons, adresses et données personnelles des journaux partagés.

Les commandes de vérification et les principes du projet sont décrits dans [`CONTRIBUTING.md`](CONTRIBUTING.md).
