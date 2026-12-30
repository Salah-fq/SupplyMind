"""Tests des prévisions par quantiles."""

from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from supplymind.forecasting import lightgbm_model
from supplymind.forecasting.quantiles import (
    BOUNDS,
    evaluate_quantiles,
    forecast_quantiles,
    load_levels,
    score_quantiles,
)

LEVELS = {"low": 0.1, "central": 0.5, "high": 0.9}
ORIGIN = 392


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


@pytest.fixture(autouse=True)
def few_rounds(monkeypatch) -> None:
    monkeypatch.setattr(lightgbm_model, "BOOSTING_ROUNDS", 10)


def test_levels_come_from_the_project_configuration() -> None:
    config = Path(__file__).parents[1] / "configs" / "project.toml"

    assert load_levels(config) == LEVELS


def test_bounds_are_ordered_and_ignore_future_sales() -> None:
    daily = make_daily()
    changed = daily.copy()
    changed.loc[changed["day_index"] > ORIGIN, "units"] = 999

    before = forecast_quantiles(daily, ORIGIN, LEVELS)
    after = forecast_quantiles(changed, ORIGIN, LEVELS)

    for name, forecasts in before.items():
        assert len(forecasts) == 3 * 28
        assert (forecasts["low"] <= forecasts["central"]).all()
        assert (forecasts["central"] <= forecasts["high"]).all()
        pd.testing.assert_frame_equal(forecasts[BOUNDS], after[name][BOUNDS])


def test_reference_quantiles_match_hand_calculation() -> None:
    daily = make_daily()
    result = forecast_quantiles(daily, ORIGIN, LEVELS)["same_weekday_8_weeks"]
    row = result.loc[result["item_id"].eq("P2") & result["day_index"].eq(ORIGIN + 9)].iloc[0]
    past = daily.loc[daily["item_id"] == "P2"].set_index("day_index")["units"]

    same_weekday = [past[ORIGIN + 2 - 7 * week] for week in range(1, 9)]
    assert row["high"] == pytest.approx(np.quantile(same_weekday, 0.9))


def test_scores_match_hand_calculation_and_ignore_closed_days() -> None:
    forecasts = pd.DataFrame(
        {
            "units": [0, 5, 20, 0],
            "low": [1.0, 1.0, 1.0, 9.0],
            "central": [5.0, 5.0, 5.0, 9.0],
            "high": [10.0, 10.0, 10.0, 9.0],
            "store_closed": [False, False, False, True],
        }
    )

    scores = score_quantiles(forecasts, LEVELS)

    assert scores["coverage"] == pytest.approx(1 / 3)
    assert scores["below_low"] == pytest.approx(1 / 3)
    assert scores["at_or_below_high"] == pytest.approx(2 / 3)
    assert scores["width"] == 9
    # Lignes : (0,9 + 2,5 + 1), (0,4 + 0 + 0,5) et (1,9 + 7,5 + 9), sur trois quantiles.
    assert scores["pinball"] == pytest.approx((4.4 + 0.9 + 18.4) / 9)


def test_validation_sales_do_not_influence_the_choices() -> None:
    daily = make_daily()
    changed = daily.copy()
    changed.loc[changed["day_index"] > ORIGIN, "units"] = 500

    _, original = evaluate_quantiles(daily, LEVELS)
    _, altered = evaluate_quantiles(changed, LEVELS)

    for key in ("selection", "selected_reference"):
        assert original[key] == altered[key]
