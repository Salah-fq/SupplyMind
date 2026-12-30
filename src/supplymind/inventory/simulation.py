"""Simulation quotidienne des stocks et comparaison des politiques de commande.

M5 ne contient ni stock, ni coût, ni délai : tout ce qui n'est pas une vente est simulé à partir
des hypothèses de ``configs/project.toml``.
"""

from __future__ import annotations

import json
from collections.abc import Sequence
from dataclasses import dataclass, replace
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
from supplymind.forecasting.lightgbm_model import HISTORY_DAYS
from supplymind.ingestion.m5 import load_toml
from supplymind.inventory.demand import (
    HISTORICAL,
    MODEL,
    NAIVE,
    TRAINING_SPAN,
    build_total_examples,
    policy_targets,
)

LEVELS = (0.5, 0.6, 0.7, 0.8, 0.85, 0.9, 0.95, 0.975, 0.99)
SETTINGS: dict[str, Sequence[float]] = {
    NAIVE: (0, 1, 2, 3, 4, 5, 6, 8, 10, 12),
    HISTORICAL: LEVELS,
    MODEL: LEVELS,
}


@dataclass(frozen=True)
class Assumptions:
    """Hypothèses simulées ; aucune ne vient de M5."""

    lead_time_days: int
    target_fill_rate: float
    initial_stock_days: float
    lot_size: int
    weekly_budget_factor: float
    capacity_days: float
    purchase_share: float
    holding_share: float
    stockout_share: float

    @property
    def covered_days(self) -> int:
        return self.lead_time_days + 1


def load_assumptions(project_config_path: Path) -> Assumptions:
    """Lit les hypothèses de simulation dans la configuration du projet."""
    simulation = load_toml(project_config_path)["simulation"]
    costs = simulation["cost_assumptions"]
    return Assumptions(
        lead_time_days=int(simulation["lead_time_days"]),
        target_fill_rate=float(simulation["target_service_level"]),
        initial_stock_days=float(simulation["initial_stock_days"]),
        lot_size=int(simulation["lot_size"]),
        weekly_budget_factor=float(simulation["weekly_budget_factor"]),
        capacity_days=float(simulation["capacity_days"]),
        purchase_share=float(costs["purchase_cost_share_of_sell_price"]),
        holding_share=float(costs["daily_holding_cost_share_of_purchase_cost"]),
        stockout_share=float(costs["stockout_cost_share_of_sell_price"]),
    )


@dataclass(frozen=True)
class Scenario:
    """Demande réelle et limites, connues au début de chaque bloc de 28 jours."""

    demand: pd.DataFrame
    initial_stock: np.ndarray
    price: np.ndarray
    weekly_budget: pd.Series
    capacity: pd.Series


def build_scenario(
    daily: pd.DataFrame, training_origins: Sequence[int], assumptions: Assumptions
) -> Scenario:
    """Prépare une simulation continue, sans utiliser de vente future pour les limites."""
    start, end = training_origins[0], training_origins[-1] + HORIZON
    history = prepare_history(daily)
    units = daily.pivot(index="day_index", columns="item_id", values="units")
    prices = daily.loc[daily["day_index"] <= start].groupby("item_id")["sell_price"].median()
    price = prices.loc[units.columns].to_numpy()

    days = pd.RangeIndex(start + 1, end + 1, name="day_index")
    budget, capacity = pd.Series(index=days, dtype=float), pd.Series(index=days, dtype=float)
    for origin in training_origins:
        mean = history.loc[origin - HISTORY_DAYS + 1 : origin].mean().to_numpy()
        block = slice(origin + 1, origin + HORIZON)
        cost = assumptions.purchase_share * (mean * price).sum()
        budget.loc[block] = assumptions.weekly_budget_factor * 7 * cost
        capacity.loc[block] = assumptions.capacity_days * mean.sum()
        if origin == start:
            initial = np.ceil(assumptions.initial_stock_days * mean)
    return Scenario(units.loc[days], initial, price, budget, capacity)


