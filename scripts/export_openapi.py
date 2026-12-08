"""Exporte le schéma OpenAPI courant pour générer le client TypeScript."""

from __future__ import annotations

import json
from pathlib import Path

from sensoriq.adapters.metadata_store import SQLAlchemyMetadataStore
from sensoriq.api.app import create_app


def main() -> int:
    repository_root = Path(__file__).resolve().parents[1]
    output_path = repository_root / "web" / "openapi.json"
    store = SQLAlchemyMetadataStore.from_url("sqlite:///:memory:")
    try:
        schema = create_app(store).openapi()
    finally:
        store.close()

    output_path.write_text(
        json.dumps(schema, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
