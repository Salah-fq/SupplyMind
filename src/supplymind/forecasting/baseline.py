"""Prévisions de référence à 28 jours et leur évaluation chronologique.

La méthode est choisie sur des fenêtres d'entraînement, puis mesurée sur les fenêtres de
validation. Les 28 derniers jours forment le test final : ils sont retirés dès la lecture.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from supplymind.ingestion.m5 import RESERVED_DAYS

HORIZON = 28
TEST_DAYS = 28
VALIDATION_WINDOWS = (RESERVED_DAYS - TEST_DAYS) // HORIZON
SELECTION_WINDOWS = 6


def _repeat_last_week(history: pd.DataFrame) -> np.ndarray:
    return np.tile(history.to_numpy()[-7:], (HORIZON // 7, 1))


def _recent_mean(history: pd.DataFrame) -> np.ndarray:
    return np.tile(history.iloc[-28:].mean().to_numpy(), (HORIZON, 1))


def _weekday_mean(weeks: int) -> Callable[[pd.DataFrame], np.ndarray]:
    def forecast(history: pd.DataFrame) -> np.ndarray:
        values = history.to_numpy()[-7 * weeks :].reshape(weeks, 7, -1)
        return np.tile(np.nanmean(values, axis=0), (HORIZON // 7, 1))

    return forecast


METHODS: dict[str, Callable[[pd.DataFrame], np.ndarray]] = {
    "last_week": _repeat_last_week,
    "mean_28_days": _recent_mean,
    "weekday_mean_4_weeks": _weekday_mean(4),
    "weekday_mean_8_weeks": _weekday_mean(8),
}


def load_development_sales(silver_path: Path) -> pd.DataFrame:
    """Lit la couche Silver sans les jours du test final."""
    daily = pd.read_parquet(silver_path)
    return daily.loc[daily["day_index"] <= daily["day_index"].max() - TEST_DAYS]


def prepare_history(daily: pd.DataFrame) -> pd.DataFrame:
    """Une colonne par produit ; un jour de fermeture reprend la valeur de J-7.

    Un magasin fermé ne renseigne pas sur la demande. La valeur de remplacement vient du
    passé, donc aucune information future n'entre dans la prévision.
    """
    units = daily.pivot(index="day_index", columns="item_id", values="units").astype(float)
    closed = daily.groupby("day_index")["store_closed"].first()
    for day in closed.index[closed]:
        units.loc[day] = units.loc[day - 7] if day - 7 in units.index else np.nan
    return units


def forecast_window(daily: pd.DataFrame, origin: int, method: str) -> pd.DataFrame:
    """Prévoit les 28 jours suivant ``origin`` avec les seules ventes antérieures."""
    history = prepare_history(daily.loc[daily["day_index"] <= origin])
    # Un produit doit avoir au moins huit semaines de ventes pour être prévu.
    history = history.loc[:, history.iloc[-56:].notna().all()]
    days = pd.RangeIndex(origin + 1, origin + HORIZON + 1, name="day_index")
    forecast = pd.DataFrame(METHODS[method](history), index=days, columns=history.columns)
    long = forecast.reset_index().melt("day_index", value_name="forecast", var_name="item_id")
    actual = daily[["day_index", "item_id", "date", "demand_segment", "units", "store_closed"]]
    result = long.merge(actual, on=["day_index", "item_id"], validate="one_to_one")
    return result.assign(method=method, origin=origin)


def score(forecasts: pd.DataFrame) -> dict[str, float]:
    """MAE, RMSE, WMAPE et biais relatif, hors jours de fermeture."""
    opened = forecasts.loc[~forecasts["store_closed"]]
    error = opened["forecast"] - opened["units"]
    total = opened["units"].sum()
    return {
        "mae": float(error.abs().mean()),
        "rmse": float(np.sqrt(error.pow(2).mean())),
        "wmape": float(error.abs().sum() / total),
        "bias": float(error.sum() / total),
    }


def evaluation_origins(daily: pd.DataFrame) -> tuple[list[int], list[int]]:
    """Derniers jours connus des fenêtres de sélection, puis de validation."""
    last_day = int(daily["day_index"].max())
    count = SELECTION_WINDOWS + VALIDATION_WINDOWS
    origins = [last_day - HORIZON * step for step in range(count, 0, -1)]
    return origins[:SELECTION_WINDOWS], origins[SELECTION_WINDOWS:]


def evaluate_baselines(daily: pd.DataFrame) -> tuple[pd.DataFrame, dict[str, Any]]:
    """Choisit la référence sur l'entraînement et la mesure sur la validation."""
    selection_origins, validation_origins = evaluation_origins(daily)
    forecasts = pd.concat(
        [
            forecast_window(daily, origin, method)
            for origin in selection_origins + validation_origins
            for method in METHODS
        ],
        ignore_index=True,
    )
    is_validation = forecasts["origin"].isin(validation_origins)

    selection = {m: score(g) for m, g in forecasts.loc[~is_validation].groupby("method")}
    validation = {m: score(g) for m, g in forecasts.loc[is_validation].groupby("method")}
    selected = min(selection, key=lambda method: selection[method]["wmape"])
    chosen = forecasts.loc[is_validation & forecasts["method"].eq(selected)]
    report = {
        "horizon_days": HORIZON,
        "selected_method": selected,
        "selection_origins": selection_origins,
        "validation_origins": validation_origins,
        "test_days_not_read": TEST_DAYS,
        "selection": selection,
        "validation": validation,
        "validation_by_window": {str(o): score(g) for o, g in chosen.groupby("origin")},
        "validation_by_segment": {s: score(g) for s, g in chosen.groupby("demand_segment")},
    }
    return forecasts.loc[is_validation].reset_index(drop=True), report


def run_baseline(silver_path: Path, output_dir: Path) -> dict[str, Any]:
    """Évalue les références puis écrit les prévisions de validation et les mesures."""
    forecasts, report = evaluate_baselines(load_development_sales(silver_path))
    output_dir.mkdir(parents=True, exist_ok=True)
    forecasts.to_parquet(output_dir / "validation_forecasts.parquet", index=False)
    (output_dir / "metrics.json").write_text(
        json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    return report
