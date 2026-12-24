"""Fit user-owned healthy noise-floor thresholds (zero torch, no fault labels required)."""

from __future__ import annotations

import json
import math
from datetime import UTC, datetime
from pathlib import Path

from pydantic import BaseModel, Field

from opsweave.common.security import sha256_bytes
from opsweave.connectors.snapshot import TelemetrySnapshot
from opsweave.diff.engine import compare_snapshots
from opsweave.verification.verifier import HEALTHY_EXCEEDANCE_THRESHOLD


class CalibrationBundle(BaseModel):
    """Conformal finite-sample healthy-window thresholds calibrated on a user's own stack."""

    created_at_utc: str
    dataset_source: str
    n_windows: int
    alpha: float = Field(gt=0.0, lt=0.5)
    exceedance_threshold: float
    log_err_delta_threshold: float
    trace_p95_ratio_threshold: float
    low_sample_warning: bool
    sha256: str


def _conformal_upper(values: list[float], alpha: float, fallback: float) -> float:
    if not values:
        return fallback
    s = sorted(values)
    n = len(s)
    k = min(n, max(1, math.ceil((n + 1) * (1.0 - alpha))))
    return round(float(s[k - 1]), 6)


def calibrate_from_healthy_pairs(
    pairs: list[tuple[TelemetrySnapshot, TelemetrySnapshot]],
    *,
    alpha: float = 0.05,
    dataset_source: str = "local_healthy_windows",
) -> CalibrationBundle:
    """Calibrate per-stack false-alarm thresholds strictly from healthy (before, after) pairs."""
    exc_vals: list[float] = []
    log_vals: list[float] = []
    tr_vals: list[float] = []
    for before, after in pairs:
        rep = compare_snapshots(before, after, strict_baseline=False)
        if not rep.services:
            continue
        exc_vals.append(max(s.metric_exceedance_rate for s in rep.services))
        if any(s.log_after_count > 0 for s in rep.services):
            log_vals.append(max(0.0, max(s.log_err_delta for s in rep.services)))
        ratios = [s.trace_p95_ratio for s in rep.services if s.trace_p95_ratio is not None]
        if ratios:
            tr_vals.append(max(1.0, max(ratios)))

    n = len(exc_vals)
    exc_thr = max(
        0.05,
        _conformal_upper(exc_vals, alpha, HEALTHY_EXCEEDANCE_THRESHOLD),
    )
    log_thr = max(0.03, _conformal_upper(log_vals, alpha, 0.05))
    tr_thr = max(1.25, _conformal_upper(tr_vals, alpha, 1.5))
    now_iso = datetime.now(tz=UTC).isoformat().replace("+00:00", "Z")
    payload = {
        "created_at_utc": now_iso,
        "dataset_source": dataset_source,
        "n_windows": n,
        "alpha": alpha,
        "exceedance_threshold": exc_thr,
        "log_err_delta_threshold": log_thr,
        "trace_p95_ratio_threshold": tr_thr,
        "low_sample_warning": n < 20,
    }
    digest = sha256_bytes(json.dumps(payload, sort_keys=True).encode("utf-8"))
    return CalibrationBundle(
        created_at_utc=now_iso,
        dataset_source=dataset_source,
        n_windows=n,
        alpha=alpha,
        exceedance_threshold=exc_thr,
        log_err_delta_threshold=log_thr,
        trace_p95_ratio_threshold=tr_thr,
        low_sample_warning=n < 20,
        sha256=digest,
    )


def save_calibration(bundle: CalibrationBundle, out_path: Path) -> Path:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(bundle.model_dump(), indent=2) + "\n", encoding="utf-8")
    return out_path


def load_calibration(path: Path) -> CalibrationBundle:
    return CalibrationBundle.model_validate_json(path.read_text(encoding="utf-8"))
