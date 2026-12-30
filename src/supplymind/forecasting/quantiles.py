"""Prévisions par quantiles à 28 jours : borne basse, centre et borne haute.

LightGBM est comparé à deux références empiriques. La meilleure référence est choisie sur les
fenêtres d'entraînement ; la fiabilité est mesurée sur la validation.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from supplymind.forecasting.baseline import (
    HORIZON,
    evaluation_origins,
    load_development_sales,
    prepare_history,
)
from supplymind.forecasting.lightgbm_model import (
    HISTORY_DAYS,
    bootstrap_gain,
    fit_predict,
    split_at_origin,
)
from supplymind.ingestion.m5 import load_toml

BOUNDS = ["low", "central", "high"]
MODEL = "lightgbm"
REFERENCES = ("last_56_days", "same_weekday_8_weeks")


def load_levels(project_config_path: Path) -> dict[str, float]:
    """Lit les niveaux des quantiles dans la configuration du projet."""
    forecast = load_toml(project_config_path)["forecast"]
    levels = {
        "low": float(forecast["lower_quantile"]),
        "central": float(forecast["central_quantile"]),
        "high": float(forecast["upper_quantile"]),
    }
    if not 0 < levels["low"] < levels["central"] < levels["high"] < 1:
        raise ValueError(f"Quantiles incohérents : {levels}")
    return levels


def forecast_quantiles(
    daily: pd.DataFrame, origin: int, levels: dict[str, float]
) -> dict[str, pd.DataFrame]:
    """Prévoit les 28 jours suivant ``origin`` avec LightGBM et les deux références."""
    training, window = split_at_origin(daily, origin)
    kept = ["day_index", "item_id", "date", "demand_segment", "units", "store_closed"]
    base = window[kept].assign(origin=origin)

    values = {}
    for bound, level in levels.items():
        # Le quantile 0,5 est la médiane : c'est le modèle central déjà évalué en phase 4.
        median = {"objective": "regression_l1"}
        objective = median if level == 0.5 else {"objective": "quantile", "alpha": level}
        values[bound] = fit_predict(training, window, objective)
    # Les modèles sont indépendants : trier évite une borne basse au-dessus de la haute.
    ordered = np.sort(np.column_stack([values[bound] for bound in BOUNDS]), axis=1)
    forecasts = {MODEL: base.assign(**dict(zip(BOUNDS, ordered.T, strict=True)))}

    history = prepare_history(daily.loc[daily["day_index"] <= origin]).iloc[-HISTORY_DAYS:]
    past = history[history.columns[history.notna().all()]]
    weeks = past.to_numpy().reshape(HISTORY_DAYS // 7, 7, -1)
    for name in REFERENCES:
        columns = {}
        for bound, level in levels.items():
            if name == "last_56_days":
                table = np.tile(np.quantile(past.to_numpy(), level, axis=0), (HORIZON, 1))
            else:
                table = np.tile(np.quantile(weeks, level, axis=0), (HORIZON // 7, 1))
            days = pd.RangeIndex(origin + 1, origin + HORIZON + 1, name="day_index")
            wide = pd.DataFrame(table, index=days, columns=past.columns)
            columns[bound] = wide.stack().rename(bound)
        keys = ["day_index", "item_id"]
        forecasts[name] = base.merge(
            pd.concat(columns.values(), axis=1).reset_index(), on=keys, validate="one_to_one"
        )
    return forecasts


def pinball_loss(forecasts: pd.DataFrame, levels: dict[str, float]) -> pd.Series:
    """Pinball loss de chaque ligne, moyennée sur les trois quantiles."""
    losses = []
    for bound, level in levels.items():
        error = forecasts["units"] - forecasts[bound]
        losses.append(np.maximum(level * error, (level - 1) * error))
    return sum(losses) / len(losses)


def score_quantiles(forecasts: pd.DataFrame, levels: dict[str, float]) -> dict[str, float]:
    """Couverture, largeur et pinball loss, hors jours de fermeture."""
    opened = forecasts.loc[~forecasts["store_closed"]]
    below_low = opened["units"] < opened["low"]
    at_or_below_high = opened["units"] <= opened["high"]
    return {
        "pinball": float(pinball_loss(opened, levels).mean()),
        "coverage": float((~below_low & at_or_below_high).mean()),
        "below_low": float(below_low.mean()),
        "at_or_below_high": float(at_or_below_high.mean()),
        "width": float((opened["high"] - opened["low"]).mean()),
    }


def evaluate_quantiles(
    daily: pd.DataFrame, levels: dict[str, float]
) -> tuple[pd.DataFrame, dict[str, Any]]:
    """Choisit la référence sur l'entraînement, puis mesure la fiabilité en validation."""
    selection_origins, validation_origins = evaluation_origins(daily)
    windows = {
        origin: forecast_quantiles(daily, origin, levels)
        for origin in selection_origins + validation_origins
    }

    def gather(name: str, chosen: list[int]) -> pd.DataFrame:
        return pd.concat([windows[origin][name] for origin in chosen], ignore_index=True)

    names = (MODEL, *REFERENCES)
    selection = {n: score_quantiles(gather(n, selection_origins), levels) for n in names}
    validation = {n: score_quantiles(gather(n, validation_origins), levels) for n in names}
    reference_name = min(REFERENCES, key=lambda name: selection[name]["pinball"])

    model = gather(MODEL, validation_origins)
    reference = gather(reference_name, validation_origins)
    aligned = model[["day_index", "item_id"]].merge(
        reference, on=["day_index", "item_id"], validate="one_to_one"
    )
    opened = ~model["store_closed"]
    gain = (pinball_loss(aligned, levels) - pinball_loss(model, levels)).loc[opened]
    report = {
        "levels": levels,
        "selected_reference": reference_name,
        "selection": selection,
        "validation": validation,
        "validation_by_window": {
            str(o): score_quantiles(g, levels) for o, g in model.groupby("origin")
        },
        "validation_by_segment": {
            s: score_quantiles(g, levels) for s, g in model.groupby("demand_segment")
        },
        "pinball_gain": bootstrap_gain(gain, model.loc[opened, "item_id"]),
    }
    forecasts = pd.concat(
        [gather(name, validation_origins).assign(method=name) for name in names],
        ignore_index=True,
    )
    return forecasts, report


def run_quantiles(project_config: Path, silver_path: Path, output_dir: Path) -> dict[str, Any]:
    """Évalue les quantiles puis écrit les prévisions de validation et les mesures."""
    levels = load_levels(project_config)
    forecasts, report = evaluate_quantiles(load_development_sales(silver_path), levels)
    output_dir.mkdir(parents=True, exist_ok=True)
    forecasts.to_parquet(output_dir / "validation_forecasts.parquet", index=False)
    (output_dir / "metrics.json").write_text(
        json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    return report
