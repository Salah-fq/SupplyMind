import csv
from pathlib import Path

import pytest

from supplymind.ingestion.raw_inspection import (
    CALENDAR_COLUMNS,
    PRICE_COLUMNS,
    SALES_DAY_COLUMNS,
    SALES_ID_COLUMNS,
    RawDataError,
    inspect_raw_layer,
    write_manifest,
)


def _write_csv(path: Path, columns: tuple[str, ...]) -> None:
    with path.open("w", encoding="utf-8", newline="") as destination:
        writer = csv.writer(destination)
        writer.writerow(columns)
        writer.writerow(["0"] * len(columns))


def _create_valid_raw_layer(raw_dir: Path) -> None:
    raw_dir.mkdir()
    _write_csv(raw_dir / "calendar.csv", CALENDAR_COLUMNS)
    _write_csv(
        raw_dir / "sales_train_validation.csv",
        SALES_ID_COLUMNS + SALES_DAY_COLUMNS,
    )
    _write_csv(raw_dir / "sell_prices.csv", PRICE_COLUMNS)


def test_inspect_raw_layer_validates_all_required_files(tmp_path: Path) -> None:
    raw_dir = tmp_path / "raw"
    _create_valid_raw_layer(raw_dir)

    inspections = inspect_raw_layer(raw_dir)

    assert [inspection.file_name for inspection in inspections] == [
        "calendar.csv",
        "sales_train_validation.csv",
        "sell_prices.csv",
    ]
    assert all(inspection.row_count == 1 for inspection in inspections)
    assert all(len(inspection.sha256) == 64 for inspection in inspections)


def test_inspect_raw_layer_rejects_a_missing_file(tmp_path: Path) -> None:
    raw_dir = tmp_path / "raw"
    raw_dir.mkdir()

    with pytest.raises(RawDataError, match="Missing required Raw files"):
        inspect_raw_layer(raw_dir)


def test_write_manifest_creates_a_traceable_receipt(tmp_path: Path) -> None:
    raw_dir = tmp_path / "raw"
    output_path = tmp_path / "bronze" / "ingestion_manifest.json"
    _create_valid_raw_layer(raw_dir)

    manifest = write_manifest(raw_dir, output_path)

    assert output_path.is_file()
    assert manifest["manifest_version"] == 1
    assert manifest["source_layer"] == "raw"
    assert len(manifest["files"]) == 3

