"""The Evidence Gate page: its exported examples and the strictness setting of the API."""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path
from types import ModuleType

import pytest
from fastapi.testclient import TestClient

from opsweave.api.app import create_app
from opsweave.diff import engine

ROOT = Path(__file__).resolve().parents[2]


def _exporter(monkeypatch: pytest.MonkeyPatch) -> ModuleType:
    spec = importlib.util.spec_from_file_location(
        "export_workbench_demo", ROOT / "scripts" / "export_workbench_demo.py"
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    monkeypatch.setitem(sys.modules, spec.name, module)  # its dataclasses look themselves up
    spec.loader.exec_module(module)
    return module


def test_exported_examples_are_what_the_engine_says_today(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Fails when the engine, the checker or the doctor changed without a new export."""
    monkeypatch.chdir(ROOT)
    for name, content in _exporter(monkeypatch).build().items():
        saved = json.loads((ROOT / name).read_text(encoding="utf-8"))
        assert saved == json.loads(json.dumps(content)), f"run the export again: {name}"


def test_diff_endpoint_takes_the_strictness_and_says_which_it_used(tmp_path: Path) -> None:
    app = create_app(database_url=f"sqlite:///{tmp_path / 'ops.db'}", seed_on_startup=False)
    client = TestClient(app)
    demo = ROOT / "frontend" / "public" / "demo" / "workbench"
    body = json.loads((demo / "single.json").read_text(encoding="utf-8"))

    default = client.post("/api/v1/diff", json=body).json()
    balanced = client.post("/api/v1/diff", json={**body, "mode": "balanced"}).json()
    strict = client.post("/api/v1/diff", json={**body, "mode": "strict"}).json()
    assert default == balanced
    assert (balanced["mode"], balanced["verdict"]) == ("balanced", "REGRESS")
    assert (strict["mode"], strict["verdict"]) == ("strict", "PASS")
    assert strict["is_causal"] is False
    assert client.post("/api/v1/diff", json={**body, "mode": "lenient"}).status_code == 422


def test_shipped_thresholds_are_the_calibrated_ones() -> None:
    fitted = json.loads(
        (ROOT / "experiments/evaluation/m35_evidence_gate_calibration_v1/results.json").read_text(
            encoding="utf-8"
        )
    )["diff_gate_comparison"]
    for mode, policy in (
        ("BALANCED", "m35_re2_bonferroni_or"),
        ("STRICT", "m35_re2_alpha05_2ofN_plus_silence"),
    ):
        got = fitted[policy]["thresholds"]
        assert getattr(engine, f"{mode}_EXCEEDANCE_THRESHOLD") == got["exc"]
        assert getattr(engine, f"{mode}_JSD_THRESHOLD") == got["jsd"]
        assert getattr(engine, f"{mode}_TRACE_P95_RATIO_THRESHOLD") == got["tr_ratio"]
        assert getattr(engine, f"{mode}_TRACE_ERR_DELTA_THRESHOLD") == got["tr_err"]
