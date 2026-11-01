"""Validate and describe the immutable M5 Raw layer."""

import csv
import hashlib
import json
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path

REQUIRED_FILES = (
    "calendar.csv",
    "sales_train_validation.csv",
    "sell_prices.csv",
)

CALENDAR_COLUMNS = (
    "date",
    "wm_yr_wk",
    "weekday",
    "wday",
    "month",
    "year",
    "d",
    "event_name_1",
    "event_type_1",
    "event_name_2",
    "event_type_2",
    "snap_CA",
    "snap_TX",
    "snap_WI",
)
SALES_ID_COLUMNS = ("id", "item_id", "dept_id", "cat_id", "store_id", "state_id")
SALES_DAY_COLUMNS = tuple(f"d_{day}" for day in range(1, 1914))
PRICE_COLUMNS = ("store_id", "item_id", "wm_yr_wk", "sell_price")

EXPECTED_COLUMNS = {
    "calendar.csv": CALENDAR_COLUMNS,
    "sales_train_validation.csv": SALES_ID_COLUMNS + SALES_DAY_COLUMNS,
    "sell_prices.csv": PRICE_COLUMNS,
}


class RawDataError(ValueError):
    """Raised when the M5 Raw layer is missing or structurally invalid."""


@dataclass(frozen=True)
class CsvInspection:
    """Technical metadata collected without changing a source CSV."""

    file_name: str
    size_bytes: int
    row_count: int
    column_count: int
    sha256: str


def _read_header(path: Path) -> tuple[str, ...]:
    with path.open("r", encoding="utf-8", newline="") as source:
        try:
            return tuple(next(csv.reader(source)))
        except StopIteration as error:
            raise RawDataError(f"Raw file is empty: {path.name}") from error


def _validate_header(file_name: str, actual_columns: tuple[str, ...]) -> None:
    expected_columns = EXPECTED_COLUMNS[file_name]
    if actual_columns != expected_columns:
        missing = [column for column in expected_columns if column not in actual_columns]
        unexpected = [column for column in actual_columns if column not in expected_columns]
        raise RawDataError(
            f"Unexpected schema for {file_name}. "
            f"Expected {len(expected_columns)} columns, found {len(actual_columns)}. "
            f"Missing: {missing[:5]}; unexpected: {unexpected[:5]}."
        )


def _sha256(path: Path, chunk_size: int = 1024 * 1024) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as source:
        while chunk := source.read(chunk_size):
            digest.update(chunk)
    return digest.hexdigest()


def _count_data_rows(path: Path) -> int:
    with path.open("rb") as source:
        line_count = sum(1 for _ in source)
    return max(line_count - 1, 0)


def inspect_csv(path: Path) -> CsvInspection:
    """Validate one expected M5 CSV and return its technical metadata."""
    if not path.is_file():
        raise RawDataError(f"Required Raw file is missing: {path.name}")
    if path.name not in EXPECTED_COLUMNS:
        raise RawDataError(f"Unsupported Raw file: {path.name}")

    columns = _read_header(path)
    _validate_header(path.name, columns)
    return CsvInspection(
        file_name=path.name,
        size_bytes=path.stat().st_size,
        row_count=_count_data_rows(path),
        column_count=len(columns),
        sha256=_sha256(path),
    )


def inspect_raw_layer(raw_dir: Path) -> list[CsvInspection]:
    """Inspect every required M5 source file in a Raw directory."""
    missing_files = [name for name in REQUIRED_FILES if not (raw_dir / name).is_file()]
    if missing_files:
        raise RawDataError(f"Missing required Raw files: {missing_files}")
    return [inspect_csv(raw_dir / name) for name in REQUIRED_FILES]


def write_manifest(raw_dir: Path, output_path: Path) -> dict[str, object]:
    """Inspect the Raw layer and write a JSON receipt to the Bronze layer."""
    inspections = inspect_raw_layer(raw_dir)
    manifest: dict[str, object] = {
        "manifest_version": 1,
        "generated_at_utc": datetime.now(UTC).isoformat(),
        "source_layer": "raw",
        "files": [asdict(inspection) for inspection in inspections],
    }
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(
        json.dumps(manifest, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    return manifest

