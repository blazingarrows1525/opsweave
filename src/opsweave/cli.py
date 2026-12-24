"""OpsWeave CLI: ``demo``, ``investigate``, ``status``, and ``serve`` commands."""

from __future__ import annotations

import argparse
import importlib.resources
import importlib.util
import json
import sys
from pathlib import Path

from opsweave.agents.workflow import build_investigation_graph
from opsweave.api.attribution import render_investigation_markdown
from opsweave.ingestion.generic.adapter import build_signal_input_from_files
from opsweave.ingestion.generic.otel_adapter import build_signal_input_from_otlp
from opsweave.retrieval.hybrid import build_runbook_index
from opsweave.retrieval.postmortems import ingest_postmortem_markdown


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


def _cmd_status() -> int:
    extras = {
        pkg: importlib.util.find_spec(pkg) is not None
        for pkg in ("torch", "qdrant_client", "sentence_transformers", "lightgbm")
    }
    prod_bundle = (
        Path("artifacts/m5_prod_v2/manifest.json").exists()
        or Path("artifacts/m5_prod_v1/manifest.json").exists()
    )
    print(
        json.dumps(
            {
                "opsweave_version": "0.5.0",
                "read_only_mode": True,
                "remote_llm_allowed_default": False,
                "optional_extras_installed": extras,
                "prod_m5c_bundle_present": prod_bundle,
                "runbooks_present": _bundled_runbooks_dir("docs/runbooks").exists(),
            },
            indent=2,
        )
    )
    return 0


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

    if args.command == "serve":
        sys.exit(_cmd_serve(args.host, args.port))


if __name__ == "__main__":
    main()
