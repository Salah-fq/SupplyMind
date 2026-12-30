"""Construction de la couche Silver : une ligne par produit et par jour."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pandas as pd

from supplymind.ingestion.m5 import calculate_md5, find_day_columns

KEY = ["store_id", "item_id", "date"]
BRONZE_TABLES = {
    "sales": "sales_selected_wide.parquet",
    "calendar": "calendar.parquet",
    "prices": "sell_prices_selected.parquet",
    "products": "selected_products.parquet",
}


class SilverDataError(ValueError):
    """Signale une couche Bronze absente, modifiée ou incohérente."""


def load_bronze(bronze_dir: Path) -> dict[str, pd.DataFrame]:
    """Lit les tables Bronze après avoir vérifié leur empreinte."""
    manifest_path = bronze_dir / "manifest.json"
    if not manifest_path.is_file():
        raise SilverDataError(f"Manifeste Bronze introuvable : {manifest_path}")
    outputs = json.loads(manifest_path.read_text(encoding="utf-8"))["outputs"]
    tables = {}
    for name, filename in BRONZE_TABLES.items():
        path = bronze_dir / filename
        if not path.is_file() or calculate_md5(path) != outputs[filename]["md5"]:
            raise SilverDataError(f"Table Bronze absente ou modifiée : {filename}")
        tables[name] = pd.read_parquet(path)
    return tables


def build_daily_sales(
    sales: pd.DataFrame,
    calendar: pd.DataFrame,
    prices: pd.DataFrame,
    products: pd.DataFrame,
) -> pd.DataFrame:
    """Passe les ventes au format long et joint calendrier, prix et segment.

    Les jours précédant la première vente sont retirés. Les autres zéros sont conservés :
    ``store_closed`` signale les jours où aucun produit du portefeuille n'est vendu.
    """
    daily = sales.melt(
        id_vars=["store_id", "item_id", "dept_id"],
        value_vars=find_day_columns(sales.columns),
        var_name="d",
        value_name="units",
    )
    calendar_columns = ["d", "date", "wm_yr_wk", "event_name_1", "event_type_1", "snap_CA"]
    daily = daily.merge(calendar[calendar_columns], on="d", how="left", validate="many_to_one")
    daily = daily.merge(
        prices, on=["store_id", "item_id", "wm_yr_wk"], how="left", validate="many_to_one"
    )
    daily = daily.merge(
        products[["item_id", "demand_segment"]], on="item_id", how="left", validate="many_to_one"
    )
    daily["date"] = pd.to_datetime(daily["date"])
    daily["day_index"] = daily["d"].str.removeprefix("d_").astype(int)
    daily["store_closed"] = daily.groupby("date")["units"].transform("sum").eq(0)

    first_sale = daily.loc[daily["units"] > 0].groupby("item_id")["day_index"].min()
    daily = daily.loc[daily["day_index"] >= daily["item_id"].map(first_sale)]
    daily = daily.rename(columns={"snap_CA": "snap"}).drop(columns=["d", "wm_yr_wk"])
    return daily.sort_values(KEY).reset_index(drop=True)


def check_daily_sales(daily: pd.DataFrame) -> dict[str, int]:
    """Compte les anomalies bloquantes ; toutes les valeurs doivent valoir zéro."""
    gaps = daily.groupby("item_id")["date"].diff().dropna().ne(pd.Timedelta(days=1))
    return {
        "duplicate_keys": int(daily.duplicated(KEY).sum()),
        "missing_dates": int(daily["date"].isna().sum() + gaps.sum()),
        "missing_or_negative_units": int((~daily["units"].ge(0)).sum()),
        "missing_or_invalid_prices": int((~daily["sell_price"].gt(0)).sum()),
        "missing_segments": int(daily["demand_segment"].isna().sum()),
    }


def build_silver_layer(bronze_dir: Path, silver_dir: Path) -> dict[str, Any]:
    """Écrit la table Silver et son rapport de qualité, ou échoue sans rien écrire."""
    daily = build_daily_sales(**load_bronze(bronze_dir))
    checks = check_daily_sales(daily)
    failures = {name: count for name, count in checks.items() if count}
    if failures:
        raise SilverDataError(f"Contrôles de qualité échoués : {failures}")

    silver_dir.mkdir(parents=True, exist_ok=True)
    output = silver_dir / "daily_sales.parquet"
    daily.to_parquet(output, index=False)
    closed = daily.loc[daily["store_closed"], "date"].drop_duplicates().sort_values()
    report = {
        "layer": "silver",
        "rows": len(daily),
        "products": int(daily["item_id"].nunique()),
        "first_date": str(daily["date"].min().date()),
        "last_date": str(daily["date"].max().date()),
        "closed_dates": [str(date.date()) for date in closed],
        "checks": checks,
        "md5": calculate_md5(output),
    }
    (silver_dir / "quality_report.json").write_text(
        json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    return report
