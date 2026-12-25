# Application Android Pet Manager

Petite application Android (Java, sans dépendance externe) pour piloter Pet Manager depuis le téléphone :

![Aperçu de l'application](../docs/appli-android.png)

- **Accueil** : animal et photo (appui dessus pour la changer), derniers besoins, promenade avec chrono et distance, **Pipi** / **Caca** avec la position GPS du téléphone, saisie rapide des repas, de l'eau, du poids et des soins ;
- **Santé** : soins à faire ou en retard avec bouton **« Fait »**, récurrence (`repeat_days`), courbe de poids, carnet à partager avec le vétérinaire ;
- **Stats** : promenades, distance, besoins, nourriture et eau sur 7 ou 30 jours ;
- **Journal** : filtre par type, plan de chaque promenade, modification et suppression ;
- **notification** pendant la promenade et **raccourcis** (appui long sur l'icône) ;
- **carte à tout moment** : position du collier, vue satellite et zones de Home Assistant ;
- **son et lumière du collier** depuis la carte, et sa batterie dans la bulle de l'animal (Pet Manager **0.14.0** et un collier Tractive Plus relié) ;
- **Retrouver** : flèche et distance vers l'animal, d'après la boussole et le GPS du téléphone, utilisés seulement quand cet écran est ouvert ;
- **alerte d'éloignement** pendant une promenade suivie par le téléphone (50, 100 ou 200 m, ou coupée dans les réglages) : elle demande une position du collier de moins d'une minute ;
- **carte en direct** pendant la promenade : téléphone, collier, trajet et distance entre les deux ;
- **widgets** pour l'écran d'accueil : animal, prochains soins et promenade ;
- **hors ligne** : dernières données consultables, actions de promenade gardées et envoyées au retour du réseau (Home Assistant note alors l'heure de l'envoi) ;
- **sécurité** : HTTPS obligatoire, jeton et copie locale chiffrés avec **Android Keystore (AES/GCM)**.

Elle utilise l'API REST de Home Assistant avec un jeton d'accès longue durée et nécessite Pet Manager **0.9.0 ou plus**.

## Carte, satellite et zones

![Carte satellite avec les zones, à l'accueil et en plein écran](../docs/appli-satellite.png)

L'accueil montre la dernière position du collier. Un appui ouvre la carte en plein écran :

- **Satellite / Plan** change le fond de carte, **Zones** affiche ou masque les zones de Home Assistant ;
- **Tout voir** cadre l'animal et toutes les zones, **Recentrer** revient sur l'animal ;
- hors promenade, l'appli ne relance pas le GPS du téléphone : elle utilise la dernière position déjà connue d'Android.

Nécessite Pet Manager **0.13.0** dans Home Assistant pour la position du collier. Avec une version plus ancienne, seules les zones s'affichent.

## Carte en direct

![Carte en direct pendant une promenade](../docs/appli-carte.png)

![Son, lumière et batterie du collier, et écran « Retrouver »](../docs/appli-collier.png)

Elle s'ouvre quand vous lancez une promenade depuis l'appli. Le téléphone relève le trajet jusqu'à la fin, même écran éteint : Android affiche alors une notification permanente. Rien n'est relevé en dehors d'une promenade.

- **Point bleu** : le téléphone. **Bulle** : l'animal, si un collier est relié dans Home Assistant.
- Promenade lancée ailleurs : touchez **Suivre avec ce téléphone** pour prendre le relais.
- Nécessite Pet Manager **0.12.0** dans Home Assistant pour enregistrer le trajet.

## Widgets

![Nouvelle icône et widgets de l'écran d'accueil](../docs/appli-widgets.png)

Dans l'appli : **Réglages → Widgets de l'écran d'accueil**, puis choisissez-en un. Ou, sur l'écran d'accueil : appui long → **Widgets**.

Android limite l'actualisation en arrière-plan à une fois toutes les 15 minutes environ, parfois moins si l'économie de batterie est active. Le bouton ↻ force la mise à jour. Les boutons d'action ouvrent l'appli, qui a besoin d'être au premier plan pour lire la position du téléphone.

Les données affichées sont une petite copie chiffrée, sans trajet ni position.

## Installation

1. Téléchargez `PetManager-<version>.apk` sur le téléphone et ouvrez-le (autorisez l'installation depuis cette source si Android le demande).
2. Au premier lancement, saisissez l'adresse **HTTPS** de Home Assistant et un jeton : **profil → Sécurité → Jetons d'accès longue durée → Créer un jeton**.
3. Autorisez la localisation au premier « Pipi » ou « Caca » pour enregistrer la position du téléphone. Sans autorisation, Pet Manager utilise l'entité de position configurée dans l'intégration.

## Plans et vie privée

Le fond de carte des plans est téléchargé depuis [OpenStreetMap](https://www.openstreetmap.org/copyright), et celui de la vue satellite depuis la [Géoplateforme de l'IGN](https://geoservices.ign.fr). Ces sites voient donc la zone affichée. Choisissez **Aucun** dans les réglages pour ne rien leur demander.

Icônes : [Material Icons](https://github.com/google/material-design-icons) (licence Apache 2.0).

## Compilation

Prérequis : JDK 17+, Android SDK avec `platforms;android-35` et `build-tools;35.0.0`.

```bash
ANDROID_HOME=/chemin/vers/android-sdk ./build.sh
```

L'APK signé est créé dans `build/`. Au premier passage, le script crée une clé de signature `pet-manager.keystore` (ignorée par Git). **Conservez-la** : Android refuse une mise à jour signée avec une autre clé. Pour réutiliser une clé existante : `KEYSTORE=... KEYSTORE_PASSWORD=... ./build.sh`.

## APK joint automatiquement aux releases

À chaque tag `vX.Y.Z`, GitHub Actions compile l'APK et le joint à la release, si ces deux secrets existent (**Settings → Secrets and variables → Actions**) :

- `ANDROID_KEYSTORE_BASE64` : la clé encodée, obtenue avec `base64 -w0 pet-manager.keystore` ;
- `ANDROID_KEYSTORE_PASSWORD` : son mot de passe.

Sans ces secrets, la release est publiée sans APK et un avertissement l'indique.
