"""Second test : prévoir zéro pour un produit en pause, sur 28 jours encore jamais lus.

Le premier test est connu et a inspiré cette correction : il ne peut plus la juger. Les jours
``d_1914`` à ``d_1941`` viennent du fichier Raw et n'entrent ni dans Bronze, ni dans Silver.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pandas as pd

from supplymind.final_test import FinalTestError
from supplymind.forecasting.baseline import HORIZON, forecast_window, score
from supplymind.forecasting.lightgbm_model import (
    bootstrap_gain,
    compare_mae,
    fit_predict,
    split_at_origin,
)
from supplymind.forecasting.quantiles import (
    MODEL,
    forecast_quantiles,
    load_levels,
    pinball_loss,
    score_quantiles,
)
from supplymind.ingestion.m5 import find_day_columns, load_toml
from supplymind.transformation.silver import build_daily_sales, check_daily_sales, load_bronze

SALES_FILE = "sales_train_evaluation.csv"


def load_extended_sales(bronze_dir: Path, raw_dir: Path) -> pd.DataFrame:
    """Prolonge les ventes Bronze avec les derniers jours du fichier Raw, sans rien écrire."""
    tables = load_bronze(bronze_dir)
    known = tables["sales"]
    raw = pd.read_csv(raw_dir / SALES_FILE)
    keys = ["store_id", "item_id"]
    raw = known[keys].merge(raw, on=keys, how="left", validate="one_to_one")
    shared = find_day_columns(known.columns)
    if not (raw[shared].to_numpy() == known[shared].to_numpy()).all():
        raise FinalTestError("Le fichier Raw ne correspond pas aux ventes Bronze")
    new_days = [day for day in find_day_columns(raw.columns) if day not in set(shared)]
    daily = build_daily_sales(**(tables | {"sales": known.join(raw[new_days])}))
    failures = {name: count for name, count in check_daily_sales(daily).items() if count}
    if failures:
        raise FinalTestError(f"Contrôles de qualité échoués : {failures}")
    return daily


def evaluate_pause_rule(
    daily: pd.DataFrame, origin: int, choices: dict[str, Any], levels: dict[str, float]
) -> tuple[pd.DataFrame, dict[str, Any]]:
    """Compare le modèle corrigé au modèle initial et à la référence."""
    daily = daily.loc[daily["day_index"] <= origin + HORIZON]
    if daily["day_index"].max() != origin + HORIZON:
        raise FinalTestError(f"Il manque des jours après {origin} pour évaluer le test")
    training, window = split_at_origin(daily, origin)
    window["initial"] = fit_predict(training, window, {"objective": choices["objective"]})
    window["paused"] = window["days_since_last_sale"] >= choices["pause_days"]
    window["corrected"] = window["initial"].mask(window["paused"], 0.0)

    kept = ["day_index", "item_id", "date", "demand_segment", "units", "store_closed", "paused"]
    models = {name: window[kept].assign(forecast=window[name]) for name in ("initial", "corrected")}
    reference = forecast_window(daily, origin, choices["reference"])
    quantiles = forecast_quantiles(daily, origin, levels)
    paused = models["corrected"].loc[window["paused"]]
    by_product = paused.groupby("item_id")["units"].sum()
    report = {
        "days": [origin + 1, origin + HORIZON],
        "choices": choices,
        "central": {name: score(frame) for name, frame in models.items()}
        | {"reference": score(reference)},
        "corrected_versus_reference": compare_mae(models["corrected"], reference),
        "initial_versus_reference": compare_mae(models["initial"], reference),
        "corrected_versus_initial": compare_mae(models["corrected"], models["initial"]),
        "paused_products": {
            "count": len(by_product),
            "sold_again": int((by_product > 0).sum()),
        },
        "quantiles": {
            "lightgbm": score_quantiles(quantiles[MODEL], levels),
            "reference": score_quantiles(quantiles[choices["quantile_reference"]], levels),
        },
        "pinball_gain": _pinball_gain(quantiles, choices["quantile_reference"], levels),
    }
    rows = window[[*kept, "initial", "corrected"]].merge(
        quantiles[MODEL][["day_index", "item_id", "low", "high"]],
        on=["day_index", "item_id"],
        validate="one_to_one",
    )
    rows = rows.merge(
        reference[["day_index", "item_id", "forecast"]].rename(columns={"forecast": "reference"}),
        on=["day_index", "item_id"],
        validate="one_to_one",
    )
    return rows, report


def _pinball_gain(
    quantiles: dict[str, pd.DataFrame], reference: str, levels: dict[str, float]
) -> dict[str, Any]:
    model = quantiles[MODEL]
    aligned = model[["day_index", "item_id"]].merge(
        quantiles[reference], on=["day_index", "item_id"], validate="one_to_one"
    )
    opened = ~model["store_closed"]
    gain = (pinball_loss(aligned, levels) - pinball_loss(model, levels)).loc[opened]
    return bootstrap_gain(gain, model.loc[opened, "item_id"])


def run_second_test(
    test_config: Path, project_config: Path, bronze_dir: Path, raw_dir: Path, output_dir: Path
) -> dict[str, Any]:
    """Lance le second test une seule fois et écrit son résultat."""
    metrics_path = output_dir / "metrics.json"
    if metrics_path.exists():
        raise FinalTestError(f"Le second test a déjà été évalué : {metrics_path}")
    choices = load_toml(test_config)
    rows, report = evaluate_pause_rule(
        load_extended_sales(bronze_dir, raw_dir),
        choices["last_known_day"],
        choices["forecast"],
        load_levels(project_config),
    )
    output_dir.mkdir(parents=True, exist_ok=True)
    rows.to_parquet(output_dir / "test_forecasts.parquet", index=False)
    metrics_path.write_text(
        json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    return report
