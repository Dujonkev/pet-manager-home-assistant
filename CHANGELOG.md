# Journal des versions

## 0.5.2 — fiabilisation

- Déclenchement immédiat des rappels lors de l'ajout ou de la modification d'un soin arrivé à échéance.
- Conversion des capteurs liés en valeurs numériques lorsque leur source expose une unité.
- Identifiants dédiés pour les événements GPS afin d'éviter les collisions de marqueurs enregistrés à la même seconde.
- Correction des tests de version et de la validation continue.


## 0.5.1 — correctif de la carte

- Correction du bouton « Supprimer le profil » : il ne déclenche plus par erreur la suppression d'un événement.
- La suppression d'un événement reste limitée aux boutons de l'historique.


Les changements de la version en cours de développement peuvent évoluer avant publication.

## 0.4.1 — branche principale

- Ajout des mesures de poids, des repas, de l'eau, des événements de santé et des promenades par animal.
- Ajout des services pour démarrer et terminer une promenade et enregistrer les besoins.
- Enregistrement local des données dans Home Assistant.
- Ajout d'une entité de localisation pour les événements géolocalisés pendant une promenade active.
- Ajout d'un exemple de tableau de bord des promenades et d'une validation GitHub Actions.
- Documentation française revue pour décrire la configuration et les limites actuelles.

> Cette version de la branche `main` est une préversion. Consultez le README pour connaître les fonctions non disponibles et les limites de validation.
