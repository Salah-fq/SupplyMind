# Données locales

Ce dossier accueillera les données du projet à partir de la phase 2 :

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

Aucun de ces fichiers n'est encore présent ou considéré comme ingéré.

