"""CLI: extract RCAEval RE2/RE3 multimodal features and run E1-E6 & E11 ablations."""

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
    parser.add_argument("--raw-dir", type=Path, required=True)
    parser.add_argument("--out-dir", type=Path, required=True)
    parser.add_argument("--source-dataset", type=str, default="RE2-OB")
    parser.add_argument("--system-id", type=str, default="ob")
    parser.add_argument("--data-config", type=Path, default=Path("configs/data/rcaeval_re2ob.yaml"))
    parser.add_argument("--no-drain3", action="store_true")
    parser.add_argument("--max-cases", type=int, default=None)
    parser.add_argument("--experiment-id", type=str, required=True)
    args = parser.parse_args()
    configure_logging()
    cfg = EvaluationConfig(
        experiment_id=args.experiment_id,
        data_config=args.data_config,
        processed_dir=Path("data/processed")
        / f"rcaeval_{args.source_dataset.lower().replace('-', '')}",
        output_dir=args.out_dir,
        artifacts_dir=Path("artifacts") / args.out_dir.name,
    )
    df, meta = extract_re2ob_multimodal_features(
        raw_dir=args.raw_dir,
        source_dataset=args.source_dataset,
        system_id=args.system_id,
        detector_params=cfg.detector_params,
        out_dir=args.out_dir,
        seed=cfg.random_seed,
        use_drain3=not args.no_drain3,
        max_cases=args.max_cases,
    )
    rep = run_re2ob_ablations(df, meta, cfg, args.out_dir)
    print(
        json.dumps(
            {
                "dataset": args.source_dataset,
                "case_count": meta["case_count"],
                "cases_with_logs": meta["cases_with_logs"],
                "cases_with_traces": meta["cases_with_traces"],
                "extract_seconds": meta["extract_seconds"],
                "feature_counts": rep["feature_counts"],
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
