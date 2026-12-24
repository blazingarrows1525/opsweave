"""Pure-stdlib JSON-RPC 2.0 stdio MCP server exposing read-only OpsWeave evidence tools."""

from __future__ import annotations

import json
import sys
from collections.abc import Callable
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path
from typing import Any, TextIO

from opsweave.common.silence import compute_silence_arrays, detect_hard_silent_service
from opsweave.connectors.clients import fetch_live_snapshot, parse_timestamp_s
from opsweave.connectors.config import load_connector_config
from opsweave.connectors.loaders import load_snapshot_from_files, split_snapshot_at
from opsweave.diff.engine import compare_snapshots
from opsweave.doctor.auditor import audit_snapshot
from opsweave.memory.store import find_similar_incidents, symptoms_from_diff
from opsweave.verify.checker import verify_draft_against_snapshots

MCP_PROTOCOL_VERSION = "2024-11-05"

ToolHandler = Callable[[dict[str, Any]], dict[str, Any]]


def _opsweave_version() -> str:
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


def _load_window_snapshot(args: dict[str, Any]) -> tuple[Any, Any]:
    """Load (before, after) snapshots from explicit files or live connectors."""
    before_metrics = args.get("before_metrics") or args.get("metrics")
    has_files = any(
        args.get(k)
        for k in (
            "metrics",
            "logs",
            "traces",
            "prom",
            "otlp_spans",
            "otlp_logs",
            "before_metrics",
            "after_metrics",
        )
    )
    system_id = str(args.get("system_id") or "app")
    if has_files:
        if args.get("after_metrics") or args.get("after_logs") or args.get("after_traces"):
            before = load_snapshot_from_files(
                system_id=system_id,
                metrics_path=Path(str(args["before_metrics"]))
                if args.get("before_metrics")
                else None,
                logs_path=Path(str(args["before_logs"])) if args.get("before_logs") else None,
                traces_path=Path(str(args["before_traces"])) if args.get("before_traces") else None,
            )
            after = load_snapshot_from_files(
                system_id=system_id,
                metrics_path=Path(str(args["after_metrics"]))
                if args.get("after_metrics")
                else None,
                logs_path=Path(str(args["after_logs"])) if args.get("after_logs") else None,
                traces_path=Path(str(args["after_traces"])) if args.get("after_traces") else None,
            )
            return before, after
        snap = load_snapshot_from_files(
            system_id=system_id,
            metrics_path=Path(str(before_metrics)) if before_metrics else None,
            logs_path=Path(str(args["logs"])) if args.get("logs") else None,
            traces_path=Path(str(args["traces"])) if args.get("traces") else None,
            prom_path=Path(str(args["prom"])) if args.get("prom") else None,
            otlp_spans_path=Path(str(args["otlp_spans"])) if args.get("otlp_spans") else None,
            otlp_logs_path=Path(str(args["otlp_logs"])) if args.get("otlp_logs") else None,
        )
        split_t = (
            parse_timestamp_s(args["split_time"]) if args.get("split_time") is not None else None
        )
        before, after, _cut = split_snapshot_at(snap, split_t)
        return before, after

    cfg = load_connector_config(
        config_path=Path(str(args["config"])) if args.get("config") else None,
        prom_url=args.get("prom_url"),
        loki_url=args.get("loki_url"),
        tempo_url=args.get("tempo_url"),
        jaeger_url=args.get("jaeger_url"),
        system_id=system_id,
    )
    b_start = parse_timestamp_s(args["before_start"])
    b_end = parse_timestamp_s(args["before_end"])
    a_start = parse_timestamp_s(args.get("after_start", b_end))
    a_end = parse_timestamp_s(args["after_end"])
    before = fetch_live_snapshot(cfg, start_s=b_start, end_s=b_end)
    after = fetch_live_snapshot(cfg, start_s=a_start, end_s=a_end)
    return before, after


def _handle_diff_window(args: dict[str, Any]) -> dict[str, Any]:
    before, after = _load_window_snapshot(args)
    rep = compare_snapshots(
        before,
        after,
        strict_baseline=bool(args.get("strict_baseline", False)),
    )
    return rep.model_dump()


