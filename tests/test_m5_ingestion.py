"""Tests unitaires de la sélection du portefeuille M5."""

import json
from pathlib import Path

import pandas as pd
import pytest

from supplymind.cli import main
from supplymind.ingestion.m5 import (
    build_bronze_layer,
    calculate_md5,
    find_day_columns,
    select_product_portfolio,
)
from supplymind.ingestion.raw_inspection import CALENDAR_COLUMNS

PROJECT_CONFIG = Path(__file__).parents[1] / "configs" / "project.toml"


def make_product(item_number: int, demand: list[int]) -> dict[str, object]:
    """Construit une petite ligne M5 synthétique pour les tests."""
    item_id = f"FOODS_1_{item_number:03d}"
    row: dict[str, object] = {
        "id": f"{item_id}_CA_1_validation",
        "item_id": item_id,
        "dept_id": "FOODS_1",
        "cat_id": "FOODS",
        "store_id": "CA_1",
        "state_id": "CA",
    }
    row.update({f"d_{day}": value for day, value in enumerate(demand, start=1)})
    return row


def test_find_day_columns_sorts_numeric_suffixes() -> None:
    columns = ["id", "d_10", "d_2", "item_id", "d_1"]

    assert find_day_columns(columns) == ["d_1", "d_2", "d_10"]


def test_select_product_portfolio_stratifies_demand() -> None:
    sales = pd.DataFrame(
        [
            make_product(1, [3, 3, 3, 3, 3]),
            make_product(2, [2, 2, 2, 0, 0]),
            make_product(3, [1, 0, 1, 0, 0]),
            make_product(4, [1, 0, 0, 0, 0]),
            make_product(5, [0, 0, 0, 0, 0]),
        ]
    )

    selected = select_product_portfolio(
        sales,
        training_day_columns=["d_1", "d_2", "d_3", "d_4", "d_5"],
        segment_sizes={"regular": 1, "medium": 1, "intermittent": 1},
        min_history_days=1,
    )

    assert set(selected["item_id"]) == {
        "FOODS_1_001",
        "FOODS_1_003",
        "FOODS_1_004",
    }
    assert set(selected["demand_segment"]) == {
        "regular",
        "medium",
        "intermittent",
    }


def test_calculate_md5_reads_file_in_chunks(tmp_path) -> None:
    file_path = tmp_path / "sample.txt"
    file_path.write_bytes(b"SupplyMind")

    assert calculate_md5(file_path) == "6e46d1688977a4b874efed8deef400e2"


def test_days_before_first_sale_do_not_make_a_product_intermittent() -> None:
    sales = pd.DataFrame([make_product(1, [0] * 8 + [4, 6])])
    days = find_day_columns(sales.columns)

    selected = select_product_portfolio(sales, days, {"regular": 1}, min_history_days=1)

    product = selected.iloc[0]
    assert product["active_days_train"] == 2
    assert product["nonzero_share_train"] == 1
    assert product["mean_daily_sales_train"] == 5


def test_products_with_short_or_empty_history_are_not_candidates() -> None:
    sales = pd.DataFrame([make_product(1, [0] * 8 + [4, 6]), make_product(2, [0] * 10)])
    days = find_day_columns(sales.columns)

    with pytest.raises(ValueError, match="0 produits disponibles"):
        select_product_portfolio(sales, days, {"regular": 1}, min_history_days=3)


def write_raw_layer(raw_dir: Path, reserved_value: int = 1) -> None:
    """Écrit un petit M5 complet : 60 produits et les 1 913 jours attendus."""
    training = range(1829)
    products = [make_product(n, [n] * 1829 + [reserved_value] * 84) for n in range(1, 21)]
    products += [
        make_product(n, [n * (day % 3 == 0) for day in training] + [reserved_value] * 84)
        for n in range(21, 41)
    ]
    products += [
        make_product(n, [n * (day % 10 == 0) for day in training] + [reserved_value] * 84)
        for n in range(41, 61)
    ]
    raw_dir.mkdir()
    pd.DataFrame(products).to_csv(raw_dir / "sales_train_validation.csv", index=False)
    pd.DataFrame(
        [
            {"store_id": "CA_1", "item_id": p["item_id"], "wm_yr_wk": 11101, "sell_price": 2.0}
            for p in products
        ]
    ).to_csv(raw_dir / "sell_prices.csv", index=False)
    pd.DataFrame([dict.fromkeys(CALENDAR_COLUMNS, 0)]).to_csv(raw_dir / "calendar.csv", index=False)


def test_build_bronze_writes_the_layer_and_ignores_reserved_days(tmp_path: Path) -> None:
    write_raw_layer(tmp_path / "raw_a", reserved_value=0)
    write_raw_layer(tmp_path / "raw_b", reserved_value=999)

    manifest = build_bronze_layer(PROJECT_CONFIG, tmp_path / "raw_a", tmp_path / "a")
    build_bronze_layer(PROJECT_CONFIG, tmp_path / "raw_b", tmp_path / "b")

    first = pd.read_parquet(tmp_path / "a" / "selected_products.parquet")
    second = pd.read_parquet(tmp_path / "b" / "selected_products.parquet")
    pd.testing.assert_frame_equal(first, second)
    assert first["demand_segment"].value_counts().to_dict() == {
        "regular": 20,
        "medium": 15,
        "intermittent": 15,
    }
    assert manifest == json.loads((tmp_path / "a" / "manifest.json").read_text("utf-8"))
    assert manifest["scope"]["selection_training_last_day"] == "d_1829"
    assert set(manifest["sources"]) == {
        "calendar.csv",
        "sales_train_validation.csv",
        "sell_prices.csv",
    }


def test_build_bronze_command_reports_missing_sources(tmp_path: Path, capsys) -> None:
    code = main(
        ["build-bronze", "--raw-dir", str(tmp_path), "--project-config", str(PROJECT_CONFIG)]
    )

    assert code == 1
    assert "Bronze build failed" in capsys.readouterr().out
