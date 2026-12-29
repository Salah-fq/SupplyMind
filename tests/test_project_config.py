"""Tests des invariants essentiels de la configuration MVP."""

import tomllib
from pathlib import Path

PROJECT_ROOT = Path(__file__).parents[1]


def test_project_configuration_is_coherent() -> None:
    config_path = PROJECT_ROOT / "configs" / "project.toml"

    with config_path.open("rb") as config_file:
        config = tomllib.load(config_file)

    assert config["project"]["forecast_horizon_days"] == 28
    assert config["scope"]["product_count"] == 50

    forecast = config["forecast"]
    assert forecast["lower_quantile"] < forecast["central_quantile"] < forecast["upper_quantile"]

    simulation = config["simulation"]
    assert simulation["lead_time_days"] > 0
    assert 0 < simulation["target_service_level"] < 1
