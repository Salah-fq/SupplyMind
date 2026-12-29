"""Téléchargement et construction de la couche Bronze du dataset M5."""

from __future__ import annotations

import hashlib
import json
import shutil
import tomllib
import urllib.request
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

import pandas as pd

from supplymind.ingestion.raw_inspection import inspect_raw_layer

SALES_ID_COLUMNS = [
    "id",
    "item_id",
    "dept_id",
    "cat_id",
    "store_id",
    "state_id",
]
EXPECTED_RAW_FILES = {
    "calendar.csv",
    "sales_train_validation.csv",
    "sell_prices.csv",
}
DEFAULT_SEGMENT_SIZES = {
    "regular": 20,
    "medium": 15,
    "intermittent": 15,
}
DEFAULT_MIN_HISTORY_DAYS = 365
RESERVED_DAYS = 84


def load_toml(path: Path) -> dict[str, Any]:
    """Charge un fichier TOML et renvoie son contenu."""
    with path.open("rb") as file:
        return tomllib.load(file)


def calculate_md5(path: Path, chunk_size: int = 1024 * 1024) -> str:
    """Calcule l'empreinte MD5 d'un fichier sans le charger en mémoire."""
    digest = hashlib.md5()
    with path.open("rb") as file:
        while chunk := file.read(chunk_size):
            digest.update(chunk)
    return digest.hexdigest()


def download_file(url: str, destination: Path, expected_md5: str) -> Path:
    """Télécharge atomiquement un fichier et vérifie son empreinte MD5."""
    destination.parent.mkdir(parents=True, exist_ok=True)

    if destination.exists() and calculate_md5(destination) == expected_md5:
        return destination

    partial_path = destination.with_suffix(destination.suffix + ".part")
    request = urllib.request.Request(
        url,
        headers={"User-Agent": "SupplyMind/0.1 data ingestion"},
    )
    with urllib.request.urlopen(request) as response:
        with partial_path.open("wb") as output_file:
            shutil.copyfileobj(response, output_file, length=1024 * 1024)

    actual_md5 = calculate_md5(partial_path)
    if actual_md5 != expected_md5:
        partial_path.unlink(missing_ok=True)
        raise ValueError(
            f"Empreinte invalide pour {destination.name}: "
            f"attendue={expected_md5}, obtenue={actual_md5}"
        )

    partial_path.replace(destination)
    return destination


def download_m5_sources(source_config_path: Path, raw_dir: Path) -> list[Path]:
    """Télécharge les trois sources M5 déclarées dans la configuration."""
    source_config = load_toml(source_config_path)
    declared_files = {entry["name"] for entry in source_config["files"]}
    if declared_files != EXPECTED_RAW_FILES:
        raise ValueError(
            "La configuration doit déclarer exactement les trois fichiers M5 attendus."
        )

    downloaded_files = []
    for entry in source_config["files"]:
        downloaded_files.append(
            download_file(
                url=entry["url"],
                destination=raw_dir / entry["name"],
                expected_md5=entry["md5"],
            )
        )
    return downloaded_files


def find_day_columns(columns: Sequence[str]) -> list[str]:
    """Retourne les colonnes d_n dans leur ordre chronologique."""
    day_columns = [column for column in columns if column.startswith("d_")]
    return sorted(day_columns, key=lambda column: int(column.removeprefix("d_")))


def classify_demand(nonzero_share: pd.Series) -> pd.Series:
    """Classe sommairement les produits selon leur fréquence de vente."""
    segment = pd.Series("medium", index=nonzero_share.index, dtype="string")
    segment.loc[nonzero_share >= 0.50] = "regular"
    segment.loc[nonzero_share <= 0.20] = "intermittent"
    return segment


def select_product_portfolio(
    sales: pd.DataFrame,
    training_day_columns: Sequence[str],
    segment_sizes: Mapping[str, int] = DEFAULT_SEGMENT_SIZES,
    min_history_days: int = DEFAULT_MIN_HISTORY_DAYS,
) -> pd.DataFrame:
    """Sélectionne un portefeuille déterministe depuis la période d'entraînement.

    Les jours précédant la première vente ne comptent pas : M5 y inscrit des zéros
    même si le produit n'est pas encore en rayon. Les compter ferait passer un produit
    récent et très vendu pour un produit intermittent.
    """
    missing_columns = set(SALES_ID_COLUMNS).difference(sales.columns)
    missing_columns.update(set(training_day_columns).difference(sales.columns))
    if missing_columns:
        raise ValueError(f"Colonnes manquantes: {sorted(missing_columns)}")

    demand = sales.loc[:, training_day_columns]
    metadata = sales.loc[:, SALES_ID_COLUMNS].copy()
    has_sale = demand.gt(0)
    # Avant la première vente, le cumul des jours vendus vaut zéro.
    active_days = has_sale.cumsum(axis=1).gt(0).sum(axis=1)
    metadata["active_days_train"] = active_days
    metadata["total_sales_train"] = demand.sum(axis=1)
    metadata["mean_daily_sales_train"] = metadata["total_sales_train"] / active_days
    metadata["nonzero_share_train"] = has_sale.sum(axis=1) / active_days
    metadata = metadata.loc[active_days >= max(min_history_days, 1)].copy()
    metadata["demand_segment"] = classify_demand(metadata["nonzero_share_train"])

    selected_parts = []
    for segment, required_count in segment_sizes.items():
        candidates = metadata.loc[metadata["demand_segment"] == segment].copy()
        if len(candidates) < required_count:
            raise ValueError(
                f"Segment {segment!r}: {len(candidates)} produits disponibles "
                f"pour {required_count} demandés."
            )
        candidates = candidates.sort_values(
            ["mean_daily_sales_train", "item_id"],
            ascending=[False, True],
        )
        selected_parts.append(candidates.head(required_count))

    selected = pd.concat(selected_parts, ignore_index=True)
    return selected.sort_values(
        ["demand_segment", "mean_daily_sales_train", "item_id"],
        ascending=[True, False, True],
    ).reset_index(drop=True)


