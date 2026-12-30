# Données locales

Ce dossier contient les données locales du projet :

- `raw/` : fichiers M5 originaux et immuables ;
- `bronze/` : copie ingérée avec métadonnées techniques ;
- `silver/` : données nettoyées et contrôlées ;
- `gold/` : tables prêtes pour la modélisation et la restitution.

Les fichiers de données ne sont pas versionnés dans Git. Les scripts
d'ingestion devront permettre de reconstruire chaque couche. Les trois fichiers
M5 initialement attendus sont :

- `sales_train_validation.csv` ;
- `calendar.csv` ;
- `sell_prices.csv`.

`python -m supplymind download-m5` les télécharge et `python -m supplymind build-bronze`
construit la couche Bronze, puis `build-silver` la couche Silver. La couche Gold n'existe pas
encore.

