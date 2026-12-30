# ruff: noqa: S101  (assert est l'idiome des tests pytest)
"""Protection des résultats : scratch par tentative, promotion atomique, pointeur gardé (§6.1)."""

import hashlib
import json
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path
from threading import Barrier

import pytest
from benchmarks.s2_executions import objects, store
from benchmarks.s2_executions.scenarios import Run, Sizing, zombie_fencing

SMALL = Sizing("test", 40, 2, ("NORMAL",), 0.25, 1.0, 0.2, 1, 0.5, 100, 200, (100,), 300, 1)


def _simulate_unsafe_takeover_for_fencing_test(conn, job: str) -> None:
    """Simule un takeover interdit en production pour tester uniquement le fencing."""
    cur = conn.execute(
        "UPDATE execution SET state='queued', worker_id=NULL, heartbeat_at=NULL,"
        " started_at=NULL, result_sha256=NULL, error=?"
        " WHERE id=? AND state='running'",
        (json.dumps({"code": "orphaned", "requeued": True, "test_only": True}), job),
    )
    assert cur.rowcount == 1


def test_scratch_dirs_are_isolated_per_attempt(tmp_path: Path) -> None:
    first = objects.scratch_dir(tmp_path, "job", 1)
    second = objects.scratch_dir(tmp_path, "job", 2)
    assert first != second
    assert first not in second.parents
    assert second not in first.parents


@pytest.mark.parametrize(
    "digest",
    [
        "",
        "../outside",
        "../" + "a" * 61,
        "../../" + "a" * 58,
        "/" + "a" * 63,
        "g" * 64,
        "A" * 64,
        "0" * 63,
        "0" * 65,
    ],
)
def test_object_path_rejects_invalid_sha256_digest(tmp_path: Path, digest: str) -> None:
    with pytest.raises(ValueError, match="SHA-256"):
        objects.object_path(tmp_path / "objects", digest)


def test_promote_is_atomic_and_content_addressed(tmp_path: Path) -> None:
    source = tmp_path / "result.json"
    source.write_bytes(b'{"a": 1}')
    sha = objects.promote_file(tmp_path / "objects", source)
    assert sha == hashlib.sha256(b'{"a": 1}').hexdigest()
    assert not source.exists()  # publié sous son nom adressé par contenu
    assert objects.object_path(tmp_path / "objects", sha).read_bytes() == b'{"a": 1}'


def test_promote_never_overwrites_an_existing_object(tmp_path: Path) -> None:
    objects_dir = tmp_path / "objects"
    first = tmp_path / "a.json"
    first.write_bytes(b"same")
    sha = objects.promote_file(objects_dir, first)
    before = objects.object_path(objects_dir, sha).stat().st_mtime_ns

    second = tmp_path / "b.json"
    second.write_bytes(b"same")  # même contenu, autre tentative
    assert objects.promote_file(objects_dir, second) == sha
    assert not second.exists()
    assert objects.object_path(objects_dir, sha).stat().st_mtime_ns == before
    assert objects.count_objects(objects_dir) == 1


def test_concurrent_promotions_of_same_content_do_not_overwrite(
    tmp_path: Path, monkeypatch
) -> None:
    objects_dir = tmp_path / "objects"
    sources = [tmp_path / "first.json", tmp_path / "second.json"]
    for source in sources:
        source.write_bytes(b"identical payload")

    real_link = objects.os.link
    barrier = Barrier(2)

    def synchronized_link(source: Path, destination: Path) -> None:
        barrier.wait(timeout=5)
        real_link(source, destination)

    monkeypatch.setattr(objects.os, "link", synchronized_link)
    with ThreadPoolExecutor(max_workers=2) as executor:
        futures = [executor.submit(objects.promote_file, objects_dir, source) for source in sources]
        digests = [future.result(timeout=10) for future in futures]

    assert digests[0] == digests[1]
    assert all(not source.exists() for source in sources)
    destination = objects.object_path(objects_dir, digests[0])
    assert destination.read_bytes() == b"identical payload"
    assert objects.count_objects(objects_dir) == 1


