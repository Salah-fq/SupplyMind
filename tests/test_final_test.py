"""Tests de l'évaluation finale, sur des données simulées."""

from pathlib import Path

import pandas as pd
import pytest
from test_inventory import ASSUMPTIONS, make_daily

from supplymind.final_test import FinalTestError, evaluate_frozen, run_final_test
from supplymind.forecasting import lightgbm_model
from supplymind.ingestion.m5 import load_toml

CONFIGS = Path(__file__).parents[1] / "configs"
LEVELS = {"low": 0.1, "central": 0.5, "high": 0.9}


@pytest.fixture(autouse=True)
def few_rounds(monkeypatch) -> None:
    monkeypatch.setattr(lightgbm_model, "BOOSTING_ROUNDS", 3)


def test_frozen_forecasts_ignore_test_sales() -> None:
    choices = load_toml(CONFIGS / "final_test.toml")
    daily = make_daily()
    changed = daily.copy()
    changed.loc[changed["day_index"] > 420, "units"] = 500

    rows, report = evaluate_frozen(daily, 420, choices, LEVELS, ASSUMPTIONS)
    altered, _ = evaluate_frozen(changed, 420, choices, LEVELS, ASSUMPTIONS)

    assert report["days"] == [421, 448]
    assert len(rows) == 3 * 28
    columns = ["low", "central", "high", "forecast"]
    pd.testing.assert_frame_equal(rows[columns], altered[columns])


def test_missing_test_days_are_refused() -> None:
    choices = load_toml(CONFIGS / "final_test.toml")

    with pytest.raises(FinalTestError, match="Il manque des jours"):
        evaluate_frozen(make_daily(440), 420, choices, LEVELS, ASSUMPTIONS)


def test_an_existing_result_is_never_replaced(tmp_path) -> None:
    (tmp_path / "metrics.json").write_text("{}", encoding="utf-8")

    with pytest.raises(FinalTestError, match="déjà été évalué"):
        run_final_test(
            CONFIGS / "final_test.toml", CONFIGS / "project.toml", tmp_path / "absent", tmp_path
        )

    assert (tmp_path / "metrics.json").read_text(encoding="utf-8") == "{}"