def allocate_lots(
    position: np.ndarray,
    target: np.ndarray,
    unit_cost: np.ndarray,
    lot_size: int,
    budget: float,
    room: float,
    demand_samples: np.ndarray | None = None,
    lost_unit_cost: np.ndarray | None = None,
) -> tuple[np.ndarray, bool]:
    """Lots à commander pour atteindre ``target``, et présence d'une limite atteinte.

    Quand tout ne tient pas dans le budget ou la capacité, chaque lot va au produit dont le
    stock est le plus loin de sa cible. Avec ``demand_samples`` (tirages × produits), il va
    plutôt au produit qui évite le plus de coût de rupture attendu par dollar dépensé.
    """
    wanted = np.ceil(np.clip(target - position, 0, None) / lot_size - 1e-9).astype(int)
    lot_cost = unit_cost * lot_size
    if wanted @ lot_cost <= budget + 1e-9 and wanted.sum() * lot_size <= room + 1e-9:
        return wanted * lot_size, False

    lots = np.zeros_like(wanted)
    while True:
        possible = (lots < wanted) & (lot_cost <= budget + 1e-9)
        if room + 1e-9 < lot_size or not possible.any():
            return lots * lot_size, True
        level = position + lots * lot_size
        if demand_samples is None:
            score = -level / np.maximum(target, 1e-9)
        else:
            extra_sales = np.clip(demand_samples - level, 0, lot_size).mean(axis=0)
            score = extra_sales * lost_unit_cost / lot_cost
        chosen = int(np.where(possible, score, -np.inf).argmax())
        lots[chosen] += 1
        budget -= lot_cost[chosen]
        room -= lot_size


