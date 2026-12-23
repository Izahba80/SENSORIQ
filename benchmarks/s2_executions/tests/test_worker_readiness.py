# ruff: noqa: S101
"""Tests for generation-bound readiness emitted by the real worker."""

from __future__ import annotations

import os
import sys
from pathlib import Path
from typing import Any

import pytest
from benchmarks.s2_executions import worker
from benchmarks.s2_executions.readiness import decode_message
from benchmarks.s2_executions.supervisor_identity import worker_unit_name

GENERATION_ID = "a" * 32
WORKER_UUID = "b" * 32
INSTANCE_ID = "c" * 32
SAMPLE_CREDENTIAL = "one-shot-readiness-token"


class FakeConnection:
    def __init__(self) -> None:
        self.closed = False

    def close(self) -> None:
        self.closed = True


def _worker_args(tmp_path: Path, *, token_file: Path) -> list[str]:
    return [
        "--db",
        str(tmp_path / "queue.sqlite"),
        "--worker-id",
        WORKER_UUID,
        "--objects-dir",
        str(tmp_path / "objects"),
        "--scratch-dir",
        str(tmp_path / "scratch"),
        "--stats-out",
        str(tmp_path / "worker.stats.json"),
        "--idle-exit",
        "0.001",
        "--poll-ms",
        "1",
        "--readiness-generation-id",
        GENERATION_ID,
        "--readiness-worker-uuid",
        WORKER_UUID,
        "--readiness-worker-unit",
        worker_unit_name(GENERATION_ID, WORKER_UUID),
        "--readiness-instance-id",
        INSTANCE_ID,
        "--readiness-socket",
        str(tmp_path / "readiness.sock"),
        "--readiness-token-file",
        str(token_file),
    ]


@pytest.mark.skipif(
    not sys.platform.startswith("linux"),
    reason="readiness systemd Linux uniquement",
)
def test_real_worker_sends_v3_before_first_claim_and_consumes_token_file(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    token_dir = tmp_path / "private"
    token_dir.mkdir(mode=0o700)
    token_dir.chmod(0o700)
    token_file = token_dir / "readiness.token"
    token_file.write_text(SAMPLE_CREDENTIAL, encoding="ascii")
    token_file.chmod(0o600)

    connection = FakeConnection()
    monkeypatch.setattr(worker.store, "connect", lambda *_args, **_kwargs: connection)
    ready_sent = False
    claims: list[str] = []
    received_messages: list[Any] = []

    def send_readiness(socket_path: str, payload: bytes) -> None:
        nonlocal ready_sent
        assert socket_path == str(tmp_path / "readiness.sock")
        message = decode_message(
            payload,
            expected_generation_id=GENERATION_ID,
            expected_worker_uuid=WORKER_UUID,
            expected_instance_id=INSTANCE_ID,
            expected_token=SAMPLE_CREDENTIAL,
            expected_worker_unit=worker_unit_name(GENERATION_ID, WORKER_UUID),
        )
        assert message.worker_pid == os.getpid()
        received_messages.append(message)
        ready_sent = True

    def claim(_conn: FakeConnection, worker_id: str) -> None:
        assert ready_sent, "le worker a réclamé une tâche avant readiness v3"
        claims.append(worker_id)
        return None

    monkeypatch.setattr(worker, "send_readiness", send_readiness)
    monkeypatch.setattr(worker.store, "claim", claim)

    result = worker.main(_worker_args(tmp_path, token_file=token_file))

    assert result == 0
    assert ready_sent
    assert received_messages
    assert claims
    assert claims[0] == WORKER_UUID
    assert not token_file.exists()
    assert connection.closed


@pytest.mark.skipif(
    not sys.platform.startswith("linux"),
    reason="readiness systemd Linux uniquement",
)
def test_readiness_token_rejects_group_or_world_readable_file(tmp_path: Path) -> None:
    token_dir = tmp_path / "private"
    token_dir.mkdir(mode=0o700)
    token_dir.chmod(0o700)
    token_file = token_dir / "readiness.token"
    token_file.write_text(SAMPLE_CREDENTIAL, encoding="ascii")
    token_file.chmod(0o644)

    with pytest.raises(RuntimeError, match=r"fichier.*privé"):
        worker._read_and_unlink_readiness_token(str(token_file))


@pytest.mark.skipif(
    not sys.platform.startswith("linux"),
    reason="readiness systemd Linux uniquement",
)
def test_readiness_token_rejects_symlink(tmp_path: Path) -> None:
    token_dir = tmp_path / "private"
    token_dir.mkdir(mode=0o700)
    token_dir.chmod(0o700)
    target = tmp_path / "target.token"
    target.write_text(SAMPLE_CREDENTIAL, encoding="ascii")
    target.chmod(0o600)
    token_link = token_dir / "readiness.token"
    token_link.symlink_to(target)

    with pytest.raises(RuntimeError):
        worker._read_and_unlink_readiness_token(str(token_link))


def test_readiness_configuration_requires_all_fields(tmp_path: Path) -> None:
    args = worker._parse(
        [
            "--db",
            str(tmp_path / "queue.sqlite"),
            "--worker-id",
            WORKER_UUID,
            "--objects-dir",
            str(tmp_path / "objects"),
            "--scratch-dir",
            str(tmp_path / "scratch"),
            "--stats-out",
            str(tmp_path / "stats.json"),
            "--readiness-generation-id",
            GENERATION_ID,
        ]
    )

    with pytest.raises(ValueError, match="six paramètres readiness"):
        worker._validate_readiness_configuration(args)


def test_readiness_configuration_rejects_worker_unit_mismatch(tmp_path: Path) -> None:
    args = worker._parse(
        [
            "--db",
            str(tmp_path / "queue.sqlite"),
            "--worker-id",
            WORKER_UUID,
            "--objects-dir",
            str(tmp_path / "objects"),
            "--scratch-dir",
            str(tmp_path / "scratch"),
            "--stats-out",
            str(tmp_path / "stats.json"),
            "--readiness-generation-id",
            GENERATION_ID,
            "--readiness-worker-uuid",
            WORKER_UUID,
            "--readiness-worker-unit",
            "sensoriq-worker-incorrect.service",
            "--readiness-instance-id",
            INSTANCE_ID,
            "--readiness-socket",
            str(tmp_path / "readiness.sock"),
            "--readiness-token-file",
            str(tmp_path / "token"),
        ]
    )

    with pytest.raises(ValueError, match="ne correspond pas"):
        worker._validate_readiness_configuration(args)
