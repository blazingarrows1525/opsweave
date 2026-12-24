"""OpsWeave CLI: ``demo``, ``investigate``, ``status``, and ``serve`` commands."""

from __future__ import annotations

import argparse
import importlib.resources
import importlib.util
import json
import sys
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path

from opsweave.agents.workflow import build_investigation_graph
from opsweave.api.attribution import render_investigation_markdown
from opsweave.calibrate.local import (
    calibrate_from_healthy_pairs,
    load_calibration,
    save_calibration,
)
from opsweave.connectors.clients import fetch_live_snapshot, parse_timestamp_s
from opsweave.connectors.config import load_connector_config
from opsweave.connectors.loaders import load_snapshot_from_files, split_snapshot_at
from opsweave.diff.engine import compare_snapshots, render_diff_markdown
from opsweave.doctor.auditor import audit_snapshot, render_doctor_markdown
from opsweave.ingestion.generic.adapter import build_signal_input_from_files
from opsweave.ingestion.generic.otel_adapter import build_signal_input_from_otlp
from opsweave.mcp.server import serve_stdio
from opsweave.memory.store import (
    find_similar_incidents,
    save_memory_record,
    symptoms_from_diff,
)
from opsweave.retrieval.hybrid import build_runbook_index
from opsweave.retrieval.postmortems import ingest_postmortem_markdown
from opsweave.verify.checker import render_verify_markdown, verify_draft_against_snapshots


def _bundled_demo_dir(sub: str) -> Path:
    local = Path("examples") / sub
    if local.exists():
        return local
    return Path(str(importlib.resources.files("opsweave") / "demo_data" / sub))


def _bundled_runbooks_dir(explicit: str) -> Path:
    p = Path(explicit)
    if p.exists():
        return p
    return Path(str(importlib.resources.files("opsweave") / "demo_data" / "runbooks"))


def _run_investigate(args: argparse.Namespace) -> int:
    runbooks_dir = _bundled_runbooks_dir(args.runbooks)
    rb_idx = build_runbook_index(runbooks_dir) if runbooks_dir.exists() else None
    sig = build_signal_input_from_files(
        incident_id=args.incident_id,
        metrics_path=Path(args.metrics),
        logs_path=Path(args.logs) if args.logs else None,
        traces_path=Path(args.traces) if args.traces else None,
        alert_time=args.alert_time,
        system_id=args.system_id,
    )
    wf = build_investigation_graph(runbook_index=rb_idx)
    out = wf.invoke(
        {
            "investigation_id": f"cli:{args.incident_id}",
            "incident_id": args.incident_id,
            "system_id": args.system_id,
            "environment": "cli_local",
            "enable_verifier": True,
            "signal_summary_input": sig,
            "sufficiency_policy": {
                "min_top_score": 0.35,
                "min_margin": 0.10,
                "min_modalities": 1,
            },
        },
        config={"configurable": {"thread_id": f"cli-{args.incident_id}"}},
    )
    rep = dict(out["report"])
    if args.format == "json":
        rendered = json.dumps(rep, indent=2) + "\n"
    else:
        rendered = render_investigation_markdown(rep)
    if args.out:
        out_p = Path(args.out)
        out_p.parent.mkdir(parents=True, exist_ok=True)
        out_p.write_text(rendered, encoding="utf-8", newline="\n")
        print(f"Saved report ({rep['status']}) to {out_p}")
    else:
        print(rendered)
    return 0


def _pkg_version() -> str:
    pyproject = Path(__file__).resolve().parents[2] / "pyproject.toml"
    if pyproject.exists():
        import tomllib

        data = tomllib.loads(pyproject.read_text(encoding="utf-8"))
        proj = data.get("project")
        if isinstance(proj, dict):
            ver = proj.get("version")
            if isinstance(ver, str):
                return ver
    try:
        return version("opsweave")
    except PackageNotFoundError:
        return "0.6.0"


