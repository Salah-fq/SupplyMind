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
