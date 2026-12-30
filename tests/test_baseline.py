"""Tests des prévisions de référence."""

from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from supplymind.cli import main
from supplymind.forecasting.baseline import (
    HORIZON,
    METHODS,
    TEST_DAYS,
    evaluate_baselines,
    forecast_window,
    load_development_sales,
    run_baseline,
    score,
)

DAYS = 420


def make_daily(units: np.ndarray, closed_days: tuple[int, ...] = ()) -> pd.DataFrame:
    """Construit une table Silver à un produit."""
    day_index = np.arange(1, len(units) + 1)
    return pd.DataFrame(
        {
            "item_id": "A",
            "day_index": day_index,
            "date": pd.Timestamp("2015-01-01") + pd.to_timedelta(day_index, unit="D"),
            "demand_segment": "regular",
            "units": units,
            "store_closed": np.isin(day_index, closed_days),
        }
    )


def weekly_pattern() -> np.ndarray:
    return np.tile([1, 2, 3, 4, 5, 6, 7], DAYS // 7)


@pytest.mark.parametrize("method", [name for name in METHODS if name != "mean_28_days"])
def test_seasonal_methods_reproduce_a_weekly_pattern(method: str) -> None:
    result = forecast_window(make_daily(weekly_pattern()), origin=300, method=method)

    assert len(result) == HORIZON
    np.testing.assert_allclose(result["forecast"], result["units"])


@pytest.mark.parametrize("method", list(METHODS))
def test_forecast_never_uses_days_after_the_origin(method: str) -> None:
    changed = weekly_pattern()
    changed[300:] = 999

    before = forecast_window(make_daily(weekly_pattern()), 300, method)
    after = forecast_window(make_daily(changed), 300, method)

    np.testing.assert_array_equal(before["forecast"], after["forecast"])


def test_closed_day_does_not_lower_the_forecast() -> None:
    units = weekly_pattern()
    units[297] = 0

    result = forecast_window(make_daily(units, closed_days=(298,)), 300, "last_week")

    np.testing.assert_allclose(result["forecast"], result["units"])


def test_score_matches_hand_calculation_and_ignores_closed_days() -> None:
    forecasts = pd.DataFrame(
        {
            "forecast": [3.0, 1.0, 50.0],
            "units": [1, 3, 0],
            "store_closed": [False, False, True],
        }
    )

    assert score(forecasts) == {"mae": 2.0, "rmse": 2.0, "wmape": 1.0, "bias": 0.0}


def test_validation_values_do_not_influence_the_selected_method() -> None:
    noisy = np.random.default_rng(0).poisson(weekly_pattern())
    changed = noisy.copy()
    changed[-2 * HORIZON :] = 500

    _, original = evaluate_baselines(make_daily(noisy))
    _, altered = evaluate_baselines(make_daily(changed))

    assert original["selection"] == altered["selection"]
    assert original["selected_method"] == altered["selected_method"]


def test_final_test_days_have_no_influence_on_results(tmp_path: Path) -> None:
    changed = weekly_pattern()
    changed[-TEST_DAYS:] = 999
    make_daily(weekly_pattern()).to_parquet(tmp_path / "a.parquet")
    make_daily(changed).to_parquet(tmp_path / "b.parquet")

    assert load_development_sales(tmp_path / "b.parquet")["day_index"].max() == DAYS - TEST_DAYS
    assert run_baseline(tmp_path / "a.parquet", tmp_path / "a") == run_baseline(
        tmp_path / "b.parquet", tmp_path / "b"
    )


def test_command_explains_a_missing_silver_table(tmp_path: Path, capsys) -> None:
    assert main(["evaluate-baseline", "--silver-file", str(tmp_path / "none.parquet")]) == 1
    assert "Run build-silver first" in capsys.readouterr().out
