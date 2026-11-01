# SupplyMind

SupplyMind est un prototype Data & IA de prévision probabiliste de la demande et
d'optimisation des stocks. Il doit transformer des prévisions à 28 jours en
recommandations de réapprovisionnement sous contraintes de budget et de capacité.

> Important : le jeu de données M5 ne contient pas d'historique complet de stocks.
> Les stocks, coûts, délais, budgets et capacités utilisés par SupplyMind seront donc
> simulés et toujours présentés comme tels.

## État du projet

La phase 1, consacrée à l'initialisation, fournit uniquement :

- un package Python installable ;
- un point d'entrée permettant de vérifier l'installation ;
- une configuration minimale de tests et de lint ;
- la documentation du cadrage et des données attendues.

Aucun pipeline de données, modèle de prévision ou moteur de stock n'est encore
implémenté.

## Périmètre du MVP

- données M5 Forecasting ;
- magasin `CA_1`, catégorie `FOODS` ;
- 100 produits ;
- prévisions quotidiennes à 28 jours ;
- baseline saisonnière, LightGBM central et LightGBM par quantiles ;
- stocks et contraintes logistiques simulés ;
- comparaison avec une politique de réapprovisionnement naïve.

Le cadrage détaillé est disponible dans
[`docs/phase-0-cadrage.md`](docs/phase-0-cadrage.md).

## Prérequis

- Git ;
- Python 3.11, 3.12, 3.13 ou 3.14.

## Installation locale

Sous PowerShell :

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -e ".[dev]"
```

Si `python` ouvre le Microsoft Store au lieu de lancer Python, utiliser le chemin
de l'interpréteur retourné par `where.exe python`, puis activer l'environnement.
Une fois `.venv` activé, la commande `python` désigne l'interpréteur du projet.

## Vérifications

```powershell
python -m supplymind
pytest
ruff check .
```

Le premier appel doit afficher le nom du projet, son horizon de prévision et le
fait que les stocks sont simulés.

### Inspection des données Raw

Après avoir placé les fichiers M5 dans `data/raw/` :

```powershell
python -m supplymind inspect-raw
```

Cette commande vérifie les trois fichiers requis, leur schéma, leurs dimensions
et leur empreinte SHA-256, puis écrit un reçu technique local dans
`data/bronze/ingestion_manifest.json`. Elle ne modifie jamais les CSV Raw.

## Structure actuelle

```text
supplymind/
├── data/                    # Documentation et, plus tard, couches de données locales
├── docs/                    # Cadrage et documentation du projet
├── src/supplymind/          # Code Python installable
├── tests/                   # Tests automatisés
├── .gitattributes
├── .gitignore
├── pyproject.toml
└── README.md
```

Les dossiers `api`, `dashboard`, `airflow`, `models` ou `docker` ne seront créés
que lorsqu'ils contiendront une fonctionnalité réelle.

## Prochaine phase

La phase 2 portera sur la compréhension et l'ingestion des données M5 :
récupération des fichiers, dictionnaire de données, sélection du portefeuille et
construction d'une couche Bronze reproductible.

