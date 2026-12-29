# Phase 0 — Cadrage validé

## Problème

SupplyMind cherche à transformer une prévision incertaine de la demande en une
politique de réapprovisionnement qui réduit les ruptures, le surstock et le coût
total, sous contraintes de budget et de capacité.

## MVP

- un magasin : `CA_1` ;
- une catégorie : `FOODS` ;
- 50 produits : 20 à demande régulière, 15 intermédiaire et 15 intermittente (100 prévus au
  départ, périmètre réduit en phase 2) ;
- fréquence quotidienne et horizon de 28 jours ;
- baseline saisonnière, LightGBM central, puis quantiles q10/q50/q90 ;
- validation chronologique et test final de 28 jours verrouillé ;
- simulation des stocks et optimisation au niveau du portefeuille.

La sélection des produits et tous les calculs de paramètres sont réalisés à
partir de la période d'entraînement uniquement.

## Hypothèses simulées initiales

- stock initial : 14 jours de demande moyenne ;
- aucune commande initialement en cours ;
- délai de livraison fixe : 7 jours ;
- demande non satisfaite considérée comme une vente perdue ;
- coût d'achat : 60 % du prix de vente médian historique ;
- coût de stockage quotidien : 0,1 % du coût d'achat ;
- pénalité de rupture : deux fois le prix de vente ;
- lot et quantité minimale : 6 unités ;
- budget et capacité calculés sur l'entraînement.

Ces hypothèses ne représentent pas une entreprise réelle. Elles devront être
configurables et soumises à une analyse de sensibilité.

## Mesures

Les prévisions ponctuelles seront évaluées avec MAE, RMSE, WMAPE et biais. Les
quantiles seront évalués avec couverture, largeur moyenne et pinball loss. Les
politiques de stock seront comparées avec le fill rate, les ruptures, le stock
moyen, le coût total simulé et l'utilisation des contraintes.

Un gain attendu ne sera jamais présenté comme acquis avant son exécution sur le
jeu de test.

