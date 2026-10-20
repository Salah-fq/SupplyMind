"""Minimal command-line health check for the project foundation."""

PROJECT_NAME = "SupplyMind"
FORECAST_HORIZON_DAYS = 28


def build_status_message() -> str:
    """Return a concise description proving that the package can be imported."""
    return (
        f"{PROJECT_NAME} is ready | "
        f"forecast horizon: {FORECAST_HORIZON_DAYS} days | "
        "inventory data: simulated"
    )


def main() -> int:
    """Print the project health-check message."""
    print(build_status_message())
    return 0

