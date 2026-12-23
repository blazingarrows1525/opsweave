"""Generate an OWASP CycloneDX 1.5 JSON SBOM from uv.lock using Python stdlib only."""

from __future__ import annotations

import json
import tomllib
from datetime import UTC, datetime
from pathlib import Path


def generate_sbom(lock_path: Path, out_path: Path) -> dict[str, object]:
    data = tomllib.loads(lock_path.read_text(encoding="utf-8"))
    components: list[dict[str, object]] = []
    for pkg in sorted(data.get("package", []), key=lambda p: str(p.get("name", ""))):
        name = str(pkg.get("name", ""))
        ver = str(pkg.get("version", ""))
        if not name or not ver:
            continue
        components.append(
            {
                "type": "library",
                "name": name,
                "version": ver,
                "purl": f"pkg:pypi/{name.lower()}@{ver}",
            }
        )
    bom: dict[str, object] = {
        "bomFormat": "CycloneDX",
        "specVersion": "1.5",
        "version": 1,
        "metadata": {
            "timestamp": datetime.now(tz=UTC).isoformat().replace("+00:00", "Z"),
            "component": {
                "type": "application",
                "name": "opsweave",
                "version": "0.1.0",
                "licenses": [{"license": {"id": "MIT"}}],
            },
        },
        "components": components,
    }
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(bom, indent=2) + "\n", encoding="utf-8", newline="\n")
    return bom


if __name__ == "__main__":
    bom = generate_sbom(Path("uv.lock"), Path("docs/security/sbom.cdx.json"))
    print(f"Wrote CycloneDX 1.5 SBOM with {len(bom['components'])} components.")  # type: ignore[arg-type]