def read_sales_scope(
    sales_path: Path,
    store_id: str,
    category_id: str,
) -> pd.DataFrame:
    """Lit par blocs les ventes et conserve uniquement le périmètre du MVP."""
    scoped_chunks = []
    for chunk in pd.read_csv(sales_path, chunksize=2_000):
        scoped = chunk.loc[(chunk["store_id"] == store_id) & (chunk["cat_id"] == category_id)]
        if not scoped.empty:
            scoped_chunks.append(scoped)
    if not scoped_chunks:
        raise ValueError(
            f"Aucune vente trouvée pour store_id={store_id!r}, cat_id={category_id!r}."
        )
    return pd.concat(scoped_chunks, ignore_index=True)


def read_prices_scope(
    prices_path: Path,
    store_id: str,
    selected_item_ids: set[str],
) -> pd.DataFrame:
    """Lit par blocs les prix associés aux produits sélectionnés."""
    scoped_chunks = []
    for chunk in pd.read_csv(prices_path, chunksize=250_000):
        scoped = chunk.loc[
            (chunk["store_id"] == store_id) & (chunk["item_id"].isin(selected_item_ids))
        ]
        if not scoped.empty:
            scoped_chunks.append(scoped)
    if not scoped_chunks:
        raise ValueError("Aucun prix trouvé pour le portefeuille sélectionné.")
    return pd.concat(scoped_chunks, ignore_index=True)


def build_bronze_layer(
    project_config_path: Path,
    raw_dir: Path,
    bronze_dir: Path,
) -> dict[str, Any]:
    """Filtre le périmètre M5 et écrit une couche Bronze en Parquet."""
    project_config = load_toml(project_config_path)
    scope = project_config["scope"]
    store_id = scope["store_id"]
    category_id = scope["category_id"]
    product_count = scope["product_count"]

    raw_files = inspect_raw_layer(raw_dir)

    sales_scope = read_sales_scope(
        raw_dir / "sales_train_validation.csv",
        store_id,
        category_id,
    )
    day_columns = find_day_columns(sales_scope.columns)
    if len(day_columns) <= RESERVED_DAYS:
        raise ValueError("Historique insuffisant pour réserver validation et test.")
    training_day_columns = day_columns[:-RESERVED_DAYS]

    selected_products = select_product_portfolio(
        sales_scope,
        training_day_columns,
        min_history_days=scope["min_history_days"],
    )
    if len(selected_products) != product_count:
        raise ValueError(
            f"La sélection produit {len(selected_products)} produits au lieu de {product_count}."
        )

    selected_item_ids = set(selected_products["item_id"])
    selected_sales = sales_scope.loc[sales_scope["item_id"].isin(selected_item_ids)].copy()
    selected_prices = read_prices_scope(
        raw_dir / "sell_prices.csv",
        store_id,
        selected_item_ids,
    )
    calendar = pd.read_csv(raw_dir / "calendar.csv")

    bronze_dir.mkdir(parents=True, exist_ok=True)
    output_frames = {
        "calendar.parquet": calendar,
        "sales_selected_wide.parquet": selected_sales,
        "sell_prices_selected.parquet": selected_prices,
        "selected_products.parquet": selected_products,
    }
    for filename, frame in output_frames.items():
        frame.to_parquet(bronze_dir / filename, index=False)

    manifest = {
        "dataset": "M5 Forecasting - Accuracy",
        "layer": "bronze",
        "scope": {
            "store_id": store_id,
            "category_id": category_id,
            "selected_product_count": int(len(selected_products)),
            "selection_training_first_day": training_day_columns[0],
            "selection_training_last_day": training_day_columns[-1],
            "reserved_days": RESERVED_DAYS,
            "min_history_days": scope["min_history_days"],
        },
        "sources": {file.file_name: {"sha256": file.sha256} for file in raw_files},
        "outputs": {
            filename: {
                "rows": int(len(frame)),
                "columns": int(len(frame.columns)),
                "md5": calculate_md5(bronze_dir / filename),
            }
            for filename, frame in output_frames.items()
        },
    }
    manifest_path = bronze_dir / "manifest.json"
    manifest_path.write_text(
        json.dumps(manifest, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    return manifest
