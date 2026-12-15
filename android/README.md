# Application Android Pet Manager

Petite application Android (Java, sans dépendance externe) pour piloter Pet Manager depuis le téléphone :

- choix de l'animal ;
- promenade : démarrer, **Pipi** / **Caca** avec la position GPS du téléphone, chrono, terminer ;
- poids, repas, eau et soins ;
- résumé du jour, rappels de soins et journal (appui long pour supprimer une entrée).

Elle utilise l'API REST de Home Assistant avec un jeton d'accès longue durée et nécessite Pet Manager **0.5.3 ou plus**.

## Installation

1. Téléchargez `PetManager-<version>.apk` sur le téléphone et ouvrez-le (autorisez l'installation depuis cette source si Android le demande).
2. Au premier lancement, saisissez l'adresse de Home Assistant et un jeton : **profil → Sécurité → Jetons d'accès longue durée → Créer un jeton**.
3. Autorisez la localisation au premier « Pipi » ou « Caca » pour enregistrer la position du téléphone. Sans autorisation, Pet Manager utilise l'entité de position configurée dans l'intégration.

## Compilation

Prérequis : JDK 17+, Android SDK avec `platforms;android-35` et `build-tools;35.0.0`.

```bash
ANDROID_HOME=/chemin/vers/android-sdk ./build.sh
```

L'APK signé est créé dans `build/`. Au premier passage, le script crée une clé de signature `pet-manager.keystore` (ignorée par Git). **Conservez-la** : Android refuse une mise à jour signée avec une autre clé. Pour réutiliser une clé existante : `KEYSTORE=... KEYSTORE_PASSWORD=... ./build.sh`.