def _cmd_status() -> int:
    extras = {
        pkg: importlib.util.find_spec(pkg) is not None
        for pkg in ("torch", "qdrant_client", "sentence_transformers", "lightgbm")
    }
    prod_bundle = next(
        (
            f"m5_prod_{v}"
            for v in ("v4", "v3", "v2", "v1")
            if Path(f"artifacts/m5_prod_{v}/manifest.json").exists()
        ),
        None,
    )
    print(
        json.dumps(
            {
                "opsweave_version": _pkg_version(),
                "read_only_mode": True,
                "remote_llm_allowed_default": False,
                "optional_extras_installed": extras,
                "prod_bundle": prod_bundle,
                "prod_bundle_present": prod_bundle is not None,
                "runbooks_present": _bundled_runbooks_dir("docs/runbooks").exists(),
            },
            indent=2,
        )
    )
    return 0


def _load_cli_pair(args: argparse.Namespace) -> tuple[object, object]:
    """Load (before, after) TelemetrySnapshot pair from files or live connectors."""
    has_split_files = any(
        getattr(args, k, None)
        for k in ("after_metrics", "after_logs", "after_traces", "before_metrics")
    )
    has_single_files = any(
        getattr(args, k, None)
        for k in ("metrics", "logs", "traces", "prom", "otlp_spans", "otlp_logs")
    )
    if has_split_files:
        before = load_snapshot_from_files(
            system_id=args.system_id,
            metrics_path=Path(args.before_metrics) if args.before_metrics else None,
            logs_path=Path(args.before_logs) if args.before_logs else None,
            traces_path=Path(args.before_traces) if args.before_traces else None,
        )
        after = load_snapshot_from_files(
            system_id=args.system_id,
            metrics_path=Path(args.after_metrics) if args.after_metrics else None,
            logs_path=Path(args.after_logs) if args.after_logs else None,
            traces_path=Path(args.after_traces) if args.after_traces else None,
        )
        return before, after
    if has_single_files:
        snap = load_snapshot_from_files(
            system_id=args.system_id,
            metrics_path=Path(args.metrics) if args.metrics else None,
            logs_path=Path(args.logs) if args.logs else None,
            traces_path=Path(args.traces) if args.traces else None,
            prom_path=Path(args.prom) if args.prom else None,
            otlp_spans_path=Path(args.otlp_spans) if args.otlp_spans else None,
            otlp_logs_path=Path(args.otlp_logs) if args.otlp_logs else None,
        )
        cut = parse_timestamp_s(args.split_time) if args.split_time is not None else None
        before, after, _ = split_snapshot_at(snap, cut)
        return before, after
    cfg = load_connector_config(
        config_path=Path(args.config) if args.config else None,
        prom_url=args.prom_url,
        loki_url=args.loki_url,
        tempo_url=args.tempo_url,
        jaeger_url=args.jaeger_url,
        system_id=args.system_id,
    )
    b_start = parse_timestamp_s(args.before_start)
    b_end = parse_timestamp_s(args.before_end)
    a_start = parse_timestamp_s(
        args.after_start if args.after_start is not None else args.before_end
    )
    a_end = parse_timestamp_s(args.after_end)
    return (
        fetch_live_snapshot(cfg, start_s=b_start, end_s=b_end),
        fetch_live_snapshot(cfg, start_s=a_start, end_s=a_end),
    )


def _add_snapshot_args(p: argparse.ArgumentParser) -> None:
    p.add_argument("--system-id", default="app")
    p.add_argument("--metrics", default=None)
    p.add_argument("--logs", default=None)
    p.add_argument("--traces", default=None)
    p.add_argument("--prom", default=None)
    p.add_argument("--otlp-spans", default=None)
    p.add_argument("--otlp-logs", default=None)
    p.add_argument("--split-time", default=None)
    p.add_argument("--before-metrics", default=None)
    p.add_argument("--before-logs", default=None)
    p.add_argument("--before-traces", default=None)
    p.add_argument("--after-metrics", default=None)
    p.add_argument("--after-logs", default=None)
    p.add_argument("--after-traces", default=None)
    p.add_argument("--config", default=None)
    p.add_argument("--prom-url", default=None)
    p.add_argument("--loki-url", default=None)
    p.add_argument("--tempo-url", default=None)
    p.add_argument("--jaeger-url", default=None)
    p.add_argument("--before-start", default=None)
    p.add_argument("--before-end", default=None)
    p.add_argument("--after-start", default=None)
    p.add_argument("--after-end", default=None)


