# Contribuer à Pet Manager

Les contributions qui améliorent la fiabilité, la clarté et l'usage de l'intégration sont les bienvenues. L'interface et la documentation destinées aux utilisateurs sont en français.

## Signaler un problème

Ouvrez une [issue](https://github.com/Dujonkev/pet-manager-home-assistant/issues) en précisant :

- la version de Home Assistant et de Pet Manager;
- les étapes pour reproduire le problème;
- le résultat attendu et le résultat obtenu;
- les journaux utiles, après avoir supprimé les jetons, adresses et données personnelles.

Pour une évolution importante, décrivez d'abord le besoin dans une issue afin de convenir de la solution.

## Vérifications de la branche `main`

La CI utilise Python 3.12 et vérifie la compilation Python, les fichiers JSON et les fichiers YAML. Depuis la racine du dépôt, ces commandes reproduisent ses contrôles :

```bash
python -m pip install pyyaml
python -m compileall -q custom_components/pet_manager
python -m json.tool custom_components/pet_manager/manifest.json > /dev/null
python -m json.tool custom_components/pet_manager/translations/fr.json > /dev/null
python -m json.tool hacs.json > /dev/null
```

Pour analyser les fichiers YAML :

```bash
python - <<'PY'
import yaml

paths = [
    "custom_components/pet_manager/services.yaml",
    "dashboard-promenades-django.yaml",
    ".github/workflows/validate.yml",
]
for path in paths:
    with open(path, encoding="utf-8") as stream:
        yaml.safe_load(stream)
    print(f"OK : {path}")
PY
```

Ces contrôles sont statiques : ils ne démarrent pas Home Assistant et ne valident pas les intégrations ou appareils d'une installation réelle. Vérifiez manuellement les changements sur une instance de test avant de les utiliser au quotidien. La branche `main` ne dispose pas encore de tests fonctionnels automatisés.

## Principes de développement

- Conserver les données de chaque animal séparées.
- Ne pas supposer que les identifiants d'entités d'une maison sont universels.
- Ne pas attribuer automatiquement un repas ou une quantité d'eau sans donnée qui identifie réellement l'animal.
- Lors d'une migration, préserver les journaux existants et expliquer toute transformation.
- Documenter les options nécessaires et les limites observées.
- Ne pas ajouter de secret, jeton ou donnée personnelle au dépôt.

## Pull requests

Une pull request doit expliquer le besoin, résumer les changements et indiquer les vérifications effectuées. Mentionnez clairement les vérifications manuelles Home Assistant qui restent à faire.