def _handle_check_silence(args: dict[str, Any]) -> dict[str, Any]:
    import numpy as np

    before, after = _load_window_snapshot(args)
    services = sorted(set(before.services()) | set(after.services()))
    log_norm = np.asarray(
        [sum(1 for r in before.logs if r.service == s) for s in services], dtype="float64"
    )
    log_post = np.asarray(
        [sum(1 for r in after.logs if r.service == s) for s in services], dtype="float64"
    )
    tr_norm = np.asarray(
        [sum(1 for sp in before.spans if sp.service == s) for s in services], dtype="float64"
    )
    tr_post = np.asarray(
        [sum(1 for sp in after.spans if sp.service == s) for s in services], dtype="float64"
    )
    lp, le, lz = compute_silence_arrays(log_norm, log_post)
    tp, te, tz = compute_silence_arrays(tr_norm, tr_post)
    hard = detect_hard_silent_service(services, tr_norm, tr_post)
    rows = [
        {
            "service": s,
            "log_before": int(log_norm[i]),
            "log_after": int(log_post[i]),
            "log_peer_drop_frac": round(float(lp[i]), 4),
            "log_excess_drop_log": round(float(le[i]), 4),
            "log_drop_z": round(float(lz[i]), 4),
            "span_before": int(tr_norm[i]),
            "span_after": int(tr_post[i]),
            "trace_peer_drop_frac": round(float(tp[i]), 4),
            "trace_excess_drop_log": round(float(te[i]), 4),
            "trace_drop_z": round(float(tz[i]), 4),
            "hard_silent": hard == s,
        }
        for i, s in enumerate(services)
    ]
    return {
        "hard_silent_service": hard,
        "services": rows,
        "is_causal": False,
        "disclaimer": "Correlation is not causal certainty.",
    }


def _handle_investigate(args: dict[str, Any]) -> dict[str, Any]:
    """Run evidence-gated diff + investigation summary (strictly read-only)."""
    before, after = _load_window_snapshot(args)
    rep = compare_snapshots(before, after, strict_baseline=False)
    status = (
        "SUPPORTED_HYPOTHESIS"
        if rep.verdict == "REGRESS"
        else ("INSUFFICIENT_EVIDENCE" if rep.verdict == "WAIT" else "LOW_CONFIDENCE")
    )
    return {
        "status": status,
        "verdict": rep.verdict,
        "top_service": rep.top_service,
        "hard_silent_service": rep.hard_silent_service,
        "disagreements": rep.disagreements,
        "warnings": rep.warnings,
        "evidence": [e.model_dump() for e in rep.evidence],
        "ranked_services": [
            {"service": s.service, "score": s.score, "regressed": s.regressed, "reasons": s.reasons}
            for s in rep.services[:10]
        ],
        "is_causal": False,
        "disclaimer": "Correlation is not causal certainty.",
    }


def _handle_verify_report(args: dict[str, Any]) -> dict[str, Any]:
    draft = args.get("draft")
    draft_path = args.get("draft_path")
    if not draft and draft_path:
        draft = Path(str(draft_path)).read_text(encoding="utf-8")
    if not isinstance(draft, str) or not draft.strip():
        msg = "Provide non-empty 'draft' text or 'draft_path'."
        raise ValueError(msg)
    before, after = _load_window_snapshot(args)
    return verify_draft_against_snapshots(draft, before, after).model_dump()


def _handle_doctor(args: dict[str, Any]) -> dict[str, Any]:
    if any(args.get(k) for k in ("metrics", "logs", "traces", "prom", "otlp_spans", "otlp_logs")):
        snap = load_snapshot_from_files(
            system_id=str(args.get("system_id") or "app"),
            metrics_path=Path(str(args["metrics"])) if args.get("metrics") else None,
            logs_path=Path(str(args["logs"])) if args.get("logs") else None,
            traces_path=Path(str(args["traces"])) if args.get("traces") else None,
            prom_path=Path(str(args["prom"])) if args.get("prom") else None,
            otlp_spans_path=Path(str(args["otlp_spans"])) if args.get("otlp_spans") else None,
            otlp_logs_path=Path(str(args["otlp_logs"])) if args.get("otlp_logs") else None,
        )
    else:
        cfg = load_connector_config(
            config_path=Path(str(args["config"])) if args.get("config") else None,
            prom_url=args.get("prom_url"),
            loki_url=args.get("loki_url"),
            tempo_url=args.get("tempo_url"),
            jaeger_url=args.get("jaeger_url"),
            system_id=str(args.get("system_id") or "app"),
        )
        snap = fetch_live_snapshot(
            cfg,
            start_s=parse_timestamp_s(args["start"]),
            end_s=parse_timestamp_s(args["end"]),
        )
    return audit_snapshot(snap).model_dump()


def _handle_find_similar(args: dict[str, Any]) -> dict[str, Any]:
    store_dir = Path(str(args.get("memory_dir") or "incidents"))
    raw_syms = args.get("symptoms")
    if isinstance(raw_syms, list) and raw_syms:
        syms = [str(s) for s in raw_syms]
    else:
        before, after = _load_window_snapshot(args)
        syms = symptoms_from_diff(compare_snapshots(before, after))
    return find_similar_incidents(store_dir, syms, top_k=int(args.get("top_k", 5))).model_dump()


