"""Tests de la règle des produits en pause, sur des données simulées."""

from pathlib import Path

import pandas as pd
import pytest
from test_inventory import make_daily

from supplymind.final_test import FinalTestError
from supplymind.forecasting import lightgbm_model
from supplymind.ingestion.m5 import load_toml
from supplymind.second_test import evaluate_pause_rule, run_second_test

CONFIGS = Path(__file__).parents[1] / "configs"
LEVELS = {"low": 0.1, "central": 0.5, "high": 0.9}
ORIGIN = 420


@pytest.fixture(autouse=True)
def few_rounds(monkeypatch) -> None:
    monkeypatch.setattr(lightgbm_model, "BOOSTING_ROUNDS", 3)


def make_paused(days: int) -> pd.DataFrame:
    """P2 ne se vend plus pendant les ``days`` jours qui précèdent la prévision."""
    daily = make_daily()
    pause = daily["item_id"].eq("P2") & daily["day_index"].between(ORIGIN - days + 1, ORIGIN)
    # Les autres jours se vendent toujours, pour que la pause ait une longueur exacte.
    daily["units"] = daily["units"].clip(lower=1).mask(pause, 0)
    return daily


@pytest.mark.parametrize(("days", "expected"), [(6, 0), (7, 1)])
def test_only_products_paused_long_enough_are_set_to_zero(days: int, expected: int) -> None:
    choices = load_toml(CONFIGS / "second_test.toml")["forecast"]

    rows, report = evaluate_pause_rule(make_paused(days), ORIGIN, choices, LEVELS)

    assert report["paused_products"]["count"] == expected
    assert (rows.loc[rows["paused"], "corrected"] == 0).all()
    active = rows.loc[~rows["paused"]]
    pd.testing.assert_series_equal(active["corrected"], active["initial"], check_names=False)


def test_forecasts_ignore_test_sales() -> None:
    choices = load_toml(CONFIGS / "second_test.toml")["forecast"]
    daily = make_paused(10)
    changed = daily.copy()
    changed.loc[changed["day_index"] > ORIGIN, "units"] = 500

    before, _ = evaluate_pause_rule(daily, ORIGIN, choices, LEVELS)
    after, _ = evaluate_pause_rule(changed, ORIGIN, choices, LEVELS)

    columns = ["paused", "initial", "corrected", "reference", "low", "high"]
    pd.testing.assert_frame_equal(before[columns], after[columns])


def test_an_existing_result_is_never_replaced(tmp_path) -> None:
    (tmp_path / "metrics.json").write_text("{}", encoding="utf-8")

    with pytest.raises(FinalTestError, match="déjà été évalué"):
        run_second_test(CONFIGS / "second_test.toml", tmp_path, tmp_path, tmp_path, tmp_path)
