"""Milestone 28: Build & verify artifacts/m5_prod_v4/ (M5F_decoupled_lambdarank_v4_jsd_min10).

Preserves artifacts/m5_prod_v1/, m5_prod_v2/, and m5_prod_v3/ untouched.
Promoted strictly via pre-committed rules in milestone_28_decoupled_order_conf.md.
"""

from __future__ import annotations

import json
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import joblib
import numpy as np
import pandas as pd

from evaluate_openrca2_external import BUNDLE as V3_BUNDLE
from evaluate_openrca2_external import CFG, load_tables
from opsweave.common.security import sha256_file
from opsweave.evaluation.runner import _fit_calibrated_lr, _make_lgbm_clf
from opsweave.fusion.invariant_ranker import (
    RAW_SCALE_COLS,
    REL_FEATURE_COLS,
    PlattCalibratedRanker,
    add_invariant_relative_features,
)
from opsweave.fusion.shift_gate import SchemaKnnShiftGate
from opsweave.verification.verifier import QUIET_CALIBRATED_MIN_TOP_SCORE

MODEL_VERSION = "M5F_decoupled_lambdarank_v4_jsd_min10"
V4_DIR = Path("artifacts/m5_prod_v4")
OUT_JSON = Path("experiments/fusion/m5_prod_oof_v4/results.json")
M27_SCORES = Path("experiments/evaluation/m27_lambdarank_factorial_v1/scores.parquet")
M28_JSON = Path("experiments/evaluation/m28_decoupled_gate_v1/results.json")