TOOL_SPECS: list[dict[str, Any]] = [
    {
        "name": "opsweave_diff_window",
        "description": (
            "Read-only before/after regression gate across metrics, logs, traces, and "
            "peer-relative dead-service silence. Returns PASS, REGRESS, or WAIT with "
            "SHA-256 hashed evidence. Correlation is not causal certainty."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "system_id": {"type": "string"},
                "metrics": {"type": "string", "description": "Single-file metrics CSV/Parquet."},
                "logs": {"type": "string"},
                "traces": {"type": "string"},
                "prom": {"type": "string"},
                "otlp_spans": {"type": "string"},
                "otlp_logs": {"type": "string"},
                "split_time": {"type": ["number", "string"]},
                "before_metrics": {"type": "string"},
                "before_logs": {"type": "string"},
                "before_traces": {"type": "string"},
                "after_metrics": {"type": "string"},
                "after_logs": {"type": "string"},
                "after_traces": {"type": "string"},
                "config": {"type": "string"},
                "prom_url": {"type": "string"},
                "loki_url": {"type": "string"},
                "tempo_url": {"type": "string"},
                "jaeger_url": {"type": "string"},
                "before_start": {"type": ["number", "string"]},
                "before_end": {"type": ["number", "string"]},
                "after_start": {"type": ["number", "string"]},
                "after_end": {"type": ["number", "string"]},
                "strict_baseline": {"type": "boolean"},
            },
        },
    },
    {
        "name": "opsweave_check_silence",
        "description": (
            "Detect services that silently lost logs or trace spans relative to healthy peers "
            "(read-only, duration- and cluster-collapse-invariant)."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "system_id": {"type": "string"},
                "logs": {"type": "string"},
                "traces": {"type": "string"},
                "otlp_spans": {"type": "string"},
                "otlp_logs": {"type": "string"},
                "split_time": {"type": ["number", "string"]},
                "before_logs": {"type": "string"},
                "before_traces": {"type": "string"},
                "after_logs": {"type": "string"},
                "after_traces": {"type": "string"},
                "config": {"type": "string"},
                "loki_url": {"type": "string"},
                "tempo_url": {"type": "string"},
                "jaeger_url": {"type": "string"},
                "before_start": {"type": ["number", "string"]},
                "before_end": {"type": ["number", "string"]},
                "after_start": {"type": ["number", "string"]},
                "after_end": {"type": ["number", "string"]},
            },
        },
    },
    {
        "name": "opsweave_investigate_snapshot",
        "description": (
            "Run a read-only, evidence-gated root-cause triage on live or exported telemetry "
            "windows. Never mutates systems and sets is_causal=false."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "system_id": {"type": "string"},
                "metrics": {"type": "string"},
                "logs": {"type": "string"},
                "traces": {"type": "string"},
                "prom": {"type": "string"},
                "otlp_spans": {"type": "string"},
                "otlp_logs": {"type": "string"},
                "split_time": {"type": ["number", "string"]},
                "config": {"type": "string"},
                "prom_url": {"type": "string"},
                "loki_url": {"type": "string"},
                "tempo_url": {"type": "string"},
                "jaeger_url": {"type": "string"},
                "before_start": {"type": ["number", "string"]},
                "before_end": {"type": ["number", "string"]},
                "after_start": {"type": ["number", "string"]},
                "after_end": {"type": ["number", "string"]},
            },
        },
    },
    {
        "name": "opsweave_verify_report",
        "description": (
            "Fact-check a Markdown postmortem, Slack outage draft, or AI answer against "
            "telemetry. Catches wrong numbers, causal overclaims, signal disagreements, and "
            "silent-service blind spots."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "draft": {"type": "string"},
                "draft_path": {"type": "string"},
                "system_id": {"type": "string"},
                "metrics": {"type": "string"},
                "logs": {"type": "string"},
                "traces": {"type": "string"},
                "split_time": {"type": ["number", "string"]},
                "before_metrics": {"type": "string"},
                "before_logs": {"type": "string"},
                "before_traces": {"type": "string"},
                "after_metrics": {"type": "string"},
                "after_logs": {"type": "string"},
                "after_traces": {"type": "string"},
                "config": {"type": "string"},
                "prom_url": {"type": "string"},
                "loki_url": {"type": "string"},
                "tempo_url": {"type": "string"},
                "jaeger_url": {"type": "string"},
                "before_start": {"type": ["number", "string"]},
                "before_end": {"type": ["number", "string"]},
                "after_start": {"type": ["number", "string"]},
                "after_end": {"type": ["number", "string"]},
            },
        },
    },
    {
        "name": "opsweave_doctor",
        "description": (
            "Audit telemetry snapshots or live Prom/Loki/Tempo stacks for baseline depth, "
            "clock skew, silent-crash blind spots, missing span status codes, noisy metrics, "
            "secret leaks, and prompt-injection strings."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "system_id": {"type": "string"},
                "metrics": {"type": "string"},
                "logs": {"type": "string"},
                "traces": {"type": "string"},
                "prom": {"type": "string"},
                "otlp_spans": {"type": "string"},
                "otlp_logs": {"type": "string"},
                "config": {"type": "string"},
                "prom_url": {"type": "string"},
                "loki_url": {"type": "string"},
                "tempo_url": {"type": "string"},
                "jaeger_url": {"type": "string"},
                "start": {"type": ["number", "string"]},
                "end": {"type": ["number", "string"]},
            },
        },
    },
    {
        "name": "opsweave_find_similar",
        "description": (
            "Match a telemetry window or symptom list against git-native Markdown incident "
            "fingerprints (matches by symptom signature, ignoring service name)."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "memory_dir": {"type": "string"},
                "symptoms": {"type": "array", "items": {"type": "string"}},
                "top_k": {"type": "integer"},
                "system_id": {"type": "string"},
                "metrics": {"type": "string"},
                "logs": {"type": "string"},
                "traces": {"type": "string"},
                "split_time": {"type": ["number", "string"]},
            },
        },
    },
]

