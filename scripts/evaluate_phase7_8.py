"""CLI: run Phase 7 retrieval benchmark, E7 historical RAG, and Phase 8 E8/E9 evaluation."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from opsweave.evaluation.agent_eval import run_phase7_phase8_evaluation


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--features",
        type=Path,
        default=Path("experiments/fusion/re2ob_full_v1/multimodal_features.parquet"),
    )
    parser.add_argument(
        "--edges",
        type=Path,
        default=Path("experiments/fusion/re2ob_full_v1/observed_edges.parquet"),
    )
    parser.add_argument(
        "--out", type=Path, default=Path("experiments/retrieval/phase7_8_eval_v1/results.json")
    )
    args = parser.parse_args()
    rep = run_phase7_phase8_evaluation(
        runbooks_dir=Path("docs/runbooks"),
        retrieval_benchmark_path=Path("tests/evaluation/retrieval_benchmark.json"),
        multimodal_features_path=args.features,
        observed_edges_path=args.edges,
        out_path=args.out,
    )
    print(
        json.dumps(
            {
                "experiment_id": rep["experiment_id"],
                "runtime_seconds": rep["runtime_seconds"],
                "E7": rep["E7_historical_retrieval_logo"],
                "E8": rep["E8_with_verifier_hallucination_probe"],
                "E9": rep["E9_without_verifier_hallucination_probe"],
                "abstention_probes": rep["abstention_probes"],
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
