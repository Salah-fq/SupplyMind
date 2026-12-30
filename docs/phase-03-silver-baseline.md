# Phase 3 — Couche Silver et prévision de référence

## Couche Silver

`data/silver/daily_sales.parquet` contient une ligne par produit et par jour : 80 462 lignes
pour 50 produits, du 29 janvier 2011 au 24 avril 2016.

- les jours précédant la première vente d'un produit sont retirés ;
- le calendrier, le prix hebdomadaire et le segment de demande sont joints ;
- `store_closed` signale les jours où aucun produit du portefeuille n'est vendu : on y
  trouve uniquement les cinq 25 décembre.

Avant l'écriture, cinq contrôles doivent donner zéro anomalie : doublons, dates manquantes,
ventes manquantes ou négatives, prix manquants ou invalides, segments manquants. Les
fichiers Bronze sont aussi comparés à leur empreinte. Le résultat est écrit dans
`quality_report.json`.

## Protocole d'évaluation

| Période | Jours | Usage |
|---|---|---|
| 6 fenêtres de 28 jours | `d_1662` à `d_1829` | choisir la méthode |
| 2 fenêtres de 28 jours | `d_1830` à `d_1885` | mesurer l'erreur |
| 1 fenêtre de 28 jours | `d_1886` à `d_1913` | test final, **non évalué** |

Chaque prévision n'utilise que les ventes antérieures à sa fenêtre. Un jour de fermeture est
remplacé dans l'historique par la valeur de la semaine précédente, et n'est pas noté.

## Résultats en validation

2 800 prévisions quotidiennes (50 produits × 56 jours).

| Méthode | MAE | RMSE | WMAPE | Biais |
|---|---:|---:|---:|---:|
| Répéter la dernière semaine | 4,40 | 9,56 | 49,6 % | −7,9 % |
| Moyenne des 28 derniers jours | 4,13 | 8,36 | 46,5 % | −2,4 % |
| **Moyenne par jour de semaine, 4 semaines** | **3,90** | **8,04** | **44,0 %** | **−2,4 %** |
| Moyenne par jour de semaine, 8 semaines | 3,97 | 8,22 | 44,7 % | −6,3 % |

La méthode en gras a été choisie sur les six premières fenêtres, avant de regarder la
validation. Son erreur est 11 % plus faible que celle de la répétition de la dernière
semaine : gain de MAE de 0,50 unité, intervalle à 95 % de 0,22 à 0,82 (bootstrap par
produit). L'écart avec la moyenne des 28 jours n'est pas établi : de −0,02 à 0,52.

| Segment | MAE | WMAPE | Biais |
|---|---:|---:|---:|
| Régulier | 7,52 | 39,3 % | −3,5 % |
| Intermédiaire | 2,32 | 64,4 % | +5,9 % |
| Intermittent | 0,66 | 137,8 % | −4,7 % |

## Limites

- pour les produits intermittents, prévoir toujours zéro donnerait une erreur absolue plus
  faible (WMAPE de 100 %), mais ne permettrait pas de gérer un stock. Une prévision par
  quantiles est nécessaire ;
- les ventes ne sont pas la demande : certains produits restent plusieurs mois sans vente,
  sans que M5 indique s'il s'agit d'une rupture ou d'un retrait ;
- deux fenêtres de validation consécutives ne couvrent pas toutes les saisons ;
- prix, événements et indicateur SNAP sont disponibles mais pas encore utilisés.

## Commandes

```powershell
python -m supplymind build-silver
python -m supplymind evaluate-baseline
```

Les mesures sont écrites dans `reports/baseline/metrics.json`, non versionné. Le bootstrap a
été calculé séparément et ne fait pas partie du pipeline.
