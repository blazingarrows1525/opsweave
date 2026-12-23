"""CLI: export FastAPI v1 OpenAPI specification to docs/api/openapi.json."""

from __future__ import annotations

import json
from pathlib import Path

from opsweave.api.app import create_app


def main() -> None:
    app = create_app(database_url="sqlite:///:memory:", seed_on_startup=False)
    out = Path("docs/api/openapi.json")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(app.openapi(), indent=2) + "\n", encoding="utf-8")
    print(f"Exported OpenAPI schema to {out} ({len(app.openapi()['paths'])} paths)")


if __name__ == "__main__":
    main()
