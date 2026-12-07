"""Les contrats d'architecture (ADR-001) sont aussi vérifiés par pytest.

Même vérification que ``just arch`` : un import interdit entre sous-paquets fait échouer
les tests, localement comme en intégration continue.
"""

from pathlib import Path

from importlinter.cli import lint_imports

PYPROJECT = Path(__file__).resolve().parents[2] / "pyproject.toml"


def test_import_contracts_are_kept() -> None:
    assert lint_imports(config_filename=str(PYPROJECT), no_cache=True, no_logo=True) == 0
