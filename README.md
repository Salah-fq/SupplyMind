# SupplyMind

SupplyMind est un prototype Data & IA de prévision probabiliste de la demande et
d'optimisation des stocks. Il doit transformer des prévisions à 28 jours en
recommandations de réapprovisionnement sous contraintes de budget et de capacité.

> Important : le jeu de données M5 ne contient pas d'historique complet de stocks.
> Les stocks, coûts, délais, budgets et capacités utilisés par SupplyMind seront donc
> simulés et toujours présentés comme tels.

## État du projet

Les phases 1 (initialisation), 2 (ingestion) et 3 (Silver et prévision de référence) sont
terminées. Le projet fournit :

- le téléchargement des fichiers M5, vérifié par empreinte MD5 ;
- un contrôle du schéma et des dimensions des fichiers Raw ;
- une couche Bronze en Parquet, limitée au périmètre du MVP ;
- une sélection de 50 produits calculée sans les 84 derniers jours, réservés à la
  validation et au test ;
- une couche Silver quotidienne, écrite seulement si ses contrôles de qualité passent ;
- une prévision de référence à 28 jours, évaluée sur deux fenêtres chronologiques ;
- des tests automatisés, dont la construction complète sur un petit jeu simulé.

Aucun modèle d'apprentissage ni moteur de stock n'est encore implémenté.

### Premier résultat

| Prévision en validation | MAE | WMAPE |
|---|---:|---:|
| Répéter la dernière semaine | 4,40 | 49,6 % |
| **Référence : moyenne par jour de semaine, 4 semaines** | **3,90** | **44,0 %** |

C'est le niveau que LightGBM devra dépasser. Les 28 derniers jours restent réservés au test
final et n'ont pas été évalués. Le protocole, les résultats par segment et les limites sont dans
[`docs/phase-03-silver-baseline.md`](docs/phase-03-silver-baseline.md).

## Périmètre du MVP

- données M5 Forecasting ;
- magasin `CA_1`, catégorie `FOODS` ;
- 50 produits : 20 réguliers, 15 intermédiaires et 15 intermittents ;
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

### Construction de la couche Bronze

```powershell
python -m supplymind download-m5
python -m supplymind build-bronze
```

La première commande télécharge environ 320 Mo. La seconde écrit les tables Parquet et
`manifest.json` dans `data/bronze/`. Les règles et les résultats sont décrits dans
[`docs/phase-02-ingestion.md`](docs/phase-02-ingestion.md).

### Couche Silver et prévision de référence

```powershell
python -m supplymind build-silver
python -m supplymind evaluate-baseline
```

### Inspection des données Raw

Pour contrôler seulement les fichiers présents dans `data/raw/` :

```powershell
python -m supplymind inspect-raw
```

Cette commande vérifie les trois fichiers requis, leur schéma, leurs dimensions
et leur empreinte SHA-256, puis écrit un reçu technique local dans
`data/bronze/ingestion_manifest.json`. Elle ne modifie jamais les CSV Raw.

## Structure actuelle

```text
supplymind/
├── configs/                 # Périmètre, sources et hypothèses simulées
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

La phase 4 ajoutera les variables explicatives (prix, événements, SNAP) et LightGBM, puis les
quantiles, comparés à la référence avec le même protocole.
