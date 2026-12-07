"""Tests de génération des identifiants applicatifs."""

from sensoriq.application.identifiers import new_id


def test_new_id_is_uuid_version_seven() -> None:
    assert new_id().version == 7
