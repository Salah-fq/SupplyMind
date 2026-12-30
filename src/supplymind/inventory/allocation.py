"""Répartition d'un budget serré entre les produits.

Deux règles reçoivent les mêmes prévisions, les mêmes cibles et le même budget. La règle simple
donne chaque lot au produit le plus loin de sa cible. La règle optimisée le donne au produit qui
évite le plus de coût de rupture attendu par dollar. Ce gain diminue à chaque lot d'un même
produit : choisir les lots un par un est donc optimal, à l'arrondi du dernier lot près.
"""

from __future__ import annotations

import json
from dataclasses import replace
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from supplymind.forecasting.baseline import evaluation_origins, load_development_sales
from supplymind.inventory.demand import HISTORICAL, MODEL, NAIVE, policy_targets
from supplymind.inventory.simulation import (
    Assumptions,
    Scenario,
    build_scenario,
    decision_origins,
    load_assumptions,
    prepare_examples,
    simulate,
    summarize,
)

PRIORITY = "priority_rule"
OPTIMISED = "optimised"
RULES = (PRIORITY, OPTIMISED)
SOURCES = (HISTORICAL, MODEL)

# Quantiles qui décrivent toute la distribution, et ceux qui peuvent servir de stock visé.
DISTRIBUTION_LEVELS = (0.05, 0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9, 0.95, 0.99)
TARGET_LEVELS = (0.4, 0.5, 0.6, 0.7, 0.8, 0.9, 0.95)
SAMPLES = 50

# Budget hebdomadaire en multiple des ventes moyennes. Le scénario principal vaut 0,8.
BUDGET_FACTORS = (1.0, 0.9, 0.8, 0.7, 0.6)
MAIN_FACTOR = 0.8


def demand_samples(tables: dict[float, pd.DataFrame], items: pd.Index) -> dict[int, np.ndarray]:
    """Convertit les quantiles de chaque origine en tirages équiprobables (tirages × produits)."""
    levels = sorted(tables)
    values = np.stack([tables[level][items].to_numpy() for level in levels])
    points = (np.arange(SAMPLES) + 0.5) / SAMPLES
    upper = np.clip(np.searchsorted(levels, points), 1, len(levels) - 1)
    low, high = np.take(levels, upper - 1), np.take(levels, upper)
    # Hors des quantiles connus, la distribution garde la valeur extrême connue.
    weight = np.clip((points - low) / (high - low), 0, 1)[:, None, None]
    samples = values[upper - 1] * (1 - weight) + values[upper] * weight
    return {origin: samples[:, row] for row, origin in enumerate(tables[levels[0]].index)}


def compare_costs(
    rows: pd.DataFrame, reference: pd.DataFrame, draws: int = 5000, seed: int = 42
) -> dict[str, Any]:
    """Variation relative du coût simulé, avec un intervalle par rééchantillonnage des produits."""

    def by_product(frame: pd.DataFrame) -> pd.Series:
        return (frame["holding_cost"] + frame["stockout_cost"]).groupby(frame["item_id"]).sum()

    ours, theirs = by_product(rows), by_product(reference)
    theirs = theirs.loc[ours.index].to_numpy()
    ours = ours.to_numpy()
    picks = np.random.default_rng(seed).integers(0, len(ours), (draws, len(ours)))
    changes = ours[picks].sum(axis=1) / theirs[picks].sum(axis=1) - 1
    return {
        "change": float(ours.sum() / theirs.sum() - 1),
        "ci95": [float(value) for value in np.quantile(changes, [0.025, 0.975])],
    }


def _simulate_and_score(
    scenario: Scenario,
    targets: pd.DataFrame,
    assumptions: Assumptions,
    drawn: dict[int, np.ndarray] | None,
) -> tuple[pd.DataFrame, dict[str, float]]:
    rows, days = simulate(scenario, targets, assumptions, drawn)
    return rows, summarize(rows, days, scenario)


def evaluate_allocation(
    daily: pd.DataFrame, assumptions: Assumptions
) -> tuple[pd.DataFrame, dict[str, Any]]:
    """Choisit chaque stock visé sur l'entraînement, puis compare les règles en validation."""
    periods = dict(zip(("selection", "validation"), evaluation_origins(daily), strict=True))
    examples = prepare_examples(daily, periods, assumptions)
    settings = {NAIVE: (), HISTORICAL: DISTRIBUTION_LEVELS, MODEL: DISTRIBUTION_LEVELS}
    items = pd.Index(sorted(daily["item_id"].unique()))

    tables, samples = {}, {}
    for period, origins in periods.items():
        decisions = decision_origins(origins, assumptions.lead_time_days)
        targets = policy_targets(
            daily, origins, decisions, settings, assumptions.covered_days, examples
        )
        for source in SOURCES:
            table = {level: targets[source, level] for level in DISTRIBUTION_LEVELS}
            tables[period, source] = table
            samples[period, source] = demand_samples(table, items)

    report: dict[str, Any] = {"main_budget_factor": MAIN_FACTOR, "budgets": {}}
    kept = []
    for factor in BUDGET_FACTORS:
        limited = replace(assumptions, weekly_budget_factor=factor)
        scenarios = {p: build_scenario(daily, origins, limited) for p, origins in periods.items()}
        result: dict[str, Any] = {}
        for source in SOURCES:
            runs = {}
            for rule in RULES:
                drawn = {p: samples[p, source] if rule == OPTIMISED else None for p in periods}
                selection = {
                    level: _simulate_and_score(
                        scenarios["selection"],
                        tables["selection", source][level],
                        limited,
                        drawn["selection"],
                    )[1]
                    for level in TARGET_LEVELS
                }
                level = min(selection, key=lambda value: selection[value]["total_cost"])
                runs[rule], validation = _simulate_and_score(
                    scenarios["validation"],
                    tables["validation", source][level],
                    limited,
                    drawn["validation"],
                )
                result[f"{source}/{rule}"] = {
                    "target_level": level,
                    "selection": selection[level],
                    "validation": validation,
                }
                if factor == MAIN_FACTOR:
                    kept.append(runs[rule].assign(source=source, rule=rule))
            selected = [result[f"{source}/{rule}"]["selection"]["total_cost"] for rule in RULES]
            result[f"{source}/gain"] = {
                "selection_change": selected[1] / selected[0] - 1,
                "validation": compare_costs(runs[OPTIMISED], runs[PRIORITY]),
            }
        report["budgets"][str(factor)] = result
    return pd.concat(kept, ignore_index=True), report


def run_allocation(project_config: Path, silver_path: Path, output_dir: Path) -> dict[str, Any]:
    """Compare les règles de répartition puis écrit les stocks simulés et les mesures."""
    rows, report = evaluate_allocation(
        load_development_sales(silver_path), load_assumptions(project_config)
    )
    output_dir.mkdir(parents=True, exist_ok=True)
    rows.to_parquet(output_dir / "validation_stock.parquet", index=False)
    (output_dir / "metrics.json").write_text(
        json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    return report
