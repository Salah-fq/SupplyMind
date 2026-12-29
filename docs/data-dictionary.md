# Dictionnaire initial des données M5

Ce document décrit la structure observée dans les fichiers Raw officiels. Il ne
constitue pas encore un rapport de qualité Silver.

## `calendar.csv`

Une ligne correspond à un jour. Le fichier observé contient 1 969 lignes et 14
colonnes. `d` est l'identifiant temporel utilisé dans les ventes et `wm_yr_wk`
identifie la semaine utilisée dans les prix. Les autres colonnes décrivent la
date, le calendrier, les événements et les indicateurs SNAP par État.

## `sales_train_validation.csv`

Une ligne correspond à un couple produit-magasin. Le fichier observé contient
30 490 lignes et 1 919 colonnes : six identifiants suivis de 1 913 ventes
quotidiennes, de `d_1` à `d_1913`.

Les ventes observées sont utilisées comme approximation de la demande. Une vente
nulle ne permet pas, à elle seule, de distinguer une absence de demande d'une
indisponibilité du produit.

## `sell_prices.csv`

Une ligne correspond au prix d'un produit dans un magasin pendant une semaine.
Le fichier observé contient 6 841 121 lignes et quatre colonnes : `store_id`,
`item_id`, `wm_yr_wk` et `sell_price`.

La jointure quotidienne avec les ventes passera plus tard par `calendar.csv` :

```text
sales.d -> calendar.d -> calendar.wm_yr_wk -> sell_prices.wm_yr_wk
```

# Couche Bronze

`calendar.parquet` reprend `calendar.csv` sans modification.

## `sales_selected_wide.parquet`

Une ligne représente un couple produit-magasin. Le fichier contient 50 lignes
et 1 919 colonnes : six colonnes d'identification et 1 913 colonnes de ventes
quotidiennes.

| Colonne | Signification |
|---|---|
| `id` | Identifiant complet de la série produit-magasin |
| `item_id` | Identifiant du produit |
| `dept_id` | Département auquel appartient le produit |
| `cat_id` | Catégorie du produit, ici `FOODS` |
| `store_id` | Magasin, ici `CA_1` |
| `state_id` | État américain, ici `CA` |
| `d_1` à `d_1913` | Nombre d'unités vendues pendant chaque jour |

Ce format est dit « large » : chaque jour est une colonne. Il est conservé en
Bronze pour rester proche de la source. La couche Silver passera les ventes au
format long, avec une ligne par produit et par date.

## `sell_prices_selected.parquet`

Une ligne représente le prix d'un produit dans un magasin pour une semaine
Walmart. Le fichier Bronze contient 11 941 lignes.

| Colonne | Signification |
|---|---|
| `store_id` | Identifiant du magasin |
| `item_id` | Identifiant du produit |
| `wm_yr_wk` | Identifiant de la semaine Walmart |
| `sell_price` | Prix de vente du produit pendant la semaine |

Le prix est hebdomadaire alors que les ventes sont quotidiennes. La jointure
future suivra donc `ventes.d → calendrier.wm_yr_wk → prix.wm_yr_wk`, avec
`store_id` et `item_id` pour identifier le produit-magasin.

## `selected_products.parquet`

Ce fichier documente pourquoi chaque produit appartient au portefeuille.

| Colonne | Signification |
|---|---|
| `id` à `state_id` | Identifiants repris du fichier de ventes |
| `active_days_train` | Jours entre la première vente et `d_1829` inclus |
| `mean_daily_sales_train` | Ventes quotidiennes moyennes sur ces jours |
| `total_sales_train` | Ventes totales sur `d_1:d_1829` |
| `nonzero_share_train` | Proportion de ces jours avec au moins une vente |
| `demand_segment` | Segment `regular`, `medium` ou `intermittent` |

La segmentation sert uniquement à obtenir un portefeuille diversifié. Elle ne
constitue pas encore l'analyse statistique de la demande prévue en phase 4.

## `manifest.json`

Le manifeste enregistre :

- le périmètre utilisé ;
- la période de sélection ;
- les dimensions de chaque sortie ;
- une empreinte SHA-256 de chaque fichier Raw et MD5 de chaque fichier Bronze.

MD5 permet ici de détecter une modification ou une corruption accidentelle. Ce
n'est pas un mécanisme de sécurité cryptographique moderne.
