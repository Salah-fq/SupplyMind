# Phase 9 — Produits en pause

## Protocole, écrit avant de lancer le second test

Au [test final](phase-08-test-final.md), un produit qui ne se vendait plus a effacé le gain de
LightGBM. Cette phase cherche une correction, puis la mesure **une seule fois** sur `d_1914` à
`d_1941`, 28 jours dont les ventes n'ont jamais été évaluées.

### Ce que montrent les jours connus

- Les pauses sont fréquentes : 34 produits sur 50 ont déjà passé au moins 14 jours sans vente.
- Pour un produit qui se vendait plus d'un jour sur deux, une pause de 7 à 13 jours est suivie de
  28 jours sans aucune vente dans 62 % des cas. La médiane attendue est donc zéro.
- Les reprises existent : `FOODS_3_090` est reparti à 45 ventes par jour.

### Correction retenue

**Après 7 jours sans vente, la prévision centrale vaut zéro.** Le modèle et ses bornes ne changent
pas : la borne haute doit encore couvrir une reprise.

Le choix est fait sur 25 fenêtres d'entraînement, de `d_1465` à `d_1829`, espacées de 14 jours :

| Version | MAE | Gain sur le modèle initial [IC à 95 %] | Fenêtres gagnées |
|---|---:|---:|---:|
| Modèle initial | 4,136 | — | — |
| **Zéro après 7 jours** | 4,079 | +0,058 [−0,070 ; +0,164] | 17 sur 25 |
| Zéro après 14 jours | 4,098 | +0,039 [−0,088 ; +0,136] | 16 sur 25 |
| Zéro après 21 jours | 4,086 | +0,050 [−0,049 ; +0,128] | 18 sur 25 |
| Variables sur la pause | 4,160 | −0,024 [−0,070 ; +0,020] | 10 sur 25 |
| Variables et zéro après 7 jours | 4,070 | +0,066 [−0,082 ; +0,190] | 16 sur 25 |

La dernière version gagne 0,009 de plus, trop peu pour justifier trois variables supplémentaires.
Le gain attendu est faible, environ 1,4 %, et n'est pas démontré. Sur les deux fenêtres de
validation, la correction ne change presque rien (3,594 contre 3,588).

### Questions fixées d'avance

1. Le modèle corrigé a-t-il une MAE plus basse que la référence ?
2. La correction améliore-t-elle le modèle initial ?
3. La borne haute couvre-t-elle toujours près de 90 % des ventes ?

Un gain est dit démontré si son intervalle à 95 %, par bootstrap sur les produits, exclut zéro. Le
résultat est publié quel qu'il soit.

*Les sections suivantes ont été écrites après le test. Le protocole ci-dessus, les choix et le code
ont été commités avant (`d0e2bc3`).*

## Réponses

1. **Oui.** Le modèle corrigé fait mieux que la référence : 3,24 contre 3,48, et ce gain est démontré.
2. **Non démontré.** La correction n'apporte que 0,01 : le modèle initial obtenait déjà 3,25.
3. **Oui.** La borne haute couvre 88,9 % des ventes, pour un objectif de 90 %.

## Résultats sur `d_1914` à `d_1941`

| Mesure | Objectif | Référence | LightGBM initial | LightGBM corrigé |
|---|---:|---:|---:|---:|
| MAE | la plus basse | 3,48 | 3,25 | **3,24** |
| WMAPE | la plus basse | 35,2 % | 32,9 % | **32,7 %** |
| Biais | 0 % | **−5,5 %** | −11,7 % | −11,8 % |

| Comparaison | Gain de MAE | IC à 95 % | Produits améliorés |
|---|---:|---:|---:|
| Corrigé contre référence | 0,247 (−7 %) | 0,118 à 0,386 | 35 sur 50 |
| Initial contre référence | 0,236 (−7 %) | 0,108 à 0,375 | 36 sur 50 |
| Corrigé contre initial | 0,011 | −0,000 à 0,027 | 9 sur 50 |

| Bornes, inchangées | Objectif | Référence | LightGBM |
|---|---:|---:|---:|
| Pinball loss | la plus basse | 1,249 | **1,145** |
| Ventes sous ou à la borne haute | 90 % | 83,1 % | **88,9 %** |
| Ventes dans l'intervalle | 80 % | 74,6 % | **80,8 %** |

Le gain de pinball loss est démontré : 0,104 (−8 %), intervalle de 0,036 à 0,180.

## Lecture

- Onze produits étaient en pause. Le modèle initial prévoyait déjà presque zéro pour tous : la
  correction n'avait presque rien à corriger. Elle évite un accident rare, comme `FOODS_3_644` au
  premier test, sans améliorer le cas courant.
- Cinq de ces produits se sont revendus, dont `FOODS_3_444` à 15 ventes par jour. Ni le modèle ni la
  référence ne prévoient ces reprises.
- Le premier test ne démontrait pas de gain sur l'erreur centrale, le second si. Sur les 56 jours
  réunis, le modèle initial a une MAE de 3,37 contre 3,48 pour la référence, soit 3 % de moins. Les
  deux résultats comptent : le second n'efface pas le premier.
- Le modèle sous-estime les ventes de 12 %.

## Contrôles

- avant le test, le même code a retrouvé exactement les scores du premier test ;
- les ventes, les pauses et les MAE ont été recalculées depuis le CSV Raw avec un autre code ;
- la commande refuse de remplacer un résultat déjà écrit.

## Limites

- M5 ne contient plus de jours inconnus : une nouvelle amélioration ne pourrait plus être jugée sur
  un test neuf ;
- les simulations de stock n'ont pas été relancées avec cette correction ;
- l'historique Git montre l'ordre des commits. Il ne prouve pas à lui seul que les données n'ont pas
  été regardées avant.

## Commande

```powershell
python -m supplymind run-second-test
```

Elle lit `data/raw/sales_train_evaluation.csv`, un fichier de la compétition M5 que `download-m5` ne
télécharge pas. Le résultat est écrit dans `reports/second_test/metrics.json`, non versionné.
