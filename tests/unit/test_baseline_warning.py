"""Unit tests for short-baseline (< 10 min) upload advisory warnings (M23 follow-up)."""

from __future__ import annotations

from pathlib import Path

from opsweave.agents.workflow import build_investigation_graph, compose_report
from opsweave.ingestion.generic.adapter import build_signal_input_from_files


def _write_metrics(
    tmp_path: Path, step_s: int, n_base: int = 5, n_post: int = 5
) -> tuple[Path, float]:
    t0 = 1730000000
    lines = ["time,api_cpu,db_cpu"]
    for i in range(n_base + n_post):
        t = t0 + i * step_s
        db = 0.20 if i < n_base else 0.90
        lines.append(f"{t},0.20,{db}")
    p = tmp_path / f"metrics_{step_s}.csv"
    p.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return p, float(t0 + n_base * step_s)


def test_short_baseline_emits_advisory_warning_without_changing_gate(tmp_path: Path) -> None:
    graph = build_investigation_graph()
    p_short, alert_short = _write_metrics(tmp_path, step_s=30, n_base=5)  # 120 s baseline
    sig_short = build_signal_input_from_files(
        incident_id="upload:shop:short",
        metrics_path=p_short,
        alert_time=alert_short,
        system_id="shop",
    )
    assert sig_short["baseline_duration_s"] == 120.0
    st_short = graph.invoke(
        {
            "investigation_id": "inv-short",
            "incident_id": "upload:shop:short",
            "system_id": "shop",
            "environment": "test",
            "signal_summary_input": sig_short,
        },
        config={"configurable": {"thread_id": "inv-short"}},
    )
    rep_short = compose_report(st_short).model_dump(mode="json")
    assert any(w.startswith("short_baseline_warning:") for w in rep_short["data_quality_warnings"])
    assert any(w.startswith("short_baseline_warning:") for w in rep_short["warnings"])

    p_long, alert_long = _write_metrics(tmp_path, step_s=180, n_base=5)  # 720 s baseline
    sig_long = build_signal_input_from_files(
        incident_id="upload:shop:long",
        metrics_path=p_long,
        alert_time=alert_long,
        system_id="shop",
    )
    assert sig_long["baseline_duration_s"] == 720.0
    st_long = graph.invoke(
        {
            "investigation_id": "inv-long",
            "incident_id": "upload:shop:long",
            "system_id": "shop",
            "environment": "test",
            "signal_summary_input": sig_long,
        },
        config={"configurable": {"thread_id": "inv-long"}},
    )
    rep_long = compose_report(st_long).model_dump(mode="json")
    assert not any(w.startswith("short_baseline_warning:") for w in rep_long["warnings"])
