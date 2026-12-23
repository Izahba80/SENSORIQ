"""Tests for durable Supervisor generation state."""

import os
import sqlite3
import stat
from pathlib import Path

import pytest

from sensoriq.execution.generation_state import (
    GenerationStateError,
    GenerationStateStore,
)

GENERATION_A = "a" * 32
GENERATION_B = "b" * 32


def _reserve(store: GenerationStateStore, generation_id: str = GENERATION_A) -> None:
    store.reserve_start(
        generation_id,
        runtime_dir="/run/user/1000",
        database_path="/home/user/data/execution.db",
        workdir="/home/user/data/execution",
    )


def test_state_store_persists_generation_across_instances(tmp_path: Path) -> None:
    path = tmp_path / "private" / "supervisor.sqlite3"
    first = GenerationStateStore(path)
    _reserve(first)

    reopened = GenerationStateStore(path)
    record = reopened.get()

    assert record is not None
    assert record.generation_id == GENERATION_A
    assert record.phase == "starting"
    assert record.runtime_dir == str(Path("/run/user/1000").absolute())
    assert record.database_path == str(Path("/home/user/data/execution.db").absolute())
    assert record.workdir == str(Path("/home/user/data/execution").absolute())


def test_start_reservation_is_serialized_and_refuses_second_generation(
    tmp_path: Path,
) -> None:
    path = tmp_path / "state" / "supervisor.sqlite3"
    first = GenerationStateStore(path)
    second = GenerationStateStore(path)

    _reserve(first)
    with pytest.raises(GenerationStateError, match="une génération existe déjà"):
        _reserve(second, GENERATION_B)

    record = first.get()
    assert record is not None
    assert record.generation_id == GENERATION_A


def test_stopped_generation_can_be_replaced_by_a_new_generation(tmp_path: Path) -> None:
    store = GenerationStateStore(tmp_path / "state" / "supervisor.sqlite3")
    _reserve(store)
    store.mark_running(
        GENERATION_A,
        main_pid=os.getpid(),
        control_group="/user.slice/sensoriq-supervisor-a.service",
    )
    store.mark_stopping(GENERATION_A)
    store.mark_stopped(GENERATION_A)

    _reserve(store, GENERATION_B)

    record = store.get()
    assert record is not None
    assert record.generation_id == GENERATION_B
    assert record.phase == "starting"
    assert record.main_pid is None
    assert record.control_group is None


def test_phase_transitions_reject_running_after_stop(tmp_path: Path) -> None:
    store = GenerationStateStore(tmp_path / "state" / "supervisor.sqlite3")
    _reserve(store)
    store.mark_stopped(GENERATION_A)

    with pytest.raises(GenerationStateError, match="transition interdite"):
        store.mark_running(
            GENERATION_A,
            main_pid=os.getpid(),
            control_group="/user.slice/sensoriq-supervisor-a.service",
        )


@pytest.mark.skipif(os.name != "posix", reason="permissions POSIX")
def test_state_database_and_directory_are_private(tmp_path: Path) -> None:
    path = tmp_path / "state" / "supervisor.sqlite3"
    GenerationStateStore(path)

    assert stat.S_IMODE(path.parent.stat().st_mode) == 0o700
    assert stat.S_IMODE(path.stat().st_mode) == 0o600


@pytest.mark.skipif(os.name != "posix", reason="symlink semantics POSIX")
def test_state_store_refuses_database_symlink(tmp_path: Path) -> None:
    target = tmp_path / "target.sqlite3"
    target.write_bytes(b"not a database")
    link = tmp_path / "state" / "supervisor.sqlite3"
    link.parent.mkdir()
    link.symlink_to(target)

    with pytest.raises(GenerationStateError, match="fichier régulier"):
        GenerationStateStore(link)



def test_state_store_rejects_running_record_without_owner_identity(tmp_path: Path) -> None:
    path = tmp_path / "state" / "supervisor.sqlite3"
    store = GenerationStateStore(path)
    _reserve(store)

    connection = sqlite3.connect(path)
    try:
        connection.execute(
            "UPDATE supervisor_generation SET phase = 'running' WHERE singleton = 1"
        )
        connection.commit()
    finally:
        connection.close()

    with pytest.raises(GenerationStateError, match="identité persistée"):
        store.get()
