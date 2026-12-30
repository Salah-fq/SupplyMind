"""Tests de la simulation des stocks et des politiques de commande."""

from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from supplymind.forecasting import lightgbm_model
from supplymind.inventory import simulation
from supplymind.inventory.demand import (
    HISTORICAL,
    MODEL,
    NAIVE,
    build_total_examples,
    policy_targets,
)
from supplymind.inventory.simulation import (
    Assumptions,
    Scenario,
    allocate_lots,
    build_scenario,
    evaluate_policies,
    load_assumptions,
    select_setting,
    simulate,
    stock_at_fill_rate,
    summarize,
)

ASSUMPTIONS = Assumptions(
    lead_time_days=2,
    target_fill_rate=0.95,
    initial_stock_days=14,
    lot_size=6,
    weekly_budget_factor=1.2,
    capacity_days=21,
    purchase_share=0.6,
    holding_share=0.001,
    stockout_share=2.0,
)
SETTINGS = {NAIVE: (0, 4), HISTORICAL: (0.5, 0.9), MODEL: (0.5, 0.9)}


def make_daily(days: int = 448) -> pd.DataFrame:
    """Trois produits au rythme hebdomadaire, avec des ventes bruitées."""
    rng = np.random.default_rng(0)
    day_index = np.arange(1, days + 1)
    frames = [
        pd.DataFrame(
            {
                "item_id": f"P{number}",
                "day_index": day_index,
                "date": pd.Timestamp("2015-01-01") + pd.to_timedelta(day_index, unit="D"),
                "demand_segment": "regular",
                "units": rng.poisson(number * (1 + day_index % 7)),
                "store_closed": False,
                "snap": 0,
                "event_type_1": None,
                "sell_price": 2.0,
            }
        )
        for number in range(1, 4)
    ]
    return pd.concat(frames, ignore_index=True)


def make_scenario(demand: list[int], stock: float, budget: float = 1e9) -> Scenario:
    days = pd.RangeIndex(1, len(demand) + 1, name="day_index")
    return Scenario(
        demand=pd.DataFrame({"P1": demand}, index=days),
        initial_stock=np.array([stock]),
        price=np.array([10.0]),
        weekly_budget=pd.Series(budget, index=days),
        capacity=pd.Series(1e9, index=days),
    )


def test_assumptions_come_from_the_project_configuration() -> None:
    loaded = load_assumptions(Path(__file__).parents[1] / "configs" / "project.toml")

    assert loaded.lead_time_days == 7
    assert loaded.covered_days == 8
    assert loaded.lot_size == 6


def test_simulation_matches_hand_calculation() -> None:
    scenario = make_scenario([4, 4, 4, 4], stock=5)
    targets = pd.DataFrame({"P1": [10.0] * 4}, index=range(4))

    rows, days = simulate(scenario, targets, ASSUMPTIONS)
    result = summarize(rows, days, scenario)

    # Jour 1 : 5 en stock, commande de 6. Jour 2 : 1 + 6 en route, commande de 6.
    # Les jours 3 et 4 ne commandent plus : la livraison tomberait après la fin.
    assert rows["ordered"].tolist() == [6, 6, 0, 0]
    assert rows["sold"].tolist() == [4, 1, 4, 4]
    assert rows["closing_stock"].tolist() == [1, 0, 2, 4]
    assert result["fill_rate"] == pytest.approx(13 / 16)
    assert result["stockout_share"] == pytest.approx(1 / 4)
    assert result["stockout_cost"] == pytest.approx(3 * 10 * 2)
    assert result["holding_cost"] == pytest.approx(7 * 10 * 0.6 * 0.001)
    assert result["purchases"] == pytest.approx(12 * 10 * 0.6)