TOOL_HANDLERS: dict[str, ToolHandler] = {
    "opsweave_diff_window": _handle_diff_window,
    "opsweave_check_silence": _handle_check_silence,
    "opsweave_investigate_snapshot": _handle_investigate,
    "opsweave_verify_report": _handle_verify_report,
    "opsweave_doctor": _handle_doctor,
    "opsweave_find_similar": _handle_find_similar,
}


def register_tool(spec: dict[str, Any], handler: ToolHandler) -> None:
    """Register an additional read-only MCP tool (idempotent by name)."""
    name = str(spec["name"])
    TOOL_SPECS[:] = [s for s in TOOL_SPECS if s["name"] != name]
    TOOL_SPECS.append(spec)
    TOOL_HANDLERS[name] = handler


def handle_rpc_request(msg: dict[str, Any]) -> dict[str, Any] | None:
    """Handle one JSON-RPC 2.0 MCP message; return ``None`` for notifications."""
    method = msg.get("method")
    req_id = msg.get("id")
    params = msg.get("params") or {}

    if method == "notifications/initialized":
        return None
    if req_id is None:
        return None

    if method == "initialize":
        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "result": {
                "protocolVersion": MCP_PROTOCOL_VERSION,
                "capabilities": {"tools": {}},
                "serverInfo": {"name": "opsweave", "version": _opsweave_version()},
            },
        }
    if method == "ping":
        return {"jsonrpc": "2.0", "id": req_id, "result": {}}
    if method == "tools/list":
        return {"jsonrpc": "2.0", "id": req_id, "result": {"tools": TOOL_SPECS}}
    if method == "tools/call":
        name = params.get("name")
        arguments = params.get("arguments") or {}
        if not isinstance(name, str) or name not in TOOL_HANDLERS:
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "error": {"code": -32602, "message": f"Unknown tool: {name!r}"},
            }
        if not isinstance(arguments, dict):
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "error": {"code": -32602, "message": "arguments must be an object"},
            }
        try:
            payload = TOOL_HANDLERS[name](arguments)
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "content": [{"type": "text", "text": json.dumps(payload, indent=2)}],
                    "isError": False,
                },
            }
        except Exception as exc:
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "content": [{"type": "text", "text": json.dumps({"error": str(exc)})}],
                    "isError": True,
                },
            }

    return {
        "jsonrpc": "2.0",
        "id": req_id,
        "error": {"code": -32601, "message": f"Method not found: {method!r}"},
    }


def serve_stdio(stdin: TextIO = sys.stdin, stdout: TextIO = sys.stdout) -> int:
    """Run newline-delimited JSON-RPC 2.0 MCP loop on stdin/stdout."""
    for line in stdin:
        raw = line.strip()
        if not raw:
            continue
        try:
            msg = json.loads(raw)
        except json.JSONDecodeError as exc:
            err = {
                "jsonrpc": "2.0",
                "id": None,
                "error": {"code": -32700, "message": f"Parse error: {exc}"},
            }
            stdout.write(json.dumps(err) + "\n")
            stdout.flush()
            continue
        if not isinstance(msg, dict):
            continue
        resp = handle_rpc_request(msg)
        if resp is not None:
            stdout.write(json.dumps(resp) + "\n")
            stdout.flush()
    return 0
