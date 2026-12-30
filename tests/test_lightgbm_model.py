"""Tests de la prévision LightGBM."""

import numpy as np
import pandas as pd
import pytest

from supplymind.forecasting import lightgbm_model
from supplymind.forecasting.lightgbm_model import (
    HORIZON,
    OBJECTIVES,
    build_examples,
    compare_mae,
    evaluate_lightgbm,
    forecast_lightgbm,
    training_origins,
)

ORIGIN = 392


def make_daily(days: int = 448) -> pd.DataFrame:
    """Quatre produits au rythme hebdomadaire, avec des ventes bruitées."""
    rng = np.random.default_rng(0)
    day_index = np.arange(1, days + 1)
    frames = []
    for number in range(1, 5):
        level = number * (1 + day_index % 7)
        frames.append(
            pd.DataFrame(
                {
                    "item_id": f"P{number}",
                    "day_index": day_index,
                    "date": pd.Timestamp("2015-01-01") + pd.to_timedelta(day_index, unit="D"),
                    "demand_segment": "regular",
                    "units": rng.poisson(level),
                    "store_closed": False,
                    "snap": 0,
                    "event_type_1": None,
                    "sell_price": 2.0,
                }
            )
        )
    return pd.concat(frames, ignore_index=True)


@pytest.fixture(autouse=True)
def few_rounds(monkeypatch) -> None:
    monkeypatch.setattr(lightgbm_model, "BOOSTING_ROUNDS", 10)


def test_training_targets_never_go_past_the_origin() -> None:
    origins = training_origins(ORIGIN, first_day=1)

    assert max(origins) + HORIZON == ORIGIN
    assert min(origins) >= 56


def test_features_match_hand_calculation() -> None:
    daily = make_daily()
    examples = build_examples(daily, [ORIGIN])
    row = examples.loc[examples["item_id"].eq("P2") & examples["horizon"].eq(9)].iloc[0]
    past = daily.loc[daily["item_id"] == "P2"].set_index("day_index")["units"]

    same_weekday = [past[ORIGIN + 2 - 7 * week] for week in range(1, 5)]
    assert row["day_index"] == ORIGIN + 9
    assert row["weekday_last"] == same_weekday[0]
    assert row["weekday_mean_4"] == np.mean(same_weekday)
    assert row["mean_7"] == past.loc[ORIGIN - 6 : ORIGIN].mean()
    assert row["price_ratio"] == 1


@pytest.mark.parametrize("objective", OBJECTIVES)
def test_sales_after_the_origin_do_not_change_the_forecast(objective: str) -> None:
    daily = make_daily()
    changed = daily.copy()
    changed.loc[changed["day_index"] > ORIGIN, "units"] = 999

    before = forecast_lightgbm(daily, ORIGIN, objective)
    after = forecast_lightgbm(changed, ORIGIN, objective)

    np.testing.assert_array_equal(before["forecast"], after["forecast"])
    assert before["forecast"].ge(0).all()


def test_compare_mae_measures_a_known_gain() -> None:
    base = pd.DataFrame(
        {
            "day_index": [1, 2, 1, 2],
            "item_id": ["A", "A", "B", "B"],
            "units": [5, 5, 5, 5],
            "store_closed": False,
        }
    )

    gain = compare_mae(base.assign(forecast=6.0), base.assign(forecast=8.0))

    assert gain["mean"] == 2
    assert gain["ci95"] == [2, 2]
    assert gain["products_improved"] == gain["products"] == 2


def test_validation_sales_do_not_influence_the_selected_objective() -> None:
    daily = make_daily()
    changed = daily.copy()
    changed.loc[changed["day_index"] > ORIGIN, "units"] = 500

    _, original = evaluate_lightgbm(daily)
    _, altered = evaluate_lightgbm(changed)

    assert original["selection"] == altered["selection"]
    assert original["selected_objective"] == altered["selected_objective"]
