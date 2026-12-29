# Phase 2 — Compréhension et ingestion de M5

## Objectif métier

Créer une source de données fiable pour les futures prévisions. La phase garde
une copie intacte des fichiers publics et produit une couche Bronze limitée au
périmètre du MVP.

## Source

Les fichiers proviennent de l'archive publique Zenodo du dataset de la
compétition M5 : DOI `10.5281/zenodo.10203108`.

Chaque fichier téléchargé est comparé à l'empreinte MD5 publiée par Zenodo. Un
fichier dont l'empreinte diffère est rejeté. Avant la construction, le schéma des trois
fichiers est contrôlé et leur empreinte SHA-256 est écrite dans le manifeste.

## Séparation des couches

- `data/raw` contient les CSV téléchargés sans modification ;
- `data/bronze` contient le périmètre du MVP au format Parquet ;
- aucune correction de données ni feature métier n'est réalisée en Bronze.

Le format Parquet préserve les types, réduit la taille et permet de lire
seulement certaines colonnes. CSV reste utilisé pour les sources afin de
conserver exactement le format distribué.

## Sélection du portefeuille

Le portefeuille contient 50 produits du magasin `CA_1` et de la catégorie
`FOODS` :

- 20 produits réguliers, vendus lors d'au moins 50 % des jours ;
- 15 produits intermédiaires, vendus lors de 20 % à 50 % des jours ;
- 15 produits intermittents, vendus lors d'au plus 20 % des jours.

Ces proportions sont calculées **depuis la première vente** de chaque produit. M5 inscrit
des zéros avant sa mise en rayon : les compter ferait passer un produit récent et très vendu
pour un produit intermittent. Un produit doit aussi avoir au moins 365 jours d'historique.

Une première version comptait ces zéros. Sur ses 50 produits, 26 étaient mal classés et
aucun des 15 « intermittents » ne l'était réellement. La correction a renouvelé 26 produits.

Dans chaque segment, les produits sont classés par ventes quotidiennes moyennes.
La sélection utilise uniquement la période d'entraînement. Les 84 derniers
jours sont exclus afin de réserver deux fenêtres de validation et une fenêtre
de test de 28 jours.

Cette segmentation est une règle de sélection simple, pas encore une analyse
statistique complète de l'intermittence. La première vente n'est qu'une approximation de la
mise en rayon, et un zéro ultérieur peut encore venir d'une rupture ou d'un retrait.

## Commandes

```powershell
python -m supplymind download-m5
python -m supplymind build-bronze
```

## Sorties Bronze

- `calendar.parquet` ;
- `sales_selected_wide.parquet` ;
- `sell_prices_selected.parquet` ;
- `selected_products.parquet` ;
- `manifest.json` avec dimensions et empreintes des sorties.

## Résultat exécuté

- 50 produits sélectionnés : 20 réguliers, 15 intermédiaires et 15
  intermittents ;
- 50 lignes de ventes et 1 913 colonnes journalières ;
- 11 941 lignes de prix pour les produits sélectionnés ;
- 1 969 jours dans le calendrier ;
- période de sélection : `d_1` à `d_1829` ;
- période réservée : `d_1830` à `d_1913`.

Les fichiers sources et Bronze sont ignorés par Git. Le code, les empreintes
attendues, le dictionnaire et les règles de sélection restent versionnés.