def test_promote_rejects_corrupt_existing_content_addressed_object(tmp_path: Path) -> None:
    objects_dir = tmp_path / "objects"
    source = tmp_path / "valid.json"
    source.write_bytes(b"expected payload")
    digest = hashlib.sha256(b"expected payload").hexdigest()
    destination = objects.object_path(objects_dir, digest)
    destination.parent.mkdir(parents=True)
    destination.write_bytes(b"corrupt payload")

    with pytest.raises(RuntimeError, match="Objet existant invalide"):
        objects.promote_file(objects_dir, source)

    assert source.read_bytes() == b"expected payload"
    assert destination.read_bytes() == b"corrupt payload"


def test_old_attempt_cannot_replace_the_result_of_a_newer_attempt(tmp_path: Path) -> None:
    """Exigence de revue : la tentative 1 reprend après le résultat de la tentative 2."""
    db = tmp_path / "queue.db"
    objects_dir = tmp_path / "objects"
    scratch_root = tmp_path / "scratch"
    store.init_db(db)
    with closing(store.connect(db)) as conn:
        job = store.enqueue(conn, "t")
        first = store.claim(conn, "w1", now=100.0)  # tentative 1 : le futur zombie
        assert first is not None
        scratch1 = objects.scratch_dir(scratch_root, job, first.attempt)
        scratch1.mkdir(parents=True)
        (scratch1 / "result.json").write_text('{"attempt": 1}')

        _simulate_unsafe_takeover_for_fencing_test(conn, job)
        second = store.claim(conn, "w2", now=201.0)  # tentative 2
        assert second is not None
        scratch2 = objects.scratch_dir(scratch_root, job, second.attempt)
        scratch2.mkdir(parents=True)
        (scratch2 / "result.json").write_text('{"attempt": 2}')
        assert scratch1 != scratch2  # aucun fichier partagé entre tentatives

        sha2 = objects.promote_file(objects_dir, scratch2 / "result.json")
        assert store.finish(conn, job, "w2", second.attempt, "succeeded", result_sha256=sha2)

        # La tentative 1 se réveille. PIRE CAS : elle promeut son fichier sans contrôle préalable.
        sha1 = objects.promote_file(objects_dir, scratch1 / "result.json")
        accepted = store.finish(conn, job, "w1", first.attempt, "succeeded", result_sha256=sha1)

        assert accepted is False  # l'instruction gardée refuse
        row = store.get(conn, job)
        assert row["state"] == "succeeded"
        assert row["worker_id"] == "w2"
        assert row["result_sha256"] == sha2  # le pointeur n'a pas bougé
        assert objects.read_json(objects_dir, sha2) == {"attempt": 2}  # résultat 2 intact
        assert sha1 != sha2  # l'objet de la tentative 1 existe mais n'est référencé par personne


def test_zombie_with_real_processes_cannot_replace_the_result(tmp_path: Path) -> None:
    """Même séquence avec de vrais processus : tentative 1 endormie, tentative 2 publie, réveil."""
    out = zombie_fencing(Run(tmp_path, SMALL))
    assert out["takeover_simulated_for_fencing_only"] is True
    assert out["zombie_was_asleep_when_attempt2_finished"] is True
    assert out["zombie_outcomes"] == {"lost_ownership": 1}
    assert out["final_state"] == "succeeded"
    assert out["claim_count"] == 2
    assert out["finished_by"] == "w-z2"
    assert out["result_of_attempt2"] == {"attempt": 2}
    assert out["final_result"] == {"attempt": 2}
    assert out["result_intact"] is True
    assert out["objects_in_store"] == 1  # le zombie n'a rien publié
    assert out["scratch_files_left"] == 0
