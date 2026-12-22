# Contribuer à Pet Manager

Merci de vouloir améliorer Pet Manager. Les propositions qui améliorent la fiabilité, l'accessibilité ou la clarté de l'interface en français sont les bienvenues.

## Avant de commencer

- Ouvrez une issue pour décrire un problème ou une modification importante.
- Pour un bogue, indiquez la version de Home Assistant, la version de Pet Manager, les étapes de reproduction et le résultat attendu.
- Retirez les jetons d'accès, adresses publiques et données personnelles des captures ou journaux.
- Ne présumez pas qu'un compteur partagé permet d'attribuer une consommation à un animal. Toute attribution doit s'appuyer sur un capteur qui identifie réellement l'animal.

## Environnement de développement

Le dépôt utilise Python 3.13 pour ses vérifications automatisées. Il faut également Node.js pour contrôler le JavaScript de la carte. Depuis la racine du dépôt, installez les dépendances de validation :

```bash
python -m pip install pytest pytest-homeassistant-custom-component pyyaml
```

## Vérifications

Lancez les mêmes commandes que la CI avant d'ouvrir une pull request :

```bash
python -m compileall -q custom_components/pet_manager
python -m unittest discover -s tests -v
pytest -q tests/test_homeassistant.py
node --check custom_components/pet_manager/www/pet-manager-card.js
python -m json.tool custom_components/pet_manager/manifest.json > /dev/null
python -m json.tool custom_components/pet_manager/translations/fr.json > /dev/null
python -m json.tool hacs.json > /dev/null
```

Vérifiez aussi les fichiers YAML :

```bash
python - <<'PY'
import yaml

paths = [
    "custom_components/pet_manager/services.yaml",
    "examples/dashboard-walks.yaml",
    "examples/carte-resume-jour.yaml",
    ".github/workflows/validate.yml",
]
for path in paths:
    with open(path, encoding="utf-8") as stream:
        yaml.safe_load(stream)
    print(f"OK : {path}")
PY
```

Les vérifications automatisées ne remplacent pas un essai manuel sur une instance Home Assistant de test. Pour les changements qui touchent aux options, services, rappels, photos ou cartes, ajoutez ou mettez à jour les tests pertinents et vérifiez le parcours dans Home Assistant.

## Principes du projet

- Garder l'interface utilisateur et la documentation en français.
- Conserver les données de chaque animal séparées et utiliser des identifiants d'événements stables.
- Ne pas supprimer ni remplacer des données existantes lors d'une migration.
- Vérifier les entités configurables; ne pas supposer que les noms d'entités d'une maison sont universels.
- Décrire clairement les limites et toute configuration requise.
- Ne jamais inclure de secrets ou de données personnelles dans le dépôt.

## Pull requests

Une pull request utile décrit le problème, le changement apporté et la manière dont il a été vérifié. Indiquez explicitement si une vérification manuelle Home Assistant reste à faire.

