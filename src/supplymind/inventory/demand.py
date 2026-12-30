"""Niveaux de stock visés, calculés sur la demande cumulée à couvrir.

Une commande passée le matin du jour ``d`` arrive le matin de ``d + délai``. Comme on commande
chaque jour, le stock visé doit couvrir ``délai + 1`` jours, de ``d`` à ``d + délai``. La demande
est prévue directement sur cette somme : additionner des bornes quotidiennes la surestime.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence

import numpy as np
import pandas as pd

from supplymind.forecasting.baseline import prepare_history
from supplymind.forecasting.lightgbm_model import (
    HISTORY_DAYS,
    TRAINING_ORIGINS,
    build_examples,
    fit_predict,
)

NAIVE = "fixed_cover"
HISTORICAL = "historical_quantile"
MODEL = "lightgbm_quantile"

# Un pas de 3 jours parcourt tous les jours de semaine, sur deux ans comme en phase 4.
TRAINING_STEP = 3
TRAINING_SPAN = 7 * TRAINING_ORIGINS
KNOWN_AT_ORIGIN = [
    "mean_7",
    "mean_28",
    "mean_56",
    "std_28",
    "sold_share_28",
    "days_since_last_sale",
]
TOTAL_FEATURES = [
    *KNOWN_AT_ORIGIN,
    "weekday",
    "month",
    "snap_days",
    "event_days",
    "closed_days",
    "weekday_total_4",
    "weekday_total_8",
    "price",
    "price_ratio",
]


def build_total_examples(daily: pd.DataFrame, origins: Iterable[int], days: int) -> pd.DataFrame:
    """Une ligne par origine et produit ; ``units`` est la demande des ``days`` jours suivants."""
    origins = list(origins)
    parts = []
    for start in range(0, len(origins), 100):
        rows = build_examples(daily, origins[start : start + 100])
        rows = rows.loc[rows["horizon"] <= days].sort_values(["origin", "item_id", "horizon"])
        rows["has_event"] = rows["event"] > 0
        totals = rows.groupby(["origin", "item_id"], as_index=False).agg(
            **{name: (name, "first") for name in [*KNOWN_AT_ORIGIN, "weekday", "month"]},
            snap_days=("snap", "sum"),
            event_days=("has_event", "sum"),
            closed_days=("store_closed", "sum"),
            weekday_total_4=("weekday_mean_4", "sum"),
            weekday_total_8=("weekday_mean_8", "sum"),
            price=("price", "mean"),
            price_ratio=("price_ratio", "mean"),
            units=("units", "sum"),
            covered_days=("horizon", "size"),
        )
        parts.append(totals.loc[totals["covered_days"] == days])
    return pd.concat(parts, ignore_index=True)


def model_targets(
    examples: pd.DataFrame,
    training_origin: int,
    origins: Sequence[int],
    levels: Sequence[float],
    days: int,
) -> dict[float, pd.DataFrame]:
    """Quantiles LightGBM de la demande cumulée, entraînés avec les ventes de ``training_origin``.

    Le modèle n'est pas réentraîné chaque jour, mais ses variables sont recalculées à chaque
    origine avec les dernières ventes connues.
    """
    latest = training_origin - days
    age = latest - examples["origin"]
    training = examples.loc[age.between(0, TRAINING_SPAN) & (age % TRAINING_STEP == 0)]
    window = examples.loc[examples["origin"].isin(origins)]
    ordered = sorted(levels)
    predictions = [
        fit_predict(training, window, {"objective": "quantile", "alpha": level}, TOTAL_FEATURES)
        for level in ordered
    ]
    predictions = np.sort(np.column_stack(predictions), axis=1)
    return {
        level: window.assign(target=predictions[:, position]).pivot(
            index="origin", columns="item_id", values="target"
        )
        for position, level in enumerate(ordered)
    }


def simple_targets(
    daily: pd.DataFrame, origins: Sequence[int], days: int
) -> tuple[pd.DataFrame, dict[int, pd.DataFrame]]:
    """Ventes moyennes des 28 derniers jours et sommes glissantes des 56 derniers jours."""
    history = prepare_history(daily)
    means = history.rolling(28).mean().loc[list(origins)]
    sums = history.rolling(days).sum()
    past = {origin: sums.loc[origin - HISTORY_DAYS + days : origin] for origin in origins}
    return means, past


def policy_targets(
    daily: pd.DataFrame,
    training_origins: Sequence[int],
    origins: Sequence[int],
    settings: dict[str, Sequence[float]],
    days: int,
    examples: pd.DataFrame,
) -> dict[tuple[str, float], pd.DataFrame]:
    """Stock visé par politique et réglage : une ligne par origine, une colonne par produit."""
    means, past = simple_targets(daily, origins, days)
    # Le réglage naïf compte les jours de sécurité ajoutés aux jours à couvrir.
    targets = {(NAIVE, safety): means * (days + safety) for safety in settings[NAIVE]}
    for level in settings[HISTORICAL]:
        rows = {origin: table.quantile(level) for origin, table in past.items()}
        targets[HISTORICAL, level] = pd.DataFrame(rows).T.rename_axis("origin")

    blocks: dict[float, list[pd.DataFrame]] = {level: [] for level in settings[MODEL]}
    limits = [*training_origins[1:], np.inf]
    for start, stop in zip(training_origins, limits, strict=True):
        block = [origin for origin in origins if start <= origin < stop]
        for level, table in model_targets(examples, start, block, settings[MODEL], days).items():
            blocks[level].append(table)
    targets |= {(MODEL, level): pd.concat(tables) for level, tables in blocks.items()}
    return targets