def _cmd_diff(args: argparse.Namespace) -> int:
    from opsweave.connectors.snapshot import TelemetrySnapshot

    before, after = _load_cli_pair(args)
    assert isinstance(before, TelemetrySnapshot) and isinstance(after, TelemetrySnapshot)
    cal = load_calibration(Path(args.calibration)) if args.calibration else None
    rep = compare_snapshots(
        before,
        after,
        mode=args.mode,
        strict_baseline=bool(args.strict_baseline),
        exceedance_threshold=cal.exceedance_threshold if cal else None,
        log_err_delta_threshold=cal.log_err_delta_threshold if cal else 0.05,
        trace_p95_ratio_threshold=cal.trace_p95_ratio_threshold if cal else None,
    )
    rendered = (
        json.dumps(rep.model_dump(), indent=2) + "\n"
        if args.format == "json"
        else render_diff_markdown(rep)
    )
    if args.out:
        out_p = Path(args.out)
        out_p.parent.mkdir(parents=True, exist_ok=True)
        out_p.write_text(rendered, encoding="utf-8", newline="\n")
        print(f"Saved diff report ({rep.verdict}) to {out_p}")
    else:
        print(rendered)
    return rep.exit_code


def _cmd_verify(args: argparse.Namespace) -> int:
    from opsweave.connectors.snapshot import TelemetrySnapshot

    draft = Path(args.draft).read_text(encoding="utf-8")
    before, after = _load_cli_pair(args)
    assert isinstance(before, TelemetrySnapshot) and isinstance(after, TelemetrySnapshot)
    rep = verify_draft_against_snapshots(draft, before, after)
    rendered = (
        json.dumps(rep.model_dump(), indent=2) + "\n"
        if args.format == "json"
        else render_verify_markdown(rep)
    )
    if args.out:
        out_p = Path(args.out)
        out_p.parent.mkdir(parents=True, exist_ok=True)
        out_p.write_text(rendered, encoding="utf-8", newline="\n")
        print(f"Saved verify report ({rep.verdict}) to {out_p}")
    else:
        print(rendered)
    return rep.exit_code


def _cmd_doctor(args: argparse.Namespace) -> int:
    has_files = any(
        getattr(args, k, None)
        for k in ("metrics", "logs", "traces", "prom", "otlp_spans", "otlp_logs")
    )
    if has_files:
        snap = load_snapshot_from_files(
            system_id=args.system_id,
            metrics_path=Path(args.metrics) if args.metrics else None,
            logs_path=Path(args.logs) if args.logs else None,
            traces_path=Path(args.traces) if args.traces else None,
            prom_path=Path(args.prom) if args.prom else None,
            otlp_spans_path=Path(args.otlp_spans) if args.otlp_spans else None,
            otlp_logs_path=Path(args.otlp_logs) if args.otlp_logs else None,
        )
    else:
        cfg = load_connector_config(
            config_path=Path(args.config) if args.config else None,
            prom_url=args.prom_url,
            loki_url=args.loki_url,
            tempo_url=args.tempo_url,
            jaeger_url=args.jaeger_url,
            system_id=args.system_id,
        )
        snap = fetch_live_snapshot(
            cfg,
            start_s=parse_timestamp_s(args.start),
            end_s=parse_timestamp_s(args.end),
        )
    rep = audit_snapshot(snap)
    rendered = (
        json.dumps(rep.model_dump(), indent=2) + "\n"
        if args.format == "json"
        else render_doctor_markdown(rep)
    )
    if args.out:
        out_p = Path(args.out)
        out_p.parent.mkdir(parents=True, exist_ok=True)
        out_p.write_text(rendered, encoding="utf-8", newline="\n")
        print(f"Saved doctor report ({rep.verdict}) to {out_p}")
    else:
        print(rendered)
    return rep.exit_code


