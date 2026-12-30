# Phase 5 — Prévisions par quantiles

## Objectif

Donner, pour chaque produit et chaque jour, une borne basse (q10), un centre (q50) et une borne
haute (q90). Une borne haute fiable doit couvrir les ventes 90 % du temps.

## Méthode

Trois modèles LightGBM utilisent les variables et les réglages de la
[phase 4](phase-04-lightgbm.md). Le centre est le modèle L1 déjà évalué, car L1 vise la
médiane. Les trois prévisions sont triées pour que les bornes ne se croisent jamais.

Deux références simples servent de comparaison : les quantiles des 56 derniers jours et ceux du
même jour de semaine sur 8 semaines. La seconde est retenue sur les six fenêtres
d'entraînement (pinball loss de 1,471 contre 1,492).

Le protocole reste celui de la [phase 3](phase-03-silver-baseline.md). Le test final, de
`d_1886` à `d_1913`, n'est **toujours pas évalué**.

## Résultats en validation

| Mesure | Objectif | Référence | LightGBM |
|---|---:|---:|---:|
| Pinball loss | la plus basse | 1,351 | **1,177** |
| Ventes sous ou à la borne haute | 90 % | 82,1 % | **88,6 %** |
| Ventes sous la borne basse | 10 % au plus | 10,5 % | 11,2 % |
| Ventes dans l'intervalle | 80 % | 71,6 % | **77,4 %** |
| Largeur moyenne (unités) | — | 7,8 | 10,9 |

La pinball loss baisse de 13 % : gain de 0,174, intervalle à 95 % de 0,062 à 0,312 (bootstrap
par produit). Elle s'améliore pour 37 produits sur 50.

| Groupe | Sous ou à la borne haute | Sous la borne basse | Dans l'intervalle |
|---|---:|---:|---:|
| Régulier | 87,0 % | 10,4 % | 76,6 % |
| Intermédiaire | 90,2 % | 8,3 % | 81,9 % |
| Intermittent | 89,3 % | 15,4 % | 73,9 % |
| Première fenêtre | 87,6 % | 6,0 % | 81,6 % |
| Seconde fenêtre | 89,7 % | 16,5 % | 73,2 % |

## Contrôles

- deux autres graines aléatoires donnent 88,6 % et 88,3 % pour la borne haute. La borne basse
  est moins stable : 9,3 % et 8,2 % ;
- une calibration fondée sur les erreurs des deux fenêtres précédentes a été essayée. Sur les
  fenêtres de choix, elle ne changeait pas la pinball loss (1,194) : elle a été retirée ;
- les scores ont été recalculés depuis le CSV Raw avec un autre code.

## Limites

- les bornes sont un peu optimistes : l'intervalle contient 77 % des ventes au lieu de 80 % ;
- 88,6 % est une moyenne : pour 6 produits sur 50, la borne haute couvre moins de 80 % des
  jours ;
- **ces bornes sont quotidiennes.** Additionner sept bornes hautes ne donne pas la borne haute
  d'une semaine : en validation, la somme couvre 92,5 % des semaines et vaut 1,55 fois les
  ventes. La simulation des stocks devra prévoir directement la demande sur le délai ;
- les ventes restent une approximation de la demande : une rupture passée abaisse les bornes ;
- la validation couvre seulement février et mars 2016.

## Commande

```powershell
python -m supplymind evaluate-quantiles
```

Le calcul prend environ une minute et écrit `reports/quantiles/metrics.json`, non versionné. Les
contrôles ont été calculés séparément et ne font pas partie du pipeline.