def test_stock_is_conserved_and_weekly_budget_is_respected() -> None:
    scenario = make_scenario([5] * 21, stock=20, budget=150)
    targets = pd.DataFrame({"P1": [60.0] * 21}, index=range(21))

    rows, days = simulate(scenario, targets, ASSUMPTIONS)

    assert 20 + rows["ordered"].sum() - rows["sold"].sum() == rows["closing_stock"].iloc[-1]
    # Un lot coûte 36 : quatre lots au plus par semaine.
    assert days["spent"].groupby(np.arange(21) // 7).sum().max() == pytest.approx(144)
    assert days["limited"].any()


def test_limited_lots_go_to_the_product_furthest_from_its_target() -> None:
    position, target = np.array([9.0, 0.0]), np.array([20.0, 20.0])
    cost = np.array([1.0, 1.0])

    free, free_limited = allocate_lots(position, target, cost, 6, budget=1e9, room=1e9)
    budget, budget_limited = allocate_lots(position, target, cost, 6, budget=18, room=1e9)
    room, _ = allocate_lots(position, target, cost, 6, budget=1e9, room=11)

    assert free.tolist() == [12, 24] and not free_limited
    assert budget.tolist() == [6, 12] and budget_limited
    assert room.tolist() == [0, 6]


def test_targets_and_limits_ignore_future_sales(monkeypatch) -> None:
    monkeypatch.setattr(lightgbm_model, "BOOSTING_ROUNDS", 10)
    daily, origin, days = make_daily(), 392, 8
    changed = daily.copy()
    changed.loc[changed["day_index"] > origin, "units"] = 999

    def compute(frame: pd.DataFrame) -> dict:
        examples = build_total_examples(frame, range(200, origin + 1), days)
        return policy_targets(frame, [origin], [origin], SETTINGS, days, examples)

    before, after = compute(daily), compute(changed)
    for key, table in before.items():
        assert table.shape == (1, 3)
        pd.testing.assert_frame_equal(table, after[key])
    assert before[NAIVE, 4].loc[origin, "P2"] == pytest.approx(
        12
        * daily.loc[daily["item_id"].eq("P2") & daily["day_index"].between(365, 392)].units.mean()
    )

    limits = [build_scenario(frame, [origin], ASSUMPTIONS) for frame in (daily, changed)]
    pd.testing.assert_series_equal(limits[0].weekly_budget, limits[1].weekly_budget)
    np.testing.assert_array_equal(limits[0].initial_stock, limits[1].initial_stock)


def test_total_demand_is_the_sum_of_the_covered_days() -> None:
    daily = make_daily()
    row = build_total_examples(daily, [300], 8).set_index("item_id").loc["P3"]
    expected = daily.loc[daily["item_id"].eq("P3") & daily["day_index"].between(301, 308), "units"]

    assert row["units"] == expected.sum()


def test_setting_is_the_smallest_stock_reaching_the_target() -> None:
    scores = {
        1: {"fill_rate": 0.90, "average_stock_value": 10.0},
        2: {"fill_rate": 0.96, "average_stock_value": 22.0},
        3: {"fill_rate": 0.99, "average_stock_value": 40.0},
    }

    assert select_setting(scores, 0.95) == 2
    assert select_setting(scores, 0.999) == 3
    assert stock_at_fill_rate(scores, 0.93) == pytest.approx(16)
    assert stock_at_fill_rate(scores, 0.5) is None


def test_validation_sales_do_not_influence_the_settings(monkeypatch) -> None:
    monkeypatch.setattr(lightgbm_model, "BOOSTING_ROUNDS", 5)
    monkeypatch.setattr(simulation, "SETTINGS", SETTINGS)
    daily = make_daily()
    changed = daily.copy()
    changed.loc[changed["day_index"] > 392, "units"] = 500

    _, original = evaluate_policies(daily, ASSUMPTIONS)
    _, altered = evaluate_policies(changed, ASSUMPTIONS)

    assert original["selected_settings"] == altered["selected_settings"]
    assert original["selection"] == altered["selection"]
    assert original["validation"] != altered["validation"]
