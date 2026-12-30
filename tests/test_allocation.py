"""Tests de la répartition d'un budget serré."""

import numpy as np
import pandas as pd
import pytest
from test_inventory import ASSUMPTIONS, make_daily

from supplymind.forecasting import lightgbm_model
from supplymind.inventory import allocation
from supplymind.inventory.allocation import (
    SAMPLES,
    compare_costs,
    demand_samples,
    evaluate_allocation,
)
from supplymind.inventory.simulation import allocate_lots


def test_lots_go_where_they_avoid_the_most_cost_per_dollar() -> None:
    # P1 se vendra à coup sûr ; P2 une fois sur deux. La règle simple préfère P2, plus vide.
    samples = np.column_stack([np.full(10, 12.0), np.repeat([0.0, 12.0], 5)])
    position, target, cost = np.zeros(2) + [3, 0], np.array([12.0, 12.0]), np.array([1.0, 1.0])

    simple, _ = allocate_lots(position, target, cost, 6, budget=6, room=1e9)
    optimised, limited = allocate_lots(position, target, cost, 6, 6, 1e9, samples, cost)
    # Une rupture trois fois plus chère sur P2 justifie de le servir d'abord.
    costly, _ = allocate_lots(position, target, cost, 6, 6, 1e9, samples, np.array([1.0, 3.0]))

    assert simple.tolist() == [0, 6]
    assert optimised.tolist() == [6, 0] and limited
    assert costly.tolist() == [0, 6]


def test_the_rule_does_not_matter_when_the_budget_is_large() -> None:
    position, target, cost = np.array([1.0, 5.0]), np.array([12.0, 20.0]), np.array([1.0, 2.0])
    samples = np.random.default_rng(0).poisson(10, (SAMPLES, 2)).astype(float)

    simple, _ = allocate_lots(position, target, cost, 6, 1e9, 1e9)
    optimised, limited = allocate_lots(position, target, cost, 6, 1e9, 1e9, samples, cost)

    assert simple.tolist() == optimised.tolist() == [12, 18]
    assert not limited


def test_samples_follow_the_quantiles() -> None:
    items = pd.Index(["P1", "P2"])
    tables = {
        level: pd.DataFrame([[100 * level, 5.0]], index=[7], columns=items)
        for level in (0.1, 0.5, 0.9)
    }

    drawn = demand_samples(tables, items)[7]

    assert drawn.shape == (SAMPLES, 2)
    assert drawn[:, 0].min() == pytest.approx(10) and drawn[:, 0].max() == pytest.approx(90)
    assert np.median(drawn[:, 0]) == pytest.approx(50)
    assert (drawn[:, 1] == 5).all()


def test_cost_change_matches_hand_calculation() -> None:
    reference = pd.DataFrame(
        {"item_id": ["P1", "P2"], "holding_cost": [1.0, 1.0], "stockout_cost": [9.0, 9.0]}
    )

    result = compare_costs(reference.assign(stockout_cost=[4.0, 4.0]), reference)

    assert result["change"] == pytest.approx(-0.5)
    assert result["ci95"] == pytest.approx([-0.5, -0.5])


def test_validation_sales_do_not_influence_the_choices(monkeypatch) -> None:
    monkeypatch.setattr(lightgbm_model, "BOOSTING_ROUNDS", 3)
    monkeypatch.setattr(allocation, "BUDGET_FACTORS", (0.8,))
    monkeypatch.setattr(allocation, "TARGET_LEVELS", (0.5, 0.9))
    daily = make_daily()
    changed = daily.copy()
    changed.loc[changed["day_index"] > 392, "units"] = 500

    original = evaluate_allocation(daily, ASSUMPTIONS)[1]["budgets"]["0.8"]
    altered = evaluate_allocation(changed, ASSUMPTIONS)[1]["budgets"]["0.8"]

    runs = [name for name in original if not name.endswith("/gain")]
    assert len(runs) == 4
    for name in runs:
        assert original[name]["target_level"] == altered[name]["target_level"]
        assert original[name]["selection"] == altered[name]["selection"]
