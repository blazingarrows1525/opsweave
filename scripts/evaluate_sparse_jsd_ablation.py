"""Ablation: sparse-count JSD saturation on fault-free vs faulty RE2/RE3 windows."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.metrics import roc_auc_score

OUT = Path("experiments/evaluation/sparse_jsd_ablation_v1/results.json")
PLACEBO = Path("experiments/evaluation/e12_offline_multimodal_no_fault_v1/placebo_features.parquet")
RUNS = ("re2ob_full_v1", "re2ss_full_v1", "re2tt_full_v1", "re3ob_v1", "re3ss_v1", "re3tt_v1")
MIN_COUNTS = (0, 5, 10, 20)


def _incident_max_jsd(df: pd.DataFrame, min_cnt: int) -> pd.Series:
    if min_cnt == 0:
        return df.groupby("incident_id")["log_template_jsd"].max()
    ok = (df["log_norm_count"] >= min_cnt) & (df["log_fault_count"] >= min_cnt)
    masked = df["log_template_jsd"].where(ok, 0.0)
    return masked.groupby(df["incident_id"]).max()


def main() -> None:
    pf = pd.read_parquet(PLACEBO)
    ff = pd.concat(
        [
            pd.read_parquet(Path("experiments/fusion") / r / "multimodal_features.parquet").assign(
                dataset=lambda d: d["incident_id"].astype(str).str.split(":").str[0]
            )
            for r in RUNS
        ],
        ignore_index=True,
    )
    results: dict[str, object] = {}
    for ds in sorted(pf["dataset"].unique()):
        p_ds = pf[pf["dataset"] == ds]
        f_ds = ff[ff["dataset"] == ds]
        ds_rows: list[dict[str, object]] = []
        for mc in MIN_COUNTS:
            ps = _incident_max_jsd(p_ds, mc)
            fs = _incident_max_jsd(f_ds, mc)
            y = np.concatenate([np.zeros(len(ps)), np.ones(len(fs))])
            sc = np.concatenate([ps.to_numpy(dtype="float64"), fs.to_numpy(dtype="float64")])
            auroc = float(roc_auc_score(y, sc)) if len(set(sc.tolist())) > 1 else 0.5
            sat_rate = float((ps >= 0.999).mean())
            ds_rows.append(
                {
                    "min_count_per_window": mc,
                    "placebo_n": len(ps),
                    "faulty_n": len(fs),
                    "placebo_saturated_rate": round(sat_rate, 4),
                    "placebo_p95": round(float(np.quantile(ps, 0.95)), 4),
                    "faulty_median": round(float(np.median(fs)), 4),
                    "auroc_healthy_vs_faulty": round(auroc, 4),
                }
            )
        results[ds] = ds_rows

    # Pooled across all 6 suites
    pooled_rows: list[dict[str, object]] = []
    for mc in MIN_COUNTS:
        ps = _incident_max_jsd(pf, mc)
        fs = _incident_max_jsd(ff, mc)
        y = np.concatenate([np.zeros(len(ps)), np.ones(len(fs))])
        sc = np.concatenate([ps.to_numpy(dtype="float64"), fs.to_numpy(dtype="float64")])
        auroc = float(roc_auc_score(y, sc)) if len(set(sc.tolist())) > 1 else 0.5
        pooled_rows.append(
            {
                "min_count_per_window": mc,
                "placebo_n": len(ps),
                "faulty_n": len(fs),
                "placebo_saturated_rate": round(float((ps >= 0.999).mean()), 4),
                "placebo_p95": round(float(np.quantile(ps, 0.95)), 4),
                "faulty_median": round(float(np.median(fs)), 4),
                "auroc_healthy_vs_faulty": round(auroc, 4),
            }
        )

    report = {
        "experiment_id": "exp_sparse_jsd_ablation_v1",
        "generated_at_utc": datetime.now(tz=UTC).isoformat().replace("+00:00", "Z"),
        "dataset_name": "RE2-OB,RE2-SS,RE2-TT,RE3-OB,RE3-SS,RE3-TT",
        "incident_count": int(pf["incident_id"].nunique() + ff["incident_id"].nunique()),
        "pooled": pooled_rows,
        "by_suite": results,
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print("Pooled sparse-JSD ablation:")
    for r in pooled_rows:
        print(" ", r)
    for ds, rows in results.items():
        r0, r3 = rows[0], rows[-1]
        print(
            f"Suite {ds}: min0={r0['auroc_healthy_vs_faulty']} "
            f"(sat={r0['placebo_saturated_rate']}) -> "
            f"min20={r3['auroc_healthy_vs_faulty']} "
            f"(sat={r3['placebo_saturated_rate']})"
        )


if __name__ == "__main__":
    main()
