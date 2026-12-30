# Phase 8 — Test final

## Protocole, écrit avant de lancer le test

Les choix des phases 3 à 7 sont évalués **une seule fois** sur les 28 jours `d_1886` à `d_1913`,
jamais utilisés jusqu'ici. Ils sont figés dans `configs/final_test.toml` et viennent tous des
fenêtres d'entraînement. Les modèles sont réentraînés avec les ventes connues jusqu'à `d_1885`.

Trois questions, fixées d'avance :

1. LightGBM garde-t-il une MAE plus basse que la référence ? En validation : 3,59 contre 3,90.
2. La borne haute couvre-t-elle toujours près de 90 % des ventes ? En validation : 88,6 %.
3. Le constat sur les stocks tient-il : pas de gain démontré de LightGBM ni de l'optimisation ?

Un gain est dit démontré si son intervalle à 95 %, par bootstrap sur les produits, exclut zéro.
Le résultat est publié quel qu'il soit, et aucun modèle n'est modifié ensuite à partir de lui.

*Les sections suivantes ont été écrites après le test. Le protocole ci-dessus, les choix et le code
ont été commités avant (`fd99ecf`).*

## Réponses

1. **Non.** LightGBM ne fait pas mieux que la référence sur l'erreur centrale : 3,50 contre 3,48.
2. **Oui.** La borne haute couvre 92,5 % des ventes, pour un objectif de 90 %.
3. **Oui.** Aucun gain n'est démontré, ni pour LightGBM sur les stocks, ni pour l'optimisation.

## Prévisions

| Mesure | Objectif | Référence | LightGBM |
|---|---:|---:|---:|
| MAE | la plus basse | **3,48** | 3,50 |
| WMAPE | la plus basse | **37,3 %** | 37,4 % |
| Biais | 0 % | −6,8 % | **+0,8 %** |
| Pinball loss | la plus basse | 1,210 | **1,070** |
| Ventes sous ou à la borne haute | 90 % | 81,1 % | **92,5 %** |
| Ventes dans l'intervalle | 80 % | 74,6 % | **84,1 %** |

- gain de MAE : −0,02, intervalle à 95 % de −0,72 à +0,45 : **non démontré** ;
- gain de pinball loss : 0,141 (−12 %), intervalle de 0,031 à 0,279 : **démontré**.

## Pourquoi le gain central disparaît

Un seul produit explique la différence. `FOODS_3_644` ne se vend plus depuis `d_1865`, trois
semaines avant le test. LightGBM en prévoit pourtant 15 par jour, contre 0,6 pour la référence.

LightGBM fait mieux pour 30 produits sur 50, et son gain moyen serait de 0,28 sans ce produit. Ce
calcul fait après coup sert à comprendre, **pas à remplacer le résultat** : reconnaître un produit
qui s'arrête fait partie du travail du modèle.

## Stocks simulés

| Politique, réglage figé | Demande servie | Ruptures | Stock moyen ($) | Coût simulé ($) |
|---|---:|---:|---:|---:|
| Couverture fixe | 95,8 % | 5,9 % | 3 789 | 3 734 |
| Quantile historique | 95,9 % | 5,1 % | **3 716** | 3 129 |
| LightGBM | **96,5 %** | **4,0 %** | 3 901 | **2 933** |

LightGBM sert un peu plus de demande avec un peu plus de stock. Les écarts avec les deux autres
politiques ont tous un intervalle qui contient zéro.

Avec un budget de 0,8 fois les ventes moyennes, l'optimisation change le coût de −1,7 % avec le
quantile historique [−4,1 ; +0,5] et de −12,2 % avec LightGBM [−30,6 ; +0,02]. Le second écart
approche du seuil sans le franchir, et l'entraînement ne montrait que −0,3 %.

Ces simulations durent 28 jours et partent d'un stock de 14 jours : elles sont plus faciles que
celles de validation, et leurs niveaux ne sont pas comparables.

## Contrôles

- avant le test, le même code a retrouvé exactement les scores publiés de la seconde fenêtre de
  validation ;
- les scores du test ont été recalculés depuis le CSV Raw avec un autre code ;
- la commande refuse de remplacer un résultat déjà écrit.

## Suite possible

Corriger le cas des produits arrêtés demande un nouveau test, car celui-ci est maintenant connu. Le
fichier M5 contient encore les jours `d_1914` à `d_1941`, que le projet n'a jamais évalués.

## Commande

```powershell
python -m supplymind run-final-test
```

Le résultat est écrit dans `reports/final_test/metrics.json`, non versionné.
