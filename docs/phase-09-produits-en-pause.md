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
