"""Prévision LightGBM à 28 jours, comparée à la référence avec le même protocole.

Un seul modèle apprend sur tous les produits. Chaque exemple associe ce qui était connu à une
date d'origine à la vente d'un des 28 jours suivants. Le calendrier et le prix du jour prévu
sont supposés connus à l'avance : l'enseigne planifie ses prix, mais c'est une hypothèse.
"""

from __future__ import annotations

import json
from collections.abc import Iterable, Sequence
from pathlib import Path
from typing import Any

import lightgbm as lgb
import numpy as np
import pandas as pd

from supplymind.forecasting.baseline import (
    HORIZON,
    evaluate_baselines,
    evaluation_origins,
    forecast_window,
    load_development_sales,
    prepare_history,
    score,
)

HISTORY_DAYS = 56
TRAINING_ORIGINS = 104
OBJECTIVES = ("regression_l1", "poisson", "tweedie")
EVENT_TYPES = ("National", "Religious", "Cultural", "Sporting")

FEATURES = [
    "horizon",
    "weekday",
    "month",
    "snap",
    "event",
    "mean_7",
    "mean_28",
    "mean_56",
    "std_28",
    "sold_share_28",
    "days_since_last_sale",
    "weekday_last",
    "weekday_mean_4",
    "weekday_mean_8",
    "price",
    "price_ratio",
]
# Réglages fixés avant le premier entraînement ; seul l'objectif est comparé.
PARAMETERS = {
    "learning_rate": 0.05,
    "num_leaves": 31,
    "min_data_in_leaf": 50,
    "feature_fraction": 0.8,
    "bagging_fraction": 0.8,
    "bagging_freq": 1,
    "seed": 42,
    "deterministic": True,
    "force_row_wise": True,
    "num_threads": 4,
    "verbosity": -1,
}
BOOSTING_ROUNDS = 300


