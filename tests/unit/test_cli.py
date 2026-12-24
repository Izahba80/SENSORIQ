"""Tests de la ligne de commande."""

import asyncio
import json
from pathlib import Path
from types import SimpleNamespace
from uuid import UUID

import pytest
import uvicorn
from alembic.config import Config
from fastapi import FastAPI

import sensoriq
from sensoriq.cli.main import _serve_until_stopped, main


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


def test_serve_migrates_metadata_and_binds_only_to_loopback(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    config_path = tmp_path / "absent.toml"
    monkeypatch.setattr(
        "sensoriq.adapters.settings_loader.default_config_path",
        lambda: config_path,
    )
    monkeypatch.setattr("sensoriq.cli.main.configure_logging", lambda *_args: None)
    migration_configs: list[Config] = []
    running_apps: list[FastAPI] = []
    bootstrap_urls: list[str | None] = []
    server_options: list[dict[str, object]] = []

    def fake_upgrade(config: Config, revision: str) -> None:
        assert revision == "head"
        migration_configs.append(config)

    def fake_run(app: FastAPI, bootstrap_url: str | None, **options: object) -> None:
        running_apps.append(app)
        bootstrap_urls.append(bootstrap_url)
        server_options.append(options)

    monkeypatch.setattr("sensoriq.cli.main.command.upgrade", fake_upgrade)
    monkeypatch.setattr("sensoriq.cli.main._run_server", fake_run)
    monkeypatch.setattr(
        "sensoriq.cli.main._ensure_local_owner",
        lambda _store: SimpleNamespace(id=UUID("00000000-0000-7000-8000-000000000001")),
    )

    assert main(["serve", "--data-root", str(tmp_path / "data")]) == 0

    assert str(migration_configs[0].attributes["database_url"]).endswith("meta.db")
    assert running_apps[0].openapi_url == "/openapi.json"
    expected_bootstrap_url = (
        f"http://127.0.0.1:8000/#launch={running_apps[0].state.launch_token}"
        if running_apps[0].state.web_available
        else None
    )
    assert bootstrap_urls[0] == expected_bootstrap_url
    assert server_options[0] == {
        "host": "127.0.0.1",
        "port": 8000,
    }


def test_serve_opens_browser_after_server_startup(monkeypatch: pytest.MonkeyPatch) -> None:
    server = uvicorn.Server(uvicorn.Config(FastAPI(), host="127.0.0.1", port=0))
    opened_urls: list[str] = []

    async def fake_serve() -> None:
        server.started = True
        while not server.should_exit:
            await asyncio.sleep(0.001)

    def fake_open(url: str) -> bool:
        assert server.started
        opened_urls.append(url)
        server.should_exit = True
        return True

    monkeypatch.setattr(server, "serve", fake_serve)
    monkeypatch.setattr("sensoriq.cli.main.webbrowser.open", fake_open)
    bootstrap_url = "http://127.0.0.1:8000/#launch=token-for-test"

    result = asyncio.run(_serve_until_stopped(server, bootstrap_url))

    assert result is None
    assert opened_urls == [bootstrap_url]


def test_supervisor_cli_persists_reconnects_and_stops_generation(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    import sensoriq.cli.main as cli_main
    from sensoriq.execution.generation_state import GenerationStateStore

    generation_id = "a" * 32
    state_path = tmp_path / "state" / "supervisor.sqlite3"
    config_path = tmp_path / "absent.toml"
    runtime_dir = tmp_path / "runtime"
    runtime_dir.mkdir(mode=0o700)
    runtime_dir.chmod(0o700)
    monkeypatch.setattr("sys.platform", "linux")
    monkeypatch.setattr(
        "sensoriq.adapters.settings_loader.default_config_path",
        lambda: config_path,
    )
    monkeypatch.setattr(cli_main, "default_generation_state_path", lambda: state_path)
    monkeypatch.setattr(cli_main, "new_generation_id", lambda: generation_id)

    active: dict[str, object] = {"generation_id": None, "stopped": False}

    class FakeHandle:
        def __init__(self) -> None:
            self.generation_id = generation_id
            self.unit_name = f"sensoriq-supervisor-{generation_id}.service"
            self.identity = SimpleNamespace(
                main_pid=12345,
                control_group=f"/user.slice/sensoriq-supervisor-{generation_id}.service",
            )

        def call(self, operation: str) -> SimpleNamespace:
            assert operation == "status"
            return SimpleNamespace(
                error=None,
                result={"generation_id": generation_id, "worker_count": 0},
            )

        def stop(self) -> None:
            active["stopped"] = True

    class FakeLauncher:
        def validate_start_options(self, **_options: object) -> Path:
            return runtime_dir_expected

        def start(self, **kwargs: object) -> FakeHandle:
            assert kwargs["generation_id"] == generation_id
            active["generation_id"] = generation_id
            active["stopped"] = False
            return FakeHandle()

        def connect(self, selected_generation: str, *, runtime_dir: str | Path) -> FakeHandle:
            assert Path(runtime_dir) == runtime_dir_expected
            if active["generation_id"] != selected_generation or active["stopped"]:
                raise RuntimeError("generation absente")
            return FakeHandle()

    runtime_dir_expected = runtime_dir
    monkeypatch.setattr(cli_main, "SystemdSupervisorLauncher", FakeLauncher)

    assert (
        cli_main.main(
            [
                "supervisor",
                "start",
                "--data-root",
                str(tmp_path / "data"),
                "--runtime-dir",
                str(runtime_dir),
                "--json",
            ]
        )
        == 0
    )
    started = json.loads(capsys.readouterr().out)
    assert started["phase"] == "running"
    assert started["generation_id"] == generation_id

    record = GenerationStateStore(state_path).get()
    assert record is not None
    assert record.phase == "running"

    # A fresh CLI invocation reconnects from persisted state without XDG_RUNTIME_DIR.
    monkeypatch.delenv("XDG_RUNTIME_DIR", raising=False)
    assert cli_main.main(["supervisor", "start", "--json"]) == 0
    reattached = json.loads(capsys.readouterr().out)
    assert reattached["already_running"] is True
    assert reattached["generation_id"] == generation_id

    assert cli_main.main(["supervisor", "status", "--json"]) == 0
    status = json.loads(capsys.readouterr().out)
    assert status["reachable"] is True
    assert status["supervisor"]["worker_count"] == 0

    assert cli_main.main(["supervisor", "stop", "--json"]) == 0
    stopped = json.loads(capsys.readouterr().out)
    assert stopped["phase"] == "stopped"
    assert stopped["stop_method"] == "authenticated_rpc"
    final_record = GenerationStateStore(state_path).get()
    assert final_record is not None
    assert final_record.phase == "stopped"
    assert active["stopped"] is True


def test_supervisor_status_refuses_persisted_owner_identity_change(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    import sensoriq.cli.main as cli_main
    from sensoriq.execution.generation_state import GenerationStateStore

    generation_id = "a" * 32
    state_path = tmp_path / "state" / "supervisor.sqlite3"
    runtime_dir = tmp_path / "runtime"
    runtime_dir.mkdir(mode=0o700)
    runtime_dir.chmod(0o700)
    monkeypatch.setattr("sys.platform", "linux")
    monkeypatch.setattr(cli_main, "default_generation_state_path", lambda: state_path)

    store = GenerationStateStore(state_path)
    store.reserve_start(
        generation_id,
        runtime_dir=runtime_dir,
        database_path=tmp_path / "execution.db",
        workdir=tmp_path / "execution",
    )
    expected_group = f"/user.slice/sensoriq-supervisor-{generation_id}.service"
    store.mark_running(generation_id, main_pid=12345, control_group=expected_group)

    class FakeLauncher:
        def connect(self, _generation_id: str, *, runtime_dir: str | Path) -> object:
            assert Path(runtime_dir) == runtime_dir_expected
            return SimpleNamespace(
                identity=SimpleNamespace(main_pid=54321, control_group=expected_group)
            )

    runtime_dir_expected = runtime_dir
    monkeypatch.setattr(cli_main, "SystemdSupervisorLauncher", FakeLauncher)

    assert cli_main.main(["supervisor", "status", "--json"]) == 2
    error = json.loads(capsys.readouterr().out)
    assert error["code"] == "execution.supervisor_status_unavailable"
    unchanged = GenerationStateStore(state_path).get()
    assert unchanged is not None
    assert unchanged.main_pid == 12345
    assert unchanged.control_group == expected_group


def test_supervisor_start_validates_before_reserving_generation(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    import sensoriq.cli.main as cli_main
    from sensoriq.execution.generation_state import GenerationStateStore

    state_path = tmp_path / "state" / "supervisor.sqlite3"
    runtime_dir = tmp_path / "runtime"
    runtime_dir.mkdir(mode=0o700)
    runtime_dir.chmod(0o700)
    monkeypatch.setattr("sys.platform", "linux")
    monkeypatch.setattr(cli_main, "default_generation_state_path", lambda: state_path)
    monkeypatch.setattr(
        "sensoriq.adapters.settings_loader.default_config_path",
        lambda: tmp_path / "no-config.toml",
    )

    class RejectingLauncher:
        def validate_start_options(self, **_options: object) -> Path:
            raise ValueError("sample_ms invalide")

    monkeypatch.setattr(cli_main, "SystemdSupervisorLauncher", RejectingLauncher)

    assert cli_main.main(["supervisor", "start", "--runtime-dir", str(runtime_dir), "--json"]) == 2
    error = json.loads(capsys.readouterr().out)
    assert error["code"] == "execution.supervisor_start_failed"
    assert GenerationStateStore(state_path).get() is None


def _seed_unreachable_supervisor_generation(tmp_path: Path) -> tuple[Path, str, str, Path]:
    from sensoriq.execution.generation_state import GenerationStateStore

    generation_id = "a" * 32
    runtime_dir = tmp_path / "runtime"
    runtime_dir.mkdir(mode=0o700)
    state_path = tmp_path / "state" / "supervisor.sqlite3"
    store = GenerationStateStore(state_path)
    control_group = f"/user.slice/sensoriq-supervisor-{generation_id}.service"
    store.reserve_start(
        generation_id,
        runtime_dir=runtime_dir,
        database_path=tmp_path / "execution.sqlite",
        workdir=tmp_path / "work",
    )
    store.mark_running(generation_id, main_pid=12345, control_group=control_group)
    return state_path, generation_id, control_group, runtime_dir


def test_supervisor_status_after_daemon_crash_preserves_unresolved_state(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    import sensoriq.cli.main as cli_main

    monkeypatch.setattr("sys.platform", "linux")
    from sensoriq.execution.generation_state import GenerationStateStore

    state_path, generation_id, control_group, _runtime_dir = (
        _seed_unreachable_supervisor_generation(tmp_path)
    )
    monkeypatch.setattr(cli_main, "default_generation_state_path", lambda: state_path)

    class CrashedLauncher:
        def connect(self, *_args: object, **_kwargs: object) -> object:
            raise RuntimeError("daemon process disappeared")

    monkeypatch.setattr(cli_main, "SystemdSupervisorLauncher", CrashedLauncher)

    assert cli_main.main(["supervisor", "status", "--json"]) == 2
    payload = json.loads(capsys.readouterr().out)
    assert payload["code"] == "execution.supervisor_status_unavailable"

    record = GenerationStateStore(state_path).get()
    assert record is not None
    assert record.generation_id == generation_id
    assert record.phase == "running"
    assert record.main_pid == 12345
    assert record.control_group == control_group


def test_supervisor_start_after_daemon_crash_refuses_replacement_generation(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    import sensoriq.cli.main as cli_main

    monkeypatch.setattr("sys.platform", "linux")
    from sensoriq.execution.generation_state import GenerationStateStore

    state_path, generation_id, control_group, _runtime_dir = (
        _seed_unreachable_supervisor_generation(tmp_path)
    )
    monkeypatch.setattr(cli_main, "default_generation_state_path", lambda: state_path)

    class CrashedLauncher:
        start_calls = 0

        def connect(self, *_args: object, **_kwargs: object) -> object:
            raise RuntimeError("daemon process disappeared")

        def start(self, **_kwargs: object) -> object:
            self.start_calls += 1
            raise AssertionError("unresolved generation must not be replaced")

    launcher = CrashedLauncher()
    monkeypatch.setattr(cli_main, "SystemdSupervisorLauncher", lambda: launcher)

    assert cli_main.main(["supervisor", "start", "--json"]) == 2
    payload = json.loads(capsys.readouterr().out)
    assert payload["code"] == "execution.generation_unresolved"
    assert launcher.start_calls == 0

    record = GenerationStateStore(state_path).get()
    assert record is not None
    assert record.generation_id == generation_id
    assert record.phase == "running"
    assert record.control_group == control_group


def test_supervisor_stop_after_daemon_crash_uses_verified_systemd_fallback(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    import sensoriq.cli.main as cli_main

    monkeypatch.setattr("sys.platform", "linux")
    from sensoriq.execution.generation_state import GenerationStateStore

    state_path, generation_id, control_group, _runtime_dir = (
        _seed_unreachable_supervisor_generation(tmp_path)
    )
    monkeypatch.setattr(cli_main, "default_generation_state_path", lambda: state_path)

    class CrashedLauncher:
        stopped_generation: tuple[str, str | None] | None = None

        def connect(self, *_args: object, **_kwargs: object) -> object:
            raise RuntimeError("daemon process disappeared")

        def stop_generation(
            self,
            selected_generation: str,
            *,
            expected_control_group: str | None = None,
        ) -> None:
            self.stopped_generation = (selected_generation, expected_control_group)

    launcher = CrashedLauncher()
    monkeypatch.setattr(cli_main, "SystemdSupervisorLauncher", lambda: launcher)

    assert cli_main.main(["supervisor", "stop", "--json"]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["phase"] == "stopped"
    assert payload["stop_method"] == "systemd_verified_fallback"
    assert payload["cgroup_empty_confirmed"] is True
    assert launcher.stopped_generation == (generation_id, control_group)

    record = GenerationStateStore(state_path).get()
    assert record is not None
    assert record.generation_id == generation_id
    assert record.phase == "stopped"