def _cmd_remember(args: argparse.Namespace) -> int:
    from opsweave.connectors.snapshot import TelemetrySnapshot

    before, after = _load_cli_pair(args)
    assert isinstance(before, TelemetrySnapshot) and isinstance(after, TelemetrySnapshot)
    rep = compare_snapshots(before, after)
    syms = symptoms_from_diff(rep)
    rec = save_memory_record(
        Path(args.memory_dir),
        incident_id=args.incident_id,
        symptoms=syms,
        summary=args.summary,
        fault_label=args.fault_label,
        fix_ref=args.fix_ref,
        service_role=args.service_role,
    )
    print(json.dumps(rec.model_dump(), indent=2))
    return 0


def _cmd_similar(args: argparse.Namespace) -> int:
    from opsweave.connectors.snapshot import TelemetrySnapshot

    before, after = _load_cli_pair(args)
    assert isinstance(before, TelemetrySnapshot) and isinstance(after, TelemetrySnapshot)
    syms = symptoms_from_diff(compare_snapshots(before, after))
    rep = find_similar_incidents(Path(args.memory_dir), syms, top_k=int(args.top_k))
    print(json.dumps(rep.model_dump(), indent=2))
    return 0


def _cmd_calibrate(args: argparse.Namespace) -> int:
    pairs = []
    for raw_path in args.healthy_metrics:
        snap = load_snapshot_from_files(system_id=args.system_id, metrics_path=Path(raw_path))
        b, a, _ = split_snapshot_at(snap)
        pairs.append((b, a))
    bundle = calibrate_from_healthy_pairs(
        pairs,
        alpha=float(args.alpha),
        dataset_source=",".join(Path(p).name for p in args.healthy_metrics),
    )
    save_calibration(bundle, Path(args.out))
    print(json.dumps(bundle.model_dump(), indent=2))
    return 0


def _cmd_connect_check(args: argparse.Namespace) -> int:
    cfg = load_connector_config(
        config_path=Path(args.config) if args.config else None,
        prom_url=args.prom_url,
        loki_url=args.loki_url,
        tempo_url=args.tempo_url,
        jaeger_url=args.jaeger_url,
        system_id=args.system_id,
    )
    print(json.dumps(cfg.safe_summary(), indent=2))
    return 0 if cfg.configured_backends() else 1


