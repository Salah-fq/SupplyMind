# Phase 6 — Simulation des stocks

## Objectif

Savoir si les prévisions par quantiles aident à mieux commander qu'une règle simple. M5 ne
contient ni stock, ni coût, ni délai : **tous les résultats de cette page sont simulés**.

## Simulation

Chaque jour suit le même ordre : livraison, commande le matin, puis ventes. Une demande non servie
est perdue. Une commande arrive 7 jours plus tard, par lots de 6 unités.

Comme on commande chaque jour, le stock visé doit couvrir 8 jours. La demande est prévue
directement sur cette somme de 8 jours, car additionner des bornes quotidiennes la surestime
([phase 5](phase-05-quantiles.md)).

Les hypothèses viennent du [cadrage](phase-0-cadrage.md) et de `configs/project.toml`. Deux
valeurs manquaient et ont été fixées avant le premier calcul :

- budget hebdomadaire : 1,2 fois le coût d'achat des ventes moyennes des 56 derniers jours ;
- capacité, commandes en cours comprises : 21 jours de ces ventes.

Ces deux limites sont recalculées tous les 28 jours avec les ventes connues. Quand elles bloquent,
chaque lot va au produit le plus loin de sa cible. Cette règle est commune à toutes les politiques.

## Politiques comparées

| Politique | Stock visé | Réglage retenu |
|---|---|---:|
| Couverture fixe (naïve) | ventes moyennes de 28 jours × (8 + jours de sécurité) | 2 jours |
| Quantile historique | quantile des sommes de 8 jours sur les 56 derniers jours | q90 |
| LightGBM | quantile prévu de la demande des 8 prochains jours | q85 |

Le réglage est choisi sur 168 jours d'entraînement : le plus petit stock qui sert au moins 95 % de
la demande. Il est ensuite figé et mesuré sur les 56 jours de validation. LightGBM est réentraîné
tous les 28 jours et ses variables sont mises à jour chaque jour. Le test final, de `d_1886` à
`d_1913`, n'est **toujours pas évalué**.

## Résultats en validation

| Mesure | Couverture fixe | Quantile historique | LightGBM |
|---|---:|---:|---:|
| Demande servie (objectif 95 %) | 92,7 % | 93,8 % | 93,8 % |
| Produits-jours en rupture | 7,6 % | 6,7 % | **5,6 %** |
| Valeur moyenne du stock ($) | 2 816 | **2 724** | 2 921 |
| Coût simulé, stockage et ruptures ($) | 11 953 | 9 075 | **8 893** |
| Budget utilisé | 74 % | 77 % | 79 % |
| Capacité utilisée | 51 % | 52 % | 52 % |

Comparer les coûts ne suffit pas : une politique qui stocke plus a moins de ruptures. Le tableau
suivant donne donc la valeur du stock nécessaire pour servir 95 % de la demande, interpolée entre
les réglages testés.

| Stock pour servir 95 % ($) | Couverture fixe | Quantile historique | LightGBM |
|---|---:|---:|---:|
| Entraînement, 168 jours | 2 935 | 2 948 | 2 913 |
| Validation, 56 jours | 3 495 | **2 953** | 3 244 |

**LightGBM n'apporte pas de gain démontré.** Sur l'entraînement, les trois politiques demandent le
même stock, à 2 % près. En validation, LightGBM fait mieux que la couverture fixe, mais moins bien
qu'un simple quantile historique. Avec les réglages retenus, les intervalles à 95 % (bootstrap par
produit) contiennent tous zéro :

| LightGBM comparé à | Demande servie | Valeur du stock |
|---|---:|---:|
| Couverture fixe | −1,3 à +4,5 points | −5 % à +18 % |
| Quantile historique | −1,3 à +1,8 point | −2 % à +21 % |

Une meilleure prévision quotidienne ne suffit donc pas à réduire le stock. Sur une somme de
8 jours, une partie des erreurs quotidiennes se compense déjà.

## Ce que les hypothèses imposent

Garder une unité un jour coûte 0,1 % de son prix d'achat, alors qu'une vente perdue coûte deux fois
son prix de vente. Les ruptures pèsent ainsi 98 % du coût simulé, et stocker davantage paraît presque
toujours rentable. Ces coûts ignorent la péremption, essentielle pour des produits alimentaires.
C'est pourquoi les politiques sont comparées à service égal, et non sur le seul coût.

## Contrôles

- un second code, écrit produit par produit depuis le CSV Raw, retrouve les mêmes stocks de fin de
  journée pour les 50 produits et les deux politiques simples ;
- avec un délai de 3 ou 14 jours, LightGBM ne demande toujours pas moins de stock que le quantile
  historique de façon stable. Pour 14 jours, le stock initial passe à 21 jours et la capacité à 35 ;
- une autre graine aléatoire donne 93,7 % de demande servie et un stock de 3 170 $ pour servir 95 % ;
- prévoir une demande rapportée à la taille du produit, essayé sur l'entraînement seulement, change
  le stock nécessaire d'environ 2 % dans le meilleur cas : la version simple est conservée ;
- avec un budget réduit à 1,0 fois les ventes moyennes, le service baisse à 91,3 %, 92,3 % et 93,2 %.
  Sans aucune limite, il ne change pas : budget et capacité ne bloquent pas les réglages retenus.

## Limites

- aucune politique n'atteint 95 % en validation, alors que toutes l'atteignaient sur l'entraînement ;
- la demande perdue est supposée connue, alors qu'un vrai magasin ne voit que ses ventes ;
- le calendrier et les prix des 8 prochains jours sont supposés connus ;
- 56 jours et un seul magasin restent un petit échantillon ;
- la répartition sous budget est une règle simple, pas encore une optimisation.

## Commande

```powershell
python -m supplymind simulate-stock
```

Le calcul prend environ une minute et écrit `reports/inventory/metrics.json`, non versionné. Les
contrôles ont été calculés séparément, sauf ceux sur le budget et la capacité.
