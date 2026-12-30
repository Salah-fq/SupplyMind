# Phase 4 — LightGBM comparé à la référence

## Modèle

Un seul modèle LightGBM apprend sur les 50 produits et prévoit directement les 28 jours
suivants. Chaque exemple associe ce qui était connu à une date d'origine à la vente d'un des
jours suivants. Les variables sont :

- le niveau récent : moyennes sur 7, 28 et 56 jours, dispersion, part de jours vendus,
  délai depuis la dernière vente ;
- le rythme hebdomadaire : dernière valeur et moyennes du même jour de semaine ;
- le jour prévu : horizon, jour, mois, événement, SNAP, prix et prix relatif aux 56 derniers
  jours.

L'entraînement utilise jusqu'à 104 origines hebdomadaires. Leurs 28 jours cibles se terminent
toujours avant la fenêtre évaluée. Des tests vérifient que modifier les ventes futures ne
change pas la prévision.

## Protocole

Il est identique à celui de la [phase 3](phase-03-silver-baseline.md) : choix sur six fenêtres
d'entraînement, mesure sur deux fenêtres de validation. Les réglages ont été fixés avant le
premier essai ; seul l'objectif a été comparé (WMAPE sur les six fenêtres) :

| Objectif | WMAPE | Biais |
|---|---:|---:|
| **Erreur absolue (L1)** | **39,1 %** | −2,9 % |
| Tweedie | 40,7 % | +0,9 % |
| Poisson | 41,7 % | +4,9 % |

Le test final, de `d_1886` à `d_1913`, n'est **toujours pas évalué**.

## Résultats en validation

| Prévision | MAE | RMSE | WMAPE | Biais |
|---|---:|---:|---:|---:|
| Référence | 3,90 | 8,04 | 44,0 % | −2,4 % |
| **LightGBM** | **3,59** | **7,75** | **40,4 %** | **−12,8 %** |

L'erreur absolue baisse de 8 % : gain de MAE de 0,32 unité, intervalle à 95 % de 0,10 à 0,55
(bootstrap par produit). La prévision s'améliore pour 36 produits sur 50.

| Segment | WMAPE référence | WMAPE LightGBM | Biais LightGBM |
|---|---:|---:|---:|
| Régulier | 39,3 % | 36,8 % | −12,6 % |
| Intermédiaire | 64,4 % | 55,6 % | −8,9 % |
| Intermittent | 137,8 % | 120,6 % | −52,7 % |

## Contrôles

Ces essais, faits après le choix du modèle, n'ont pas servi à le modifier.

| Variante en validation | MAE | Biais | Gain de MAE (IC à 95 %) |
|---|---:|---:|---:|
| Modèle retenu | 3,59 | −12,8 % | 0,10 à 0,55 |
| Deux autres graines aléatoires | 3,57 et 3,58 | −12,4 % et −12,0 % | 0,12 à 0,56 et 0,13 à 0,56 |
| Sans aucun prix | 3,65 | −14,1 % | 0,01 à 0,53 |
| Sans jour de semaine ni horizon | 3,99 | −16,2 % | −0,47 à 0,27 |
| Objectif Poisson | 3,70 | −7,7 % | −0,04 à 0,53 |
| Objectif Tweedie | 3,70 | −10,8 % | −0,10 à 0,54 |

## Limites

- **le modèle sous-estime les ventes de 13 %.** L'objectif L1 vise la médiane, inférieure à la
  moyenne quand les ventes sont irrégulières. Utilisé seul pour commander, il provoquerait
  des ruptures : les quantiles hauts sont nécessaires ;
- pour les produits intermittents, prévoir toujours zéro garderait une erreur absolue plus
  faible (WMAPE de 100 %) ;
- le prix du jour prévu est supposé connu. Sans lui, le gain est plus faible ;
- les deux fenêtres de validation couvrent seulement février et mars 2016 ;
- aucun réglage des paramètres n'a été recherché.

## Commande

```powershell
python -m supplymind evaluate-lightgbm
```

Le calcul prend environ une minute et écrit `reports/lightgbm/metrics.json`, non versionné. Les
variantes ont été calculées séparément et ne font pas partie du pipeline.
