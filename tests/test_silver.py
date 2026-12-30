"""Tests de la couche Silver."""

import json
from pathlib import Path

import pandas as pd
import pytest

from supplymind.ingestion.m5 import calculate_md5
from supplymind.transformation.silver import (
    BRONZE_TABLES,
    SilverDataError,
    build_daily_sales,
    build_silver_layer,
    check_daily_sales,
)


def make_tables() -> dict[str, pd.DataFrame]:
    """Deux produits sur quatre jours ; le magasin est fermé le troisième."""
    days = ["d_1", "d_2", "d_3", "d_4"]
    items = ["A", "B"]
    sales = pd.DataFrame([[0, 2, 0, 1], [5, 0, 0, 4]], columns=days)
    sales = sales.assign(item_id=items, store_id="CA_1", dept_id="FOODS_1")
    calendar = pd.DataFrame(
        {
            "d": days,
            "date": ["2011-12-23", "2011-12-24", "2011-12-25", "2011-12-26"],
            "wm_yr_wk": [1, 2, 2, 2],
            "event_name_1": [None, None, "Christmas", None],
            "event_type_1": [None, None, "National", None],
            "snap_CA": [0, 0, 0, 0],
        }
    )
    prices = pd.DataFrame(
        {
            "store_id": "CA_1",
            "item_id": ["A", "B", "B"],
            "wm_yr_wk": [2, 1, 2],
            "sell_price": [1.0, 2.0, 3.0],
        }
    )
    products = pd.DataFrame({"item_id": items, "demand_segment": ["medium", "regular"]})
    return {"sales": sales, "calendar": calendar, "prices": prices, "products": products}


def write_bronze(bronze_dir: Path, tables: dict[str, pd.DataFrame]) -> None:
    bronze_dir.mkdir()
    outputs = {}
    for name, filename in BRONZE_TABLES.items():
        tables[name].to_parquet(bronze_dir / filename, index=False)
        outputs[filename] = {"md5": calculate_md5(bronze_dir / filename)}
    (bronze_dir / "manifest.json").write_text(json.dumps({"outputs": outputs}), "utf-8")


def test_daily_sales_start_at_first_sale_and_flag_closed_days() -> None:
    daily = build_daily_sales(**make_tables())

    assert daily.loc[daily["item_id"] == "A", "units"].tolist() == [2, 0, 1]
    assert daily.loc[daily["item_id"] == "B", "sell_price"].tolist() == [2, 3, 3, 3]
    assert daily.loc[daily["store_closed"], "date"].dt.day.unique().tolist() == [25]
    assert not any(check_daily_sales(daily).values())


def test_silver_is_not_written_when_a_price_is_missing(tmp_path: Path) -> None:
    tables = make_tables()
    tables["prices"] = tables["prices"].iloc[1:]
    write_bronze(tmp_path / "bronze", tables)

    with pytest.raises(SilverDataError, match="missing_or_invalid_prices"):
        build_silver_layer(tmp_path / "bronze", tmp_path / "silver")

    assert not (tmp_path / "silver").exists()


def test_silver_rejects_a_modified_bronze_table(tmp_path: Path) -> None:
    write_bronze(tmp_path / "bronze", make_tables())
    make_tables()["sales"].head(1).to_parquet(tmp_path / "bronze" / BRONZE_TABLES["sales"])

    with pytest.raises(SilverDataError, match="modifiée"):
        build_silver_layer(tmp_path / "bronze", tmp_path / "silver")


def test_silver_layer_writes_table_and_report(tmp_path: Path) -> None:
    write_bronze(tmp_path / "bronze", make_tables())

    report = build_silver_layer(tmp_path / "bronze", tmp_path / "silver")

    assert report["rows"] == len(pd.read_parquet(tmp_path / "silver" / "daily_sales.parquet"))
    assert report["closed_dates"] == ["2011-12-25"]
