from supplymind.cli import FORECAST_HORIZON_DAYS, build_status_message, main


def test_status_message_documents_the_forecast_horizon_and_simulation() -> None:
    message = build_status_message()

    assert str(FORECAST_HORIZON_DAYS) in message
    assert "inventory data: simulated" in message


def test_main_prints_the_status_message(capsys) -> None:
    exit_code = main([])

    assert exit_code == 0
    assert capsys.readouterr().out.strip() == build_status_message()