def _cmd_serve(host: str, port: int) -> int:
    import uvicorn

    uvicorn.run("opsweave.api.app:app", host=host, port=port)
    return 0


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(
        prog="opsweave",
        description="OpsWeave — Evidence-gated multimodal incident investigation CLI (read-only).",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_demo = sub.add_parser("demo", help="Run offline demo on bundled synthetic quickstart data.")
    p_demo.add_argument("--format", choices=("markdown", "json"), default="markdown")
    p_demo.add_argument("--out", default=None)

    p_inv = sub.add_parser("investigate", help="Investigate BYO CSV/JSONL/Parquet telemetry files.")
    p_inv.add_argument("--incident-id", default="INC-LOCAL-1")
    p_inv.add_argument("--system-id", default="app")
    p_inv.add_argument("--metrics", required=True)
    p_inv.add_argument("--logs", default=None)
    p_inv.add_argument("--traces", default=None)
    p_inv.add_argument("--alert-time", type=float, default=None)
    p_inv.add_argument("--runbooks", default="docs/runbooks")
    p_inv.add_argument("--format", choices=("markdown", "json"), default="markdown")
    p_inv.add_argument("--out", default=None)

    p_ot = sub.add_parser("investigate-otlp", help="Investigate Prometheus + OTLP/JSON exports.")
    p_ot.add_argument("--incident-id", default="INC-OTLP-1")
    p_ot.add_argument("--system-id", default="otel")
    p_ot.add_argument("--prom", default=None)
    p_ot.add_argument("--spans", default=None)
    p_ot.add_argument("--logs", default=None)
    p_ot.add_argument("--alert-time", type=float, default=None)
    p_ot.add_argument("--runbooks", default="docs/runbooks")
    p_ot.add_argument("--format", choices=("markdown", "json"), default="markdown")
    p_ot.add_argument("--out", default=None)

    sub.add_parser("status", help="Show installed optional extras and local artifact readiness.")

    p_pm = sub.add_parser(
        "ingest-postmortem",
        help="Redact, injection-screen, and store a Markdown postmortem for Hybrid RAG.",
    )
    p_pm.add_argument("path", help="Path to Markdown postmortem file.")
    p_pm.add_argument("--doc-id", default=None, help="Override document identifier.")
    p_pm.add_argument(
        "--out-dir",
        default="data/runtime_postmortems",
        help="Destination directory for redacted postmortem storage.",
    )

    p_diff = sub.add_parser(
        "diff",
        help="Compare before/after telemetry windows (PASS / REGRESS / WAIT) for CI or canaries.",
    )
    _add_snapshot_args(p_diff)
    p_diff.add_argument("--mode", choices=("balanced", "strict"), default="balanced")
    p_diff.add_argument("--strict-baseline", action="store_true")
    p_diff.add_argument("--calibration", default=None)
    p_diff.add_argument("--format", choices=("markdown", "json"), default="markdown")
    p_diff.add_argument("--out", default=None)

    p_ver = sub.add_parser(
        "verify",
        help="Verify a postmortem, Slack draft, or AI answer against real telemetry.",
    )
    p_ver.add_argument("--draft", required=True, help="Path to Markdown/text draft report.")
    _add_snapshot_args(p_ver)
    p_ver.add_argument("--format", choices=("markdown", "json"), default="markdown")
    p_ver.add_argument("--out", default=None)

    p_doc = sub.add_parser(
        "doctor",
        help="Audit telemetry for baseline depth, clock skew, silent crashes, and hygiene.",
    )
    p_doc.add_argument("--system-id", default="app")
    p_doc.add_argument("--metrics", default=None)
    p_doc.add_argument("--logs", default=None)
    p_doc.add_argument("--traces", default=None)
    p_doc.add_argument("--prom", default=None)
    p_doc.add_argument("--otlp-spans", default=None)
    p_doc.add_argument("--otlp-logs", default=None)
    p_doc.add_argument("--config", default=None)
    p_doc.add_argument("--prom-url", default=None)
    p_doc.add_argument("--loki-url", default=None)
    p_doc.add_argument("--tempo-url", default=None)
    p_doc.add_argument("--jaeger-url", default=None)
    p_doc.add_argument("--start", default=None)
    p_doc.add_argument("--end", default=None)
    p_doc.add_argument("--format", choices=("markdown", "json"), default="markdown")
    p_doc.add_argument("--out", default=None)

    p_rem = sub.add_parser(
        "remember",
        help="Save a redacted Markdown symptom fingerprint of an incident (zero vector DB).",
    )
    p_rem.add_argument("--incident-id", required=True)
    p_rem.add_argument("--summary", required=True)
    p_rem.add_argument("--fault-label", default="")
    p_rem.add_argument("--fix-ref", default="")
    p_rem.add_argument("--service-role", default="")
    p_rem.add_argument("--memory-dir", default="incidents")
    _add_snapshot_args(p_rem)

    p_sim = sub.add_parser(
        "similar",
        help="Find past incidents matching by multimodal symptom signature.",
    )
    p_sim.add_argument("--memory-dir", default="incidents")
    p_sim.add_argument("--top-k", type=int, default=5)
    _add_snapshot_args(p_sim)

    p_cal = sub.add_parser(
        "calibrate",
        help="Fit zero-torch healthy noise-floor thresholds from your own healthy windows.",
    )
    p_cal.add_argument("--healthy-metrics", nargs="+", required=True)
    p_cal.add_argument("--system-id", default="app")
    p_cal.add_argument("--alpha", type=float, default=0.05)
    p_cal.add_argument("--out", default=".opsweave/calibration.json")

    p_cc = sub.add_parser(
        "connect-check",
        help="Inspect configured read-only live connector URLs without printing tokens.",
    )
    p_cc.add_argument("--config", default=None)
    p_cc.add_argument("--prom-url", default=None)
    p_cc.add_argument("--loki-url", default=None)
    p_cc.add_argument("--tempo-url", default=None)
    p_cc.add_argument("--jaeger-url", default=None)
    p_cc.add_argument("--system-id", default=None)

    sub.add_parser(
        "mcp",
        help="Run zero-dependency, read-only stdio MCP server (JSON-RPC 2.0).",
    )

    p_srv = sub.add_parser("serve", help="Run FastAPI v1 read-only server.")
    p_srv.add_argument("--host", default="127.0.0.1")
    p_srv.add_argument("--port", type=int, default=8000)

    args = parser.parse_args(argv)
    if args.command == "demo":
        base = _bundled_demo_dir("quickstart_incident")
        ns = argparse.Namespace(
            incident_id="DEMO-PAYMENT-001",
            system_id="shop",
            metrics=str(base / "metrics.csv"),
            logs=str(base / "logs.jsonl"),
            traces=str(base / "traces.csv"),
            alert_time=1730000240.0,
            runbooks="docs/runbooks",
            format=args.format,
            out=args.out,
        )
        sys.exit(_run_investigate(ns))
    if args.command == "investigate":
        sys.exit(_run_investigate(args))
    if args.command == "investigate-otlp":
        sig = build_signal_input_from_otlp(
            incident_id=args.incident_id,
            prom_path=Path(args.prom) if args.prom else None,
            spans_path=Path(args.spans) if args.spans else None,
            logs_path=Path(args.logs) if args.logs else None,
            alert_time=args.alert_time,
            system_id=args.system_id,
        )
        rb_dir = _bundled_runbooks_dir(args.runbooks)
        wf = build_investigation_graph(
            runbook_index=build_runbook_index(rb_dir) if rb_dir.exists() else None
        )
        rep = dict(
            wf.invoke(
                {
                    "investigation_id": f"cli:{args.incident_id}",
                    "incident_id": args.incident_id,
                    "system_id": args.system_id,
                    "environment": "cli_otlp",
                    "enable_verifier": True,
                    "signal_summary_input": sig,
                    "sufficiency_policy": {
                        "min_top_score": 0.35,
                        "min_margin": 0.10,
                        "min_modalities": 1,
                    },
                },
                config={"configurable": {"thread_id": f"cli-{args.incident_id}"}},
            )["report"]
        )
        txt = (
            json.dumps(rep, indent=2) + "\n"
            if args.format == "json"
            else render_investigation_markdown(rep)
        )
        if args.out:
            Path(args.out).write_text(txt, encoding="utf-8", newline="\n")
            print(f"Saved report ({rep['status']}) to {args.out}")
        else:
            print(txt)
        sys.exit(0)
    if args.command == "status":
        sys.exit(_cmd_status())
    if args.command == "ingest-postmortem":
        src = Path(args.path)
        doc_id = args.doc_id or src.stem
        _, receipt = ingest_postmortem_markdown(
            doc_id=doc_id,
            markdown=src.read_text(encoding="utf-8"),
            target_dir=Path(args.out_dir),
        )
        print(
            json.dumps(
                {
                    "doc_id": receipt.doc_id,
                    "stored_path": receipt.stored_path,
                    "integrity_sha256": receipt.integrity_sha256,
                    "total_chunks": receipt.total_chunks,
                    "indexed_chunks": receipt.indexed_chunks,
                    "quarantined_chunks": receipt.quarantined_chunks,
                    "redactions_applied": receipt.redactions_applied,
                    "trust_level": receipt.trust_level,
                    "origin": receipt.origin,
                },
                indent=2,
            )
        )
        raise SystemExit(0)

    if args.command == "remember":
        sys.exit(_cmd_remember(args))
    if args.command == "similar":
        sys.exit(_cmd_similar(args))
    if args.command == "calibrate":
        sys.exit(_cmd_calibrate(args))
    if args.command == "doctor":
        sys.exit(_cmd_doctor(args))
    if args.command == "verify":
        sys.exit(_cmd_verify(args))
    if args.command == "diff":
        sys.exit(_cmd_diff(args))
    if args.command == "connect-check":
        sys.exit(_cmd_connect_check(args))
    if args.command == "mcp":
        sys.exit(serve_stdio())
    if args.command == "serve":
        sys.exit(_cmd_serve(args.host, args.port))


if __name__ == "__main__":
    main()
