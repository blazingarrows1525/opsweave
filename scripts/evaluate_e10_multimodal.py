"""CLI: cross-system multimodal transfer matrix (RE2-OB/SS/TT <-> RE3-OB/SS/TT)."""

from __future__ import annotations

import json
import time
from datetime import UTC, datetime
from pathlib import Path

import pandas as pd

from opsweave.config.settings import EvaluationConfig
from opsweave.fusion.ensemble import evaluate_m5a_transfer


def main() -> None:
    t0 = time.perf_counter()
    cfg = EvaluationConfig(
        experiment_id="exp_e10_multimodal_all_9_suites_v1",
        data_config=Path("configs/data/rcaeval_re2ob.yaml"),
        processed_dir=Path("data/processed/rcaeval_re2ob"),
        output_dir=Path("experiments/fusion/e10_multimodal_v1"),
        artifacts_dir=Path("artifacts/e10_multimodal_v1"),
    )
    suites = {
        "RE2-OB": pd.read_parquet("experiments/fusion/re2ob_full_v1/multimodal_features.parquet"),
        "RE2-SS": pd.read_parquet("experiments/fusion/re2ss_full_v1/multimodal_features.parquet"),
        "RE2-TT": pd.read_parquet("experiments/fusion/re2tt_full_v1/multimodal_features.parquet"),
        "RE3-OB": pd.read_parquet("experiments/fusion/re3ob_v1/multimodal_features.parquet"),
        "RE3-SS": pd.read_parquet("experiments/fusion/re3ss_v1/multimodal_features.parquet"),
        "RE3-TT": pd.read_parquet("experiments/fusion/re3tt_v1/multimodal_features.parquet"),
    }

    # Key scientific transfer regimes:
    # 1. Cross-system infra->infra (RE2-OB <-> RE2-SS <-> RE2-TT)
    # 2. Same-system infra->code (RE2-X -> RE3-X)
    # 3. Pooled 2-system RE2 -> held-out 3rd RE2 system (LOSO multimodal!)
    pairs = [
        ("RE2-OB", "RE2-SS"),
        ("RE2-OB", "RE2-TT"),
        ("RE2-SS", "RE2-OB"),
        ("RE2-SS", "RE2-TT"),
        ("RE2-TT", "RE2-OB"),
        ("RE2-TT", "RE2-SS"),
        ("RE2-OB", "RE3-OB"),
        ("RE2-SS", "RE3-SS"),
        ("RE2-TT", "RE3-TT"),
        ("RE2-OB", "RE3-TT"),
        ("RE2-TT", "RE3-OB"),
    ]
    pairwise: dict[str, object] = {}
    for src, dst in pairs:
        key = f"{src}_to_{dst}"
        res = evaluate_m5a_transfer(suites[src], suites[dst], cfg)
        pairwise[key] = res
        e1 = res["models"]["E1_lgbm"]["overall"]["acc_at_1"]  # type: ignore[index]
        e2 = res["models"]["E2_lgbm"]["overall"]["acc_at_1"]  # type: ignore[index]
        e6l = res["models"]["E6_lgbm"]["overall"]["acc_at_1"]  # type: ignore[index]
        e6p = res["models"]["E6_platt_lr"]["overall"]["acc_at_1"]  # type: ignore[index]
        g = res["models"]["M5A_modality_gated_e6p35"]["overall"]["acc_at_1"]  # type: ignore[index]
        print(
            f"{key:18s} E1={e1:.4f} E2={e2:.4f} E6_lgb={e6l:.4f} E6_plr={e6p:.4f} M5A_gate={g:.4f}"
        )

    # Pooled RE2 leave-one-system-out (2 systems train -> 1 unseen system test)
    loso_re2: dict[str, object] = {}
    for hold in ("RE2-OB", "RE2-SS", "RE2-TT"):
        tr = pd.concat(
            [suites[s] for s in ("RE2-OB", "RE2-SS", "RE2-TT") if s != hold], ignore_index=True
        )
        res = evaluate_m5a_transfer(tr, suites[hold], cfg)
        loso_re2[f"holdout_{hold}"] = res
        e1 = res["models"]["E1_lgbm"]["overall"]["acc_at_1"]  # type: ignore[index]
        e6l = res["models"]["E6_lgbm"]["overall"]["acc_at_1"]  # type: ignore[index]
        e6p = res["models"]["E6_platt_lr"]["overall"]["acc_at_1"]  # type: ignore[index]
        sb = res["models"]["M5A_soft_blend_e6"]["overall"]["acc_at_1"]  # type: ignore[index]
        print(f"LOSO_RE2 {hold:7s} E1={e1:.4f} E6_lgb={e6l:.4f} E6_plr={e6p:.4f} soft={sb:.4f}")

    # Pooled RE2 (all 270 infra cases) -> Pooled RE3 (all 90 code-fault cases)
    re2_all = pd.concat([suites["RE2-OB"], suites["RE2-SS"], suites["RE2-TT"]], ignore_index=True)
    re3_all = pd.concat([suites["RE3-OB"], suites["RE3-SS"], suites["RE3-TT"]], ignore_index=True)
    re2_to_re3_all = evaluate_m5a_transfer(re2_all, re3_all, cfg)
    print("Pooled RE2 (270) -> RE3 (90):")
    for m in (
        "E1_lgbm",
        "E2_lgbm",
        "E3_lgbm",
        "E6_lgbm",
        "E6_platt_lr",
        "M5A_soft_blend_e6",
        "M5A_modality_gated_e6p35",
        "M5A_topo_safe_gated",
    ):
        o = re2_to_re3_all["models"][m]["overall"]  # type: ignore[index]
        print(
            f"  {m:26s} acc1={o['acc_at_1']:.4f} acc3={o['acc_at_3']:.4f} "
            f"mrr={o['mrr']:.4f} bss={o['brier_skill_vs_const']:.4f} "
            f"ece={o['ece_10bin']:.4f}"
        )

    out = {
        "experiment_id": cfg.experiment_id,
        "generated_at_utc": datetime.now(tz=UTC).isoformat().replace("+00:00", "Z"),
        "dataset_name": "RE2-OB,RE2-SS,RE2-TT,RE3-OB,RE3-SS,RE3-TT",
        "incident_count": 360,
        "runtime_seconds": round(time.perf_counter() - t0, 3),
        "pairwise_transfer": pairwise,
        "leave_one_system_out_re2": loso_re2,
        "pooled_re2_to_re3": re2_to_re3_all,
    }
    out_p = cfg.output_dir / "results.json"
    out_p.parent.mkdir(parents=True, exist_ok=True)
    out_p.write_text(json.dumps(out, indent=2) + "\n", encoding="utf-8")
    print(f"Saved {out_p} in {out['runtime_seconds']}s")


if __name__ == "__main__":
    main()
