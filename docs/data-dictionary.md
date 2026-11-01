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