def main() -> None:
    t0 = time.perf_counter()
    v3_man = json.loads((V3_BUNDLE / "manifest.json").read_text(encoding="utf-8"))
    base_features = [str(f) for f in v3_man["shared_e6_features"]]
    order_features = sorted(
        {*(c for c in base_features if c not in RAW_SCALE_COLS), *REL_FEATURE_COLS}
    )  # 78
    conf_features = sorted({*base_features, *REL_FEATURE_COLS})  # 85

    m28 = json.loads(M28_JSON.read_text(encoding="utf-8"))
    assert m28["promoted_m28"] is True, "Refusing to build m5_prod_v4 without promoted_m28=True"
    prim = m28["models"]["m28_decoupled_primary"]

    # 1. Load RE2 + RE3 tables and exact M27 OOF/zero-shot predictions.
    tables = load_tables(base_features)
    re2 = add_invariant_relative_features(tables["re2"])
    re3 = add_invariant_relative_features(tables["re3"])
    for col in sorted({*order_features, *conf_features}):
        if col not in re2.columns:
            re2[col] = 0.0
        if col not in re3.columns:
            re3[col] = 0.0
    re2[conf_features] = re2[conf_features].fillna(0.0)
    re3[conf_features] = re3[conf_features].fillna(0.0)

    m27 = pd.read_parquet(M27_SCORES)
    keys = ["incident_id", "candidate_service_id"]
    keep = [
        "incident_id",
        "candidate_service_id",
        "_label",
        "_suite",
        "faulty_tp_rate",
        "has_logs",
        "has_traces",
    ]
    oof_parts: list[pd.DataFrame] = []
    for tbl_name, frame, src in (
        ("re2", re2, "oof_re2_event_grouped_5fold"),
        ("re3", re3, "zero_shot_re2_to_re3"),
    ):
        sub = m27[m27["table"] == tbl_name][[*keys, "p_m27b", "p_m27a", "p_m5e_v3"]]
        merged = frame[keep].merge(sub, on=keys, how="left")
        assert len(merged) == len(frame) and merged["p_m27b"].notna().all()
        merged["prob_calibrated"] = merged["p_m27b"].astype("float64")
        merged["conf_prob_calibrated"] = merged["p_m27a"].astype("float64")
        merged["score_source"] = src
        oof_parts.append(merged)
    all_oof = pd.concat(oof_parts, ignore_index=True)

    # 2. Fit pooled full-RE2 core artifacts for ordering (78f) and confidence (85f).
    y_re2 = re2["_label"].to_numpy(dtype="int64")
    g_re2 = re2["_group"].to_numpy()
    x_ord = re2[order_features].to_numpy(dtype="float64")
    x_cnf = re2[conf_features].to_numpy(dtype="float64")

    order_lgbm = _make_lgbm_clf(CFG).fit(x_ord, y_re2)
    order_ranker = PlattCalibratedRanker.fit(re2, order_features, CFG)
    order_lr = _fit_calibrated_lr(x_ord, y_re2, g_re2, CFG)

    conf_lgbm = _make_lgbm_clf(CFG).fit(x_cnf, y_re2)
    conf_ranker = PlattCalibratedRanker.fit(re2, conf_features, CFG)
    conf_lr = _fit_calibrated_lr(x_cnf, y_re2, g_re2, CFG)

    gate_full = SchemaKnnShiftGate.fit(re2, k=5, quantile=0.95)

    V4_DIR.mkdir(parents=True, exist_ok=True)
    oof_p = V4_DIR / "oof_predictions.parquet"
    # Keep pooled_re2_lgbm.joblib alias for attribution.py TreeSHAP compatibility.
    lgb_compat_p = V4_DIR / "pooled_re2_lgbm.joblib"
    ord_rnk_p = V4_DIR / "order_ranker.joblib"
    ord_lr_p = V4_DIR / "order_platt_lr.joblib"
    cnf_lgb_p = V4_DIR / "conf_lgbm.joblib"
    cnf_rnk_p = V4_DIR / "conf_ranker.joblib"
    cnf_lr_p = V4_DIR / "conf_platt_lr.joblib"
    ref_p = V4_DIR / "schema_knn_ref_z.npy"

    all_oof.to_parquet(oof_p, index=False)
    joblib.dump(order_lgbm, lgb_compat_p)
    joblib.dump(order_ranker, ord_rnk_p)
    joblib.dump(order_lr, ord_lr_p)
    joblib.dump(conf_lgbm, cnf_lgb_p)
    joblib.dump(conf_ranker, cnf_rnk_p)
    joblib.dump(conf_lr, cnf_lr_p)
    np.save(ref_p, gate_full.ref_z)

    sha_map = {
        p.name: sha256_file(p)
        for p in (oof_p, lgb_compat_p, ord_rnk_p, ord_lr_p, cnf_lgb_p, cnf_rnk_p, cnf_lr_p, ref_p)
    }
    manifest: dict[str, Any] = {
        "model_version": MODEL_VERSION,
        "architecture": "decoupled_order_drop7_rel_78f__conf_keep7_rel_85f",
        "blend_policy": (
            "in_domain=0.25*(lgbm+lambdarank+platt_lr+listwise); "
            "shifted_q95=(lgbm+lambdarank+listwise)/3"
        ),
        "log_feature_version": "logs_v1.2.0",
        "min_jsd_window_count": 10,
        "recommended_min_top_score": float(prim["thr_order"]),
        "recommended_conf_min_top_score": float(prim["thr_conf"]),
        "quiet_calibrated_min_top_score": QUIET_CALIBRATED_MIN_TOP_SCORE,
        "schema_knn_gate": gate_full.to_dict(),
        # attribution.py reads shared_e6_features alongside pooled_re2_lgbm.joblib (order_lgbm).
        "shared_e6_features": order_features,
        "order_features": order_features,
        "conf_features": conf_features,
        "artifact_sha256": sha_map,
    }
    (V4_DIR / "manifest.json").write_text(
        json.dumps(manifest, indent=2) + "\n", encoding="utf-8", newline="\n"
    )

    report: dict[str, Any] = {
        "experiment_id": "exp_m5_prod_oof_serving_bundle_v4",
        "model_version": MODEL_VERSION,
        "dataset_name": "RE2-OB,RE2-SS,RE2-TT,RE3-OB,RE3-SS,RE3-TT",
        "incident_count": int(all_oof["incident_id"].nunique()),
        "generated_at_utc": datetime.now(tz=UTC).isoformat().replace("+00:00", "Z"),
        "source_experiment": "exp_m28_decoupled_gate_v1",
        "order_feature_count": len(order_features),
        "conf_feature_count": len(conf_features),
        "recommended_min_top_score": float(prim["thr_order"]),
        "recommended_conf_min_top_score": float(prim["thr_conf"]),
        "quiet_calibrated_min_top_score": QUIET_CALIBRATED_MIN_TOP_SCORE,
        "re2_lofo_270_acc_at_1": m28["m27b_re2_lofo_270"],
        "accuracy": prim["acc"],
        "gates": prim["gates"],
        "artifact_sha256": sha_map,
        "runtime_seconds": round(time.perf_counter() - t0, 3),
    }
    OUT_JSON.parent.mkdir(parents=True, exist_ok=True)
    OUT_JSON.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(
        f"Built {V4_DIR}/ in {report['runtime_seconds']}s | "
        f"incidents={report['incident_count']} | "
        f"thr_order={report['recommended_min_top_score']} "
        f"thr_conf={report['recommended_conf_min_top_score']}"
    )


if __name__ == "__main__":
    main()
