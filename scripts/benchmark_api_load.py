"""Small in-process concurrent API load/latency benchmark (no Docker required)."""

from __future__ import annotations

import json
import os
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from pathlib import Path

import numpy as np
from fastapi.testclient import TestClient

from opsweave.api.app import create_app

OUT = Path("experiments/evaluation/api_load_smoke_v1/results.json")


def _bench_endpoint(
    client: TestClient,
    method: str,
    path: str,
    *,
    headers: dict[str, str],
    json_body: dict[str, object] | None = None,
    n_requests: int = 80,
    workers: int = 8,
) -> dict[str, object]:
    def _one(_: int) -> tuple[float, int]:
        t0 = time.perf_counter()
        resp = (
            client.get(path, headers=headers)
            if method == "GET"
            else client.post(path, json=json_body, headers=headers)
        )
        return (time.perf_counter() - t0) * 1000.0, resp.status_code

    t_start = time.perf_counter()
    with ThreadPoolExecutor(max_workers=workers) as ex:
        results = list(ex.map(_one, range(n_requests)))
    wall_s = time.perf_counter() - t_start
    lat = np.asarray([r[0] for r in results], dtype="float64")
    codes: dict[str, int] = {}
    for _, sc in results:
        codes[str(sc)] = codes.get(str(sc), 0) + 1
    return {
        "method": method,
        "path": path,
        "n_requests": n_requests,
        "workers": workers,
        "rps": round(n_requests / max(wall_s, 1e-6), 2),
        "p50_ms": round(float(np.percentile(lat, 50)), 2),
        "p95_ms": round(float(np.percentile(lat, 95)), 2),
        "p99_ms": round(float(np.percentile(lat, 99)), 2),
        "max_ms": round(float(np.max(lat)), 2),
        "status_counts": dict(sorted(codes.items())),
    }


def main() -> None:
    os.environ["OPSWEAVE_ENV"] = "production"
    os.environ["OPSWEAVE_API_KEY_VIEWER"] = "load-viewer"
    os.environ["OPSWEAVE_API_KEY_ANALYST"] = "load-analyst"
    os.environ["OPSWEAVE_RATE_LIMIT_RPM"] = "10000"
    os.environ["OPSWEAVE_SEED_DEMO_SAMPLES"] = "true"
    with tempfile.TemporaryDirectory(prefix="opsweave_load_", ignore_cleanup_errors=True) as tmp:
        app = create_app(
            database_url=f"sqlite:///{(Path(tmp) / 'load.db').as_posix()}",
            repo_root=Path("."),
            seed_on_startup=True,
        )
        vh = {"X-API-Key": "load-viewer"}
        ah = {"X-API-Key": "load-analyst"}
        qdir = Path("examples/quickstart_incident")
        upload_body: dict[str, object] = {
            "source_case_id": "load-csv-01",
            "system_id": "shop",
            "format": "tabular",
            "alert_time": 1730000240.0,
            "metrics_csv": (qdir / "metrics.csv").read_text(encoding="utf-8"),
            "logs_jsonl": (qdir / "logs.jsonl").read_text(encoding="utf-8"),
            "traces_csv": (qdir / "traces.csv").read_text(encoding="utf-8"),
        }
        with TestClient(app) as client:
            benches = [
                _bench_endpoint(
                    client, "GET", "/api/v1/health", headers={}, n_requests=100, workers=8
                ),
                _bench_endpoint(
                    client,
                    "GET",
                    "/api/v1/incidents?limit=50",
                    headers=vh,
                    n_requests=80,
                    workers=8,
                ),
                _bench_endpoint(
                    client,
                    "GET",
                    "/api/v1/investigations/demo-quickstart_csv",
                    headers=vh,
                    n_requests=80,
                    workers=8,
                ),
                _bench_endpoint(
                    client,
                    "GET",
                    "/api/v1/knowledge/search?q=cpu+saturation&top_k=5",
                    headers=vh,
                    n_requests=60,
                    workers=6,
                ),
                _bench_endpoint(
                    client,
                    "POST",
                    "/api/v1/investigations/from-telemetry",
                    headers=ah,
                    json_body=upload_body,
                    n_requests=16,
                    workers=4,
                ),
            ]
        report = {
            "experiment_id": "exp_api_load_smoke_v1",
            "generated_at_utc": datetime.now(tz=UTC).isoformat().replace("+00:00", "Z"),
            "dataset_name": "synthetic_quickstart_csv",
            "incident_count": 1,
            "transport": "in_process_fastapi_testclient_sqlite_file",
            "note": (
                "Measures application+SQLite+workflow CPU latency without network/TLS/uvicorn "
                "socket overhead. Production container load remains NOT_MEASURED until Docker runs."
            ),
            "benchmarks": benches,
        }
        app.state.service.session_factory.kw["bind"].dispose()
        OUT.parent.mkdir(parents=True, exist_ok=True)
        OUT.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
        for b in benches:
            print(
                f"{b['method']} {b['path']}: rps={b['rps']} p50={b['p50_ms']}ms "
                f"p95={b['p95_ms']}ms p99={b['p99_ms']}ms codes={b['status_counts']}"
            )


if __name__ == "__main__":
    main()