def simulate(
    scenario: Scenario,
    targets: pd.DataFrame,
    assumptions: Assumptions,
    demand_samples: dict[int, np.ndarray] | None = None,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Déroule les jours : livraison, commande, puis ventes. Renvoie produits-jours et journées.

    La cible d'un matin est lue à l'origine de la veille. Les commandes qui arriveraient après
    la fin de la simulation ne sont pas passées : elles n'auraient aucun effet mesurable.
    """
    lead = assumptions.lead_time_days
    demand = scenario.demand.to_numpy()
    days = scenario.demand.index
    unit_cost = assumptions.purchase_share * scenario.price
    stock = scenario.initial_stock.astype(float)
    arrivals = np.zeros((len(days) + lead, demand.shape[1]))
    levels = targets.reindex(columns=scenario.demand.columns)

    sold, closing, ordered, daily_rows = [], [], [], []
    for number, day in enumerate(days):
        if number % 7 == 0:
            budget = scenario.weekly_budget.loc[day]
        stock = stock + arrivals[number]
        quantity, limited = np.zeros(len(stock)), False
        position = stock + arrivals[number + 1 :].sum(axis=0)
        if number + lead < len(days):
            quantity, limited = allocate_lots(
                position,
                levels.loc[day - 1].to_numpy(),
                unit_cost,
                assumptions.lot_size,
                budget,
                scenario.capacity.loc[day] - position.sum(),
                None if demand_samples is None else demand_samples[day - 1],
                assumptions.stockout_share * scenario.price,
            )
            arrivals[number + lead] += quantity
        spent = float(quantity @ unit_cost)
        budget -= spent
        served = np.minimum(stock, demand[number])
        stock = stock - served
        sold.append(served)
        closing.append(stock)
        ordered.append(quantity)
        daily_rows.append(
            {
                "day_index": day,
                "spent": spent,
                "limited": limited,
                "capacity_used": (position.sum() + quantity.sum()) / scenario.capacity.loc[day],
            }
        )

    items = scenario.demand.columns
    rows = pd.DataFrame(
        {
            "day_index": np.repeat(days, len(items)),
            "item_id": np.tile(items, len(days)),
            "demand": demand.ravel(),
            "sold": np.concatenate(sold),
            "ordered": np.concatenate(ordered),
            "closing_stock": np.concatenate(closing),
            "price": np.tile(scenario.price, len(days)),
        }
    )
    rows["lost"] = rows["demand"] - rows["sold"]
    rows["stock_value"] = rows["closing_stock"] * rows["price"] * assumptions.purchase_share
    rows["holding_cost"] = rows["stock_value"] * assumptions.holding_share
    rows["stockout_cost"] = rows["lost"] * rows["price"] * assumptions.stockout_share
    return rows, pd.DataFrame(daily_rows)


def summarize(rows: pd.DataFrame, days: pd.DataFrame, scenario: Scenario) -> dict[str, float]:
    """Service, stock, coûts et utilisation des limites d'une simulation."""
    count = len(days)
    weeks = np.arange(count) // 7
    weekly_budget = scenario.weekly_budget.to_numpy()[::7]
    weekly_spent = days["spent"].groupby(weeks).sum().to_numpy()
    active = weekly_spent > 0
    holding, stockout = rows["holding_cost"].sum(), rows["stockout_cost"].sum()
    return {
        "fill_rate": float(rows["sold"].sum() / rows["demand"].sum()),
        "stockout_share": float((rows["lost"] > 0).mean()),
        "average_stock": float(rows["closing_stock"].sum() / count),
        "average_stock_value": float(rows["stock_value"].sum() / count),
        "holding_cost": float(holding),
        "stockout_cost": float(stockout),
        "total_cost": float(holding + stockout),
        "purchases": float(days["spent"].sum()),
        "budget_used": float(weekly_spent[active].sum() / weekly_budget[active].sum()),
        "capacity_used": float(days["capacity_used"].mean()),
        "limited_days": int(days["limited"].sum()),
    }


def select_setting(scores: dict[float, dict[str, float]], target: float) -> float:
    """Plus petit stock moyen parmi les réglages qui atteignent le taux de service visé."""
    reached = {s: v for s, v in scores.items() if v["fill_rate"] >= target}
    if not reached:
        return max(scores, key=lambda setting: scores[setting]["fill_rate"])
    return min(reached, key=lambda setting: reached[setting]["average_stock_value"])


def stock_at_fill_rate(scores: dict[float, dict[str, float]], fill_rate: float) -> float | None:
    """Valeur du stock nécessaire pour un taux de service, interpolée entre deux réglages."""
    points = sorted((v["fill_rate"], v["average_stock_value"]) for v in scores.values())
    rates, values = zip(*points, strict=True)
    if not rates[0] <= fill_rate <= rates[-1]:
        return None
    return float(np.interp(fill_rate, rates, values))


def bootstrap_difference(
    model: pd.DataFrame, other: pd.DataFrame, draws: int = 5000, seed: int = 42
) -> dict[str, list[float]]:
    """Écarts du modèle avec une autre politique, en rééchantillonnant les produits."""
    columns = ["demand", "sold", "stock_value"]
    ours = model.groupby("item_id")[columns].sum()
    theirs = other.groupby("item_id")[columns].sum().loc[ours.index]
    picks = np.random.default_rng(seed).integers(0, len(ours), (draws, len(ours)))
    a, b = ours.to_numpy()[picks].sum(axis=1), theirs.to_numpy()[picks].sum(axis=1)
    fill = a[:, 1] / a[:, 0] - b[:, 1] / b[:, 0]
    stock = a[:, 2] / b[:, 2] - 1
    return {
        "fill_rate_points_ci95": [float(v) for v in np.quantile(fill, [0.025, 0.975])],
        "stock_value_change_ci95": [float(v) for v in np.quantile(stock, [0.025, 0.975])],
    }


def decision_origins(training_origins: Sequence[int], lead: int) -> list[int]:
    end = training_origins[-1] + HORIZON
    return list(range(training_origins[0], end - lead))


def prepare_examples(
    daily: pd.DataFrame, periods: dict[str, Sequence[int]], assumptions: Assumptions
) -> pd.DataFrame:
    """Exemples de demande cumulée pour l'entraînement et toutes les décisions."""
    days = assumptions.covered_days
    first_day = int(prepare_history(daily).dropna().index.min())
    earliest = max(first_day + HISTORY_DAYS - 1, periods["selection"][0] - days - TRAINING_SPAN)
    last_origin = decision_origins(periods["validation"], assumptions.lead_time_days)[-1]
    return build_total_examples(daily, range(earliest, last_origin + 1), days)


def evaluate_policies(
    daily: pd.DataFrame, assumptions: Assumptions
) -> tuple[pd.DataFrame, dict[str, Any]]:
    """Règle chaque politique sur l'entraînement, puis compare les politiques en validation."""
    periods = dict(zip(("selection", "validation"), evaluation_origins(daily), strict=True))
    days, lead = assumptions.covered_days, assumptions.lead_time_days
    examples = prepare_examples(daily, periods, assumptions)

    scenarios, targets, scores = {}, {}, {}
    for period, origins in periods.items():
        scenarios[period] = build_scenario(daily, origins, assumptions)
        targets[period] = policy_targets(
            daily, origins, decision_origins(origins, lead), SETTINGS, days, examples
        )
        scores[period] = {
            policy: {
                setting: summarize(
                    *simulate(scenarios[period], targets[period][policy, setting], assumptions),
                    scenarios[period],
                )
                for setting in settings
            }
            for policy, settings in SETTINGS.items()
        }

    selected = {
        policy: select_setting(scores["selection"][policy], assumptions.target_fill_rate)
        for policy in SETTINGS
    }
    runs = {
        policy: simulate(
            scenarios["validation"], targets["validation"][policy, setting], assumptions
        )[0]
        for policy, setting in selected.items()
    }
    variants = {
        "no_limits": replace(assumptions, weekly_budget_factor=1e9, capacity_days=1e9),
        "budget_equal_to_mean": replace(assumptions, weekly_budget_factor=1.0),
        "capacity_14_days": replace(assumptions, capacity_days=14.0),
    }
    sensitivity = {}
    for name, variant in variants.items():
        scenario = build_scenario(daily, periods["validation"], variant)
        sensitivity[name] = {
            policy: summarize(
                *simulate(scenario, targets["validation"][policy, setting], variant), scenario
            )
            for policy, setting in selected.items()
        }
    report = {
        "assumptions": vars(assumptions),
        "covered_days": days,
        "selected_settings": selected,
        "selection": {p: scores["selection"][p][s] for p, s in selected.items()},
        "validation": {p: scores["validation"][p][s] for p, s in selected.items()},
        "stock_value_at_target_fill_rate": {
            p: stock_at_fill_rate(scores["validation"][p], assumptions.target_fill_rate)
            for p in SETTINGS
        },
        "model_versus": {
            p: bootstrap_difference(runs[MODEL], runs[p]) for p in (NAIVE, HISTORICAL)
        },
        "sensitivity": sensitivity,
        "all_settings": scores,
    }
    rows = pd.concat([run.assign(policy=policy) for policy, run in runs.items()])
    return rows.reset_index(drop=True), report


def run_simulation(project_config: Path, silver_path: Path, output_dir: Path) -> dict[str, Any]:
    """Compare les politiques puis écrit les stocks simulés et les mesures."""
    rows, report = evaluate_policies(
        load_development_sales(silver_path), load_assumptions(project_config)
    )
    output_dir.mkdir(parents=True, exist_ok=True)
    rows.to_parquet(output_dir / "validation_stock.parquet", index=False)
    (output_dir / "metrics.json").write_text(
        json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    return report
