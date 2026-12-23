"""CLI: extract RE2-OB multimodal features and run E1-E6 & E11 ablations."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from opsweave.common.logging import configure_logging
from opsweave.config.settings import EvaluationConfig
from opsweave.fusion.multimodal_runner import (
    extract_re2ob_multimodal_features,
    run_re2ob_ablations,
)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--raw-dir", type=Path, default=Path("data/raw/rcaeval_re2ob_rep1"))
    parser.add_argument("--out-dir", type=Path, default=Path("experiments/fusion/re2ob_rep1_v1"))
    parser.add_argument("--no-drain3", action="store_true")
    parser.add_argument("--max-cases", type=int, default=None)
    parser.add_argument("--experiment-id", type=str, default="exp_re2ob_full_multimodal_v1")
    args = parser.parse_args()
    configure_logging()
    cfg = EvaluationConfig(
        experiment_id=args.experiment_id,
        data_config=Path("configs/data/rcaeval_re2ob_rep1.yaml"),
        processed_dir=Path("data/processed/rcaeval_re2ob_rep1"),
        output_dir=args.out_dir,
        artifacts_dir=Path("artifacts/re2ob_rep1_v1"),
    )
    df, meta = extract_re2ob_multimodal_features(
        raw_dir=args.raw_dir,
        source_dataset="RE2-OB",
        system_id="ob",
        detector_params=cfg.detector_params,
        out_dir=args.out_dir,
        seed=cfg.random_seed,
        use_drain3=not args.no_drain3,
        max_cases=args.max_cases,
    )
    rep = run_re2ob_ablations(df, meta, cfg, args.out_dir)
    print(json.dumps({"case_count": meta["case_count"], "feature_counts": rep["feature_counts"]}))


if __name__ == "__main__":
    main()