def _origin_features(units: pd.DataFrame, prices: pd.DataFrame, origin: int) -> pd.DataFrame:
    """Résume les 56 jours finissant à ``origin`` pour chaque produit et horizon."""
    window = units.loc[origin - HISTORY_DAYS + 1 : origin]
    window = window.loc[:, window.notna().all()]
    values = window.to_numpy()
    weeks = values.reshape(HISTORY_DAYS // 7, 7, -1)
    sold = values > 0
    since_sale = np.where(sold.any(axis=0), sold[::-1].argmax(axis=0), HISTORY_DAYS)
    by_product = {
        "mean_7": values[-7:].mean(axis=0),
        "mean_28": values[-28:].mean(axis=0),
        "mean_56": values.mean(axis=0),
        "std_28": values[-28:].std(axis=0),
        "sold_share_28": sold[-28:].mean(axis=0),
        "days_since_last_sale": since_sale,
        "past_price": prices.loc[window.index, window.columns].mean().to_numpy(),
    }
    by_weekday = {
        "weekday_last": weeks[-1],
        "weekday_mean_4": weeks[-4:].mean(axis=0),
        "weekday_mean_8": weeks.mean(axis=0),
    }
    count = window.shape[1]
    horizon = np.repeat(np.arange(1, HORIZON + 1), count)
    columns: dict[str, Any] = {
        "origin": origin,
        "horizon": horizon,
        "day_index": origin + horizon,
        "item_id": np.tile(window.columns.to_numpy(), HORIZON),
    }
    columns |= {name: np.tile(value, HORIZON) for name, value in by_product.items()}
    columns |= {
        name: np.tile(value, (HORIZON // 7, 1)).ravel() for name, value in by_weekday.items()
    }
    return pd.DataFrame(columns)


def build_examples(daily: pd.DataFrame, origins: Iterable[int]) -> pd.DataFrame:
    """Joint les variables connues à l'origine au jour prévu et à sa vente."""
    units = prepare_history(daily)
    prices = daily.pivot(index="day_index", columns="item_id", values="sell_price")
    examples = pd.concat([_origin_features(units, prices, o) for o in origins], ignore_index=True)
    target_columns = [
        "day_index",
        "item_id",
        "date",
        "demand_segment",
        "units",
        "store_closed",
        "snap",
        "event_type_1",
        "sell_price",
    ]
    examples = examples.merge(
        daily[target_columns], on=["day_index", "item_id"], validate="many_to_one"
    )
    examples["weekday"] = examples["date"].dt.day_of_week
    examples["month"] = examples["date"].dt.month
    event_codes = {name: code for code, name in enumerate(EVENT_TYPES, start=1)}
    examples["event"] = examples["event_type_1"].map(event_codes).fillna(0).astype(int)
    examples["price"] = examples["sell_price"]
    examples["price_ratio"] = examples["sell_price"] / examples["past_price"]
    return examples


def training_origins(origin: int, first_day: int) -> list[int]:
    """Origines hebdomadaires dont les 28 jours cibles finissent au plus tard à ``origin``."""
    latest = origin - HORIZON
    candidates = [latest - 7 * step for step in range(TRAINING_ORIGINS)]
    return [day for day in candidates if day - HISTORY_DAYS + 1 >= first_day]


def split_at_origin(daily: pd.DataFrame, origin: int) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Exemples d'entraînement connus à ``origin``, et les 28 jours à prévoir."""
    known = daily.loc[daily["day_index"] <= origin]
    training = build_examples(known, training_origins(origin, int(known["day_index"].min())))
    return training.loc[~training["store_closed"]], build_examples(daily, [origin])


def fit_predict(
    training: pd.DataFrame,
    window: pd.DataFrame,
    objective: dict[str, Any],
    features: Sequence[str] = tuple(FEATURES),
) -> np.ndarray:
    """Entraîne un modèle pour l'objectif donné et prévoit des ventes positives."""
    columns = list(features)
    model = lgb.train(
        PARAMETERS | objective,
        lgb.Dataset(training[columns], training["units"]),
        num_boost_round=BOOSTING_ROUNDS,
    )
    return np.clip(model.predict(window[columns]), 0, None)


def forecast_lightgbm(
    daily: pd.DataFrame,
    origin: int,
    objective: str,
    features: Sequence[str] = tuple(FEATURES),
) -> pd.DataFrame:
    """Entraîne sur les ventes connues à ``origin`` puis prévoit les 28 jours suivants."""
    training, window = split_at_origin(daily, origin)
    window["forecast"] = fit_predict(training, window, {"objective": objective}, features)
    kept = ["day_index", "item_id", "forecast", "date", "demand_segment", "units", "store_closed"]
    return window[kept].assign(method="lightgbm", origin=origin)


def bootstrap_gain(
    gain: pd.Series, products: pd.Series, draws: int = 5000, seed: int = 42
) -> dict[str, Any]:
    """Gain moyen, avec un intervalle obtenu en rééchantillonnant les produits."""
    totals = gain.groupby(products).agg(["sum", "size"]).to_numpy()
    picks = np.random.default_rng(seed).integers(0, len(totals), (draws, len(totals)))
    sampled = totals[picks].sum(axis=1)
    low, high = np.quantile(sampled[:, 0] / sampled[:, 1], [0.025, 0.975])
    return {
        "mean": float(gain.mean()),
        "ci95": [float(low), float(high)],
        "products_improved": int((totals[:, 0] > 0).sum()),
        "products": len(totals),
    }


def compare_mae(model: pd.DataFrame, reference: pd.DataFrame) -> dict[str, Any]:
    """Gain de MAE du modèle sur la référence, hors jours de fermeture."""
    pairs = model.merge(
        reference[["day_index", "item_id", "forecast"]],
        on=["day_index", "item_id"],
        suffixes=("", "_reference"),
        validate="one_to_one",
    )
    pairs = pairs.loc[~pairs["store_closed"]]
    gain = (pairs["forecast_reference"] - pairs["units"]).abs()
    gain -= (pairs["forecast"] - pairs["units"]).abs()
    return bootstrap_gain(gain, pairs["item_id"])


def evaluate_lightgbm(daily: pd.DataFrame) -> tuple[pd.DataFrame, dict[str, Any]]:
    """Choisit l'objectif sur l'entraînement et compare le modèle en validation."""
    selection_origins, validation_origins = evaluation_origins(daily)
    selection = {}
    for objective in OBJECTIVES:
        windows = [forecast_lightgbm(daily, o, objective) for o in selection_origins]
        selection[objective] = score(pd.concat(windows))
    selected = min(selection, key=lambda name: selection[name]["wmape"])

    model = pd.concat(
        [forecast_lightgbm(daily, origin, selected) for origin in validation_origins],
        ignore_index=True,
    )
    reference_method = evaluate_baselines(daily)[1]["selected_method"]
    reference = pd.concat(
        [forecast_window(daily, origin, reference_method) for origin in validation_origins],
        ignore_index=True,
    )
    both = {"lightgbm": model, "reference": reference}
    report = {
        "selected_objective": selected,
        "reference_method": reference_method,
        "selection": selection,
        "validation": {name: score(frame) for name, frame in both.items()},
        "validation_by_window": {
            name: {str(o): score(g) for o, g in frame.groupby("origin")}
            for name, frame in both.items()
        },
        "validation_by_segment": {
            name: {s: score(g) for s, g in frame.groupby("demand_segment")}
            for name, frame in both.items()
        },
        "mae_gain": compare_mae(model, reference),
    }
    return pd.concat([model, reference], ignore_index=True), report


def run_lightgbm(silver_path: Path, output_dir: Path) -> dict[str, Any]:
    """Compare LightGBM à la référence puis écrit les prévisions et les mesures."""
    forecasts, report = evaluate_lightgbm(load_development_sales(silver_path))
    output_dir.mkdir(parents=True, exist_ok=True)
    forecasts.to_parquet(output_dir / "validation_forecasts.parquet", index=False)
    (output_dir / "metrics.json").write_text(
        json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    return report
