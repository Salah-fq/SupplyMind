"""Command-line entry points for SupplyMind."""

import argparse
from collections.abc import Sequence
from pathlib import Path

from supplymind.ingestion.raw_inspection import RawDataError, write_manifest

PROJECT_NAME = "SupplyMind"
FORECAST_HORIZON_DAYS = 28


def build_status_message() -> str:
    """Return a concise description proving that the package can be imported."""
    return (
        f"{PROJECT_NAME} is ready | "
        f"forecast horizon: {FORECAST_HORIZON_DAYS} days | "
        "inventory data: simulated"
    )


def build_parser() -> argparse.ArgumentParser:
    """Create the small command-line interface used by the current project phase."""
    parser = argparse.ArgumentParser(prog="supplymind")
    subparsers = parser.add_subparsers(dest="command")

    inspect_parser = subparsers.add_parser(
        "inspect-raw",
        help="validate M5 source files and write a Bronze manifest",
    )
    inspect_parser.add_argument("--raw-dir", type=Path, default=Path("data/raw"))
    inspect_parser.add_argument(
        "--output",
        type=Path,
        default=Path("data/bronze/ingestion_manifest.json"),
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """Run the requested command, or print the project health check by default."""
    args = build_parser().parse_args(argv)
    if args.command == "inspect-raw":
        try:
            manifest = write_manifest(args.raw_dir, args.output)
        except RawDataError as error:
            print(f"Raw inspection failed: {error}")
            return 1
        print(f"Raw inspection passed: {len(manifest['files'])} files validated")
        print(f"Manifest written to: {args.output}")
        return 0

    print(build_status_message())
    return 0

