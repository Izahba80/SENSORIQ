"""Tests de la ligne de commande."""

import json
from pathlib import Path

import pytest

import sensoriq
from sensoriq.cli.main import main


def test_version_flag_prints_version(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as excinfo:
        main(["--version"])
    assert excinfo.value.code == 0
    assert capsys.readouterr().out.strip() == f"sensoriq {sensoriq.__version__}"


def test_without_arguments_prints_help(capsys: pytest.CaptureFixture[str]) -> None:
    assert main([]) == 0
    assert "usage: sensoriq" in capsys.readouterr().out


def test_info_json_reports_resolved_settings_and_sources(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    config_path = tmp_path / "absent.toml"
    monkeypatch.setattr(
        "sensoriq.adapters.settings_loader.default_config_path",
        lambda: config_path,
    )

    assert main(["info", "--json", "--data-root", str(config_path.parent)]) == 0

    result = json.loads(capsys.readouterr().out)
    assert result["version"] == sensoriq.__version__
    assert result["data_root"] == str(config_path.parent)
    assert result["settings"]["data_root"]["source"] == "ligne de commande"
    assert result["settings"]["log_level"] == {
        "value": "INFO",
        "source": "défaut",
    }


def test_info_text_output_includes_settings_and_sources(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setattr(
        "sensoriq.adapters.settings_loader.default_config_path",
        lambda: tmp_path / "absent.toml",
    )

    assert main(["info"]) == 0

    output = capsys.readouterr().out
    assert "Dossier de données :" in output
    assert "log_level : INFO (source : défaut)" in output


def test_invalid_info_option_returns_code_two_with_stable_error(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setattr(
        "sensoriq.adapters.settings_loader.default_config_path",
        lambda: tmp_path / "absent.toml",
    )

    assert main(["info", "--log-level", "TRACE"]) == 2

    error = json.loads(capsys.readouterr().err)
    assert error["code"] == "settings.invalid_value"
