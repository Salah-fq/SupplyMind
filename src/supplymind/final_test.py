"""Évaluation unique des choix figés sur les 28 jours du test final.

Aucun réglage n'est choisi ici : tout vient de ``configs/final_test.toml``. Un résultat déjà
écrit n'est jamais remplacé, pour éviter de relancer le test jusqu'à obtenir un bon score.
"""

from __future__ import annotations

import json
from dataclasses import replace
from pathlib import Path
from typing import Any

import pandas as pd

from supplymind.forecasting.baseline import HORIZON, forecast_window, score
from supplymind.forecasting.lightgbm_model import bootstrap_gain, compare_mae, forecast_lightgbm
from supplymind.forecasting.quantiles import (
    MODEL as QUANTILE_MODEL,
)
from supplymind.forecasting.quantiles import (
    forecast_quantiles,
    load_levels,
    pinball_loss,
    score_quantiles,
)
from supplymind.ingestion.m5 import load_toml
from supplymind.inventory.allocation import (
    DISTRIBUTION_LEVELS,
    OPTIMISED,
    PRIORITY,
    RULES,
    SOURCES,
    compare_costs,
    demand_samples,
)
from supplymind.inventory.demand import HISTORICAL, MODEL, NAIVE, policy_targets
from supplymind.inventory.simulation import (
    Assumptions,
    bootstrap_difference,
    build_scenario,
    decision_origins,
    load_assumptions,
    prepare_examples,
    simulate,
    summarize,
)


class FinalTestError(RuntimeError):
    """Le test final ne peut pas être lancé."""


def evaluate_forecasts(
    daily: pd.DataFrame, origin: int, choices: dict[str, Any], levels: dict[str, float]
) -> tuple[pd.DataFrame, dict[str, Any]]:
    """Mesure la prévision centrale et les bornes contre leurs références figées."""
    model = forecast_lightgbm(daily, origin, choices["objective"])
    reference = forecast_window(daily, origin, choices["reference"])

    quantiles = forecast_quantiles(daily, origin, levels)
    bounds = quantiles[QUANTILE_MODEL]
    aligned = bounds[["day_index", "item_id"]].merge(
        quantiles[choices["quantile_reference"]], on=["day_index", "item_id"], validate="1:1"
    )
    opened = ~bounds["store_closed"]
    gain = (pinball_loss(aligned, levels) - pinball_loss(bounds, levels)).loc[opened]
    report = {
        "central": {"lightgbm": score(model), "reference": score(reference)},
        "mae_gain": compare_mae(model, reference),
        "quantiles": {
            "lightgbm": score_quantiles(bounds, levels),
            "reference": score_quantiles(aligned, levels),
        },
        "pinball_gain": bootstrap_gain(gain, bounds.loc[opened, "item_id"]),
        "by_segment": {
            segment: {
                "central": score(model.loc[model["demand_segment"] == segment]),
                "quantiles": score_quantiles(group, levels),
            }
            for segment, group in bounds.groupby("demand_segment")
        },
    }
    central = model[["day_index", "item_id", "forecast"]]
    rows = bounds.merge(central, on=["day_index", "item_id"], validate="1:1")
    return rows, report


def evaluate_stock(
    daily: pd.DataFrame, origin: int, choices: dict[str, Any], assumptions: Assumptions
) -> dict[str, Any]:
    """Mesure les politiques de stock et les règles de budget avec leurs réglages figés."""
    days = assumptions.covered_days
    decisions = decision_origins([origin], assumptions.lead_time_days)
    periods = {"selection": [origin], "validation": [origin]}
    examples = prepare_examples(daily, periods, assumptions)
    stock, budget = choices["stock"], choices["budget"]

    # Mêmes jeux de quantiles qu'en phases 6 et 7 : le tri évite seulement les croisements.
    levels = sorted({*DISTRIBUTION_LEVELS, stock[HISTORICAL], stock[MODEL]})
    settings = {NAIVE: (stock[NAIVE],), HISTORICAL: levels, MODEL: levels}
    targets = policy_targets(daily, [origin], decisions, settings, days, examples)

    scenario = build_scenario(daily, [origin], assumptions)
    runs, policies = {}, {}
    for policy in (NAIVE, HISTORICAL, MODEL):
        rows, daily_rows = simulate(scenario, targets[policy, stock[policy]], assumptions)
        runs[policy], policies[policy] = rows, summarize(rows, daily_rows, scenario)

    tight = replace(assumptions, weekly_budget_factor=budget["weekly_budget_factor"])
    scenario = build_scenario(daily, [origin], tight)
    allocation: dict[str, Any] = {}
    for source in SOURCES:
        tables = {level: targets[source, level] for level in DISTRIBUTION_LEVELS}
        samples = demand_samples(tables, scenario.demand.columns)
        rule_rows = {}
        for rule in RULES:
            drawn = samples if rule == OPTIMISED else None
            rows, daily_rows = simulate(scenario, tables[budget[source][rule]], tight, drawn)
            rule_rows[rule] = rows
            allocation[f"{source}/{rule}"] = summarize(rows, daily_rows, scenario)
        allocation[f"{source}/gain"] = compare_costs(rule_rows[OPTIMISED], rule_rows[PRIORITY])
    return {
        "policies": policies,
        "model_versus": {
            policy: bootstrap_difference(runs[MODEL], runs[policy])
            for policy in (NAIVE, HISTORICAL)
        },
        "tight_budget": allocation,
    }


def evaluate_frozen(
    daily: pd.DataFrame,
    origin: int,
    choices: dict[str, Any],
    levels: dict[str, float],
    assumptions: Assumptions,
) -> tuple[pd.DataFrame, dict[str, Any]]:
    """Évalue tous les choix figés sur les 28 jours qui suivent ``origin``."""
    daily = daily.loc[daily["day_index"] <= origin + HORIZON]
    if daily["day_index"].max() != origin + HORIZON:
        raise FinalTestError(f"Il manque des jours après {origin} pour évaluer le test")
    rows, forecasts = evaluate_forecasts(daily, origin, choices["forecast"], levels)
    report = {"days": [origin + 1, origin + HORIZON], "choices": choices, "forecasts": forecasts}
    return rows, report | {"stock": evaluate_stock(daily, origin, choices, assumptions)}


def run_final_test(
    test_config: Path, project_config: Path, silver_path: Path, output_dir: Path
) -> dict[str, Any]:
    """Lance le test final une seule fois et écrit son résultat."""
    metrics_path = output_dir / "metrics.json"
    if metrics_path.exists():
        raise FinalTestError(f"Le test final a déjà été évalué : {metrics_path}")
    choices = load_toml(test_config)
    rows, report = evaluate_frozen(
        pd.read_parquet(silver_path),
        choices["last_known_day"],
        choices,
        load_levels(project_config),
        load_assumptions(project_config),
    )
    output_dir.mkdir(parents=True, exist_ok=True)
    rows.to_parquet(output_dir / "test_forecasts.parquet", index=False)
    metrics_path.write_text(
        json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    return report
