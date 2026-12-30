# Phase 7 — Répartition d'un budget serré

## Objectif

Quand le budget ne suffit pas, quels produits commander d'abord ? Cette phase compare la règle
simple de la [phase 6](phase-06-simulation-stocks.md) à une répartition optimisée. Comme en
phase 6, stocks, coûts, délais et budgets sont **simulés**.

## Méthode

Les deux règles reçoivent les mêmes prévisions et le même budget. Seul le choix des lots change :

- **règle simple** : chaque lot va au produit le plus loin de son stock visé ;
- **règle optimisée** : chaque lot va au produit qui évite le plus de coût de rupture attendu par
  dollar dépensé, d'après douze quantiles de la demande des 8 prochains jours.

Pour un même produit, chaque lot supplémentaire est moins utile que le précédent. Choisir les lots
un par un est donc optimal pour les commandes du jour, à l'arrondi du dernier lot près.

Chaque règle est testée avec deux prévisions : le quantile historique et LightGBM. Le stock visé
est choisi sur les 168 jours d'entraînement, en minimisant le coût simulé, puis mesuré sur les
56 jours de validation. Le budget principal, 0,8 fois les ventes moyennes, a été fixé avant le
premier calcul. Le test final, de `d_1886` à `d_1913`, n'est **toujours pas évalué**.

## Résultats

Validation, avec un budget de 0,8 fois les ventes moyennes :

| Prévision | Règle | Demande servie | Coût simulé ($) |
|---|---|---:|---:|
| Quantile historique | simple | 82,4 % | 22 194 |
| Quantile historique | optimisée | 82,7 % | 21 936 |
| LightGBM | simple | 83,1 % | 21 594 |
| LightGBM | optimisée | 82,0 % | 22 355 |

Changement de coût apporté par la règle optimisée (négatif = mieux), avec un intervalle à 95 % par
bootstrap sur les produits :

| Budget | Quantile historique | LightGBM |
|---:|---:|---:|
| 1,0 | −2,7 % [−4,7 ; −0,8] | +0,7 % [−3,6 ; +7,5] |
| 0,9 | −0,2 % [−3,1 ; +3,4] | −1,8 % [−5,3 ; +1,7] |
| **0,8** | −1,2 % [−2,5 ; +0,1] | +3,5 % [−2,6 ; +10,6] |
| 0,7 | +0,3 % [−1,7 ; +3,7] | −0,9 % [−3,5 ; +3,1] |
| 0,6 | −0,6 % [−4,9 ; +6,5] | −1,3 % [−4,8 ; +4,5] |

**L'optimisation n'apporte pas de gain démontré.** Un seul des dix intervalles exclut zéro, et ce
gain n'existe pas sur l'entraînement (+0,6 %). Sur l'entraînement, les dix écarts restent entre
−1,8 % et +0,6 %.

## Pourquoi

Le coût d'achat vaut 60 % du prix et la pénalité de rupture deux fois le prix, pour **tous** les
produits. Un dollar de budget évite donc le même coût de rupture partout, tant que le lot se vend.
Quand le budget manque, presque tous les lots se vendent : l'ordre des produits compte peu.

Deux essais le confirment, avec un budget de 0,8 et le quantile historique :

- même en donnant à la règle optimisée la vraie demande des 8 prochains jours, le coût ne change que
  de 0,1 % ;
- avec des pénalités de rupture tirées au hasard entre 1, 2 et 4 fois le prix selon le produit, la
  règle optimisée réduit le coût de 1,3 % à 2,2 % en validation, sur trois tirages.

Optimiser devient donc utile si les produits n'ont pas la même importance. M5 ne fournit ni marge ni
coût de rupture par produit : ces valeurs devraient venir d'un vrai magasin.

## Contrôles

- un solveur exact (programmation en nombres entiers) appliqué aux 27 jours limités : le choix lot
  par lot atteint 99,9 % de sa valeur ;
- avec une autre graine aléatoire, l'écart de LightGBM passe de +3,5 % à −3,9 % : c'est du bruit ;
- les mesures de la phase 6 sont identiques après la réorganisation du code.

## Limites

- chaque jour est optimisé séparément : la règle ne garde pas de budget pour la fin de semaine ;
- les limites de la phase 6 restent valables, dont l'absence de péremption.

## Commande

```powershell
python -m supplymind optimise-budget
```

Le calcul prend environ une minute et écrit `reports/allocation/metrics.json`, non versionné. Les
contrôles et les deux essais ont été calculés séparément.
