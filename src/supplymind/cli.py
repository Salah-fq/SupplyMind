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

    download_parser = subparsers.add_parser(
        "download-m5",
        help="download the M5 source files and check their MD5",
    )
    download_parser.add_argument(
        "--source-config", type=Path, default=Path("configs/data_sources.toml")
    )
    download_parser.add_argument("--raw-dir", type=Path, default=Path("data/raw"))

    bronze_parser = subparsers.add_parser(
        "build-bronze",
        help="select the product portfolio and build the Bronze layer",
    )
    bronze_parser.add_argument("--project-config", type=Path, default=Path("configs/project.toml"))
    bronze_parser.add_argument("--raw-dir", type=Path, default=Path("data/raw"))
    bronze_parser.add_argument("--bronze-dir", type=Path, default=Path("data/bronze"))

    silver_parser = subparsers.add_parser(
        "build-silver",
        help="build and check the daily sales table",
    )
    silver_parser.add_argument("--bronze-dir", type=Path, default=Path("data/bronze"))
    silver_parser.add_argument("--silver-dir", type=Path, default=Path("data/silver"))

    baseline_parser = subparsers.add_parser(
        "evaluate-baseline",
        help="evaluate the 28-day reference forecasts on the validation windows",
    )
    baseline_parser.add_argument(
        "--silver-file", type=Path, default=Path("data/silver/daily_sales.parquet")
    )
    baseline_parser.add_argument("--output-dir", type=Path, default=Path("reports/baseline"))

    model_parser = subparsers.add_parser(
        "evaluate-lightgbm",
        help="train LightGBM and compare it with the reference on the validation windows",
    )
    model_parser.add_argument(
        "--silver-file", type=Path, default=Path("data/silver/daily_sales.parquet")
    )
    model_parser.add_argument("--output-dir", type=Path, default=Path("reports/lightgbm"))

    quantile_parser = subparsers.add_parser(
        "evaluate-quantiles",
        help="forecast low, central and high quantiles and measure their reliability",
    )
    quantile_parser.add_argument(
        "--project-config", type=Path, default=Path("configs/project.toml")
    )
    quantile_parser.add_argument(
        "--silver-file", type=Path, default=Path("data/silver/daily_sales.parquet")
    )
    quantile_parser.add_argument("--output-dir", type=Path, default=Path("reports/quantiles"))

    stock_parser = subparsers.add_parser(
        "simulate-stock",
        help="simulate stock and compare reordering policies on the validation period",
    )
    stock_parser.add_argument("--project-config", type=Path, default=Path("configs/project.toml"))
    stock_parser.add_argument(
        "--silver-file", type=Path, default=Path("data/silver/daily_sales.parquet")
    )
    stock_parser.add_argument("--output-dir", type=Path, default=Path("reports/inventory"))

    allocation_parser = subparsers.add_parser(
        "optimise-budget",
        help="compare two ways of sharing a tight budget between products",
    )
    allocation_parser.add_argument(
        "--project-config", type=Path, default=Path("configs/project.toml")
    )
    allocation_parser.add_argument(
        "--silver-file", type=Path, default=Path("data/silver/daily_sales.parquet")
    )
    allocation_parser.add_argument("--output-dir", type=Path, default=Path("reports/allocation"))

    final_parser = subparsers.add_parser(
        "run-final-test",
        help="evaluate the frozen choices once on the last 28 days",
    )
    final_parser.add_argument("--test-config", type=Path, default=Path("configs/final_test.toml"))
    final_parser.add_argument("--project-config", type=Path, default=Path("configs/project.toml"))
    final_parser.add_argument(
        "--silver-file", type=Path, default=Path("data/silver/daily_sales.parquet")
    )
    final_parser.add_argument("--output-dir", type=Path, default=Path("reports/final_test"))

    second_parser = subparsers.add_parser(
        "run-second-test",
        help="evaluate the rule for paused products once on 28 new days",
    )
    second_parser.add_argument("--test-config", type=Path, default=Path("configs/second_test.toml"))
    second_parser.add_argument("--project-config", type=Path, default=Path("configs/project.toml"))
    second_parser.add_argument("--bronze-dir", type=Path, default=Path("data/bronze"))
    second_parser.add_argument("--raw-dir", type=Path, default=Path("data/raw"))
    second_parser.add_argument("--output-dir", type=Path, default=Path("reports/second_test"))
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

    if args.command == "download-m5":
        from supplymind.ingestion.m5 import download_m5_sources

        files = download_m5_sources(args.source_config, args.raw_dir)
        print(f"M5 sources ready: {len(files)} files verified")
        return 0

    if args.command == "build-bronze":
        from supplymind.ingestion.m5 import build_bronze_layer

        try:
            manifest = build_bronze_layer(args.project_config, args.raw_dir, args.bronze_dir)
        except RawDataError as error:
            print(f"Bronze build failed: {error}")
            return 1
        print(f"Bronze layer built: {manifest['scope']['selected_product_count']} products")
        return 0

    if args.command == "build-silver":
        from supplymind.transformation.silver import SilverDataError, build_silver_layer

        try:
            report = build_silver_layer(args.bronze_dir, args.silver_dir)
        except SilverDataError as error:
            print(f"Silver build failed: {error}")
            return 1
        print(f"Silver layer built: {report['rows']} rows, {report['products']} products")
        return 0

    if args.command == "evaluate-baseline":
        from supplymind.forecasting.baseline import run_baseline

        if not args.silver_file.is_file():
            print(f"Silver table not found: {args.silver_file}. Run build-silver first.")
            return 1
        report = run_baseline(args.silver_file, args.output_dir)
        method = report["selected_method"]
        scores = report["validation"][method]
        print(f"Reference forecast: {method}")
        print(
            f"Validation MAE {scores['mae']:.2f} | WMAPE {scores['wmape']:.1%} | "
            f"bias {scores['bias']:+.1%}"
        )
        return 0

    if args.command == "evaluate-lightgbm":
        from supplymind.forecasting.lightgbm_model import run_lightgbm

        if not args.silver_file.is_file():
            print(f"Silver table not found: {args.silver_file}. Run build-silver first.")
            return 1
        report = run_lightgbm(args.silver_file, args.output_dir)
        model, reference = report["validation"]["lightgbm"], report["validation"]["reference"]
        low, high = report["mae_gain"]["ci95"]
        print(f"LightGBM objective: {report['selected_objective']}")
        print(f"Validation MAE {model['mae']:.2f} | reference {reference['mae']:.2f}")
        print(f"MAE gain {report['mae_gain']['mean']:+.2f} (95% CI {low:+.2f} to {high:+.2f})")
        return 0

    if args.command == "evaluate-quantiles":
        from supplymind.forecasting.quantiles import run_quantiles

        if not args.silver_file.is_file():
            print(f"Silver table not found: {args.silver_file}. Run build-silver first.")
            return 1
        report = run_quantiles(args.project_config, args.silver_file, args.output_dir)
        scores = report["validation"]["lightgbm"]
        print(
            f"Sales at or below the high bound: {scores['at_or_below_high']:.1%} | "
            f"below the low bound: {scores['below_low']:.1%}"
        )
        print(f"Interval coverage {scores['coverage']:.1%} | width {scores['width']:.2f}")
        return 0

    if args.command == "simulate-stock":
        from supplymind.inventory.simulation import run_simulation

        if not args.silver_file.is_file():
            print(f"Silver table not found: {args.silver_file}. Run build-silver first.")
            return 1
        report = run_simulation(args.project_config, args.silver_file, args.output_dir)
        print(f"Simulated stock, target fill rate {report['assumptions']['target_fill_rate']:.0%}")
        for policy, scores in report["validation"].items():
            print(
                f"{policy}: fill rate {scores['fill_rate']:.1%} | "
                f"average stock value {scores['average_stock_value']:.0f} | "
                f"holding and stockout cost {scores['total_cost']:.0f}"
            )
        return 0

    if args.command == "optimise-budget":
        from supplymind.inventory.allocation import run_allocation

        if not args.silver_file.is_file():
            print(f"Silver table not found: {args.silver_file}. Run build-silver first.")
            return 1
        report = run_allocation(args.project_config, args.silver_file, args.output_dir)
        factor = report["main_budget_factor"]
        print(f"Weekly budget: {factor} times recent mean sales, simulated costs")
        for name, scores in report["budgets"][str(factor)].items():
            if name.endswith("/gain"):
                low, high = scores["validation"]["ci95"]
                change = scores["validation"]["change"]
                print(f"{name}: cost {change:+.1%} (95% CI {low:+.1%} to {high:+.1%})")
            else:
                scores = scores["validation"]
                print(
                    f"{name}: fill rate {scores['fill_rate']:.1%} | cost {scores['total_cost']:.0f}"
                )
        return 0

    if args.command == "run-final-test":
        from supplymind.final_test import FinalTestError, run_final_test

        if not args.silver_file.is_file():
            print(f"Silver table not found: {args.silver_file}. Run build-silver first.")
            return 1
        try:
            report = run_final_test(
                args.test_config, args.project_config, args.silver_file, args.output_dir
            )
        except FinalTestError as error:
            print(f"Final test not run: {error}")
            return 1
        forecasts = report["forecasts"]
        model, reference = forecasts["central"]["lightgbm"], forecasts["central"]["reference"]
        bounds = forecasts["quantiles"]["lightgbm"]
        print(f"Final test, days {report['days'][0]} to {report['days'][1]}")
        print(f"MAE {model['mae']:.2f} | reference {reference['mae']:.2f}")
        print(f"Sales at or below the high bound: {bounds['at_or_below_high']:.1%}")
        return 0

    if args.command == "run-second-test":
        from supplymind.final_test import FinalTestError
        from supplymind.second_test import run_second_test
        from supplymind.transformation.silver import SilverDataError

        try:
            report = run_second_test(
                args.test_config,
                args.project_config,
                args.bronze_dir,
                args.raw_dir,
                args.output_dir,
            )
        except (FinalTestError, SilverDataError, FileNotFoundError) as error:
            print(f"Second test not run: {error}")
            return 1
        print(f"Second test, days {report['days'][0]} to {report['days'][1]}")
        for name, scores in report["central"].items():
            print(f"{name}: MAE {scores['mae']:.2f} | bias {scores['bias']:+.1%}")
        return 0

    print(build_status_message())
    return 0
