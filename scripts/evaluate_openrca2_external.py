"""Milestone 21: score OpenRCA 2.0 with what exists today, then with a retrained challenger.

The rules are fixed in docs/experiment_reports/milestone_21_openrca2_external_test.md.
Part 1 changes no model. Part 2 trains challenger C1 (same recipe, RE2 plus OpenRCA 2.0).
Part 3 is exploratory: it was added after the results of parts 1 and 2 were known.
"""

from __future__ import annotations

import argparse
import json
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import joblib
import numpy as np
import pandas as pd
from sklearn.model_selection import GroupKFold

from build_m5_prod_v3_bundle import (
    PLACEBO_PATH,
    RE2_SPECS,
    RE3_SPECS,
    _eval_rule_a,
    _mask_jsd,
    _quiet_thr,
)
from opsweave.config.settings import EvaluationConfig
from opsweave.evaluation.metrics import rank_candidates
from opsweave.evaluation.no_fault import wilson_interval
from opsweave.evaluation.runner import _fit_calibrated_lr, _make_lgbm_clf
from opsweave.evaluation.splits import assert_no_group_overlap
from opsweave.fusion.m5c_hybrid import _train_predict_listwise_fold
from opsweave.fusion.neural_ranker import _modality_split_cols
from opsweave.fusion.shift_gate import SchemaKnnShiftGate
from opsweave.ingestion.openrca2.converter import CODE_FAULTS
from opsweave.ingestion.openrca2.downloader import REVISION
from opsweave.verification.verifier import evaluate_evidence_sufficiency

OUT = Path("experiments/evaluation/openrca2_external_v1")
BUNDLE = Path("artifacts/m5_prod_v3")
CURRENT, CHALLENGER, UPLOAD = "p_current", "p_c1", "upload_score"
CFG = EvaluationConfig(
    experiment_id="exp_openrca2_external_v1",
    data_config=Path("configs/data/rcaeval_re2ob.yaml"),
    processed_dir=Path("data/processed/rcaeval_re2ob"),
    output_dir=OUT,
    artifacts_dir=BUNDLE,
    cv_folds=5,
    random_seed=42,
)
Scorer = Callable[[pd.DataFrame], np.ndarray]


def _root_of(group: pd.DataFrame) -> str:
    if "_root" in group.columns and isinstance(group["_root"].iloc[0], str):
        return str(group["_root"].iloc[0])
    return str(group.loc[group["_label"] == 1, "candidate_service_id"].iloc[0])


def per_case(df: pd.DataFrame, column: str) -> pd.DataFrame:
    """One row per incident. A root that is not among the candidates is a miss, not skipped."""
    rows = []
    for incident_id, group in df.groupby("incident_id", sort=True):
        names = group["candidate_service_id"].astype(str)
        ranked = [s for s, _ in rank_candidates(dict(zip(names, group[column], strict=True)))]
        root = _root_of(group)
        rank = ranked.index(root) + 1 if root in ranked else None
        rows.append(
            {
                "incident_id": incident_id,
                "suite": group["_suite"].iloc[0],
                "fault": str(group["_fault"].iloc[0]),
                "candidates": len(ranked),
                "found": rank is not None,
                "hit1": float(rank == 1),
                "hit3": float(rank is not None and rank <= 3),
                "rr": 1.0 / rank if rank else 0.0,
            }
        )
    return pd.DataFrame(rows).set_index("incident_id")


def summary(cases: pd.DataFrame) -> dict[str, Any]:
    hits, n = int(cases["hit1"].sum()), len(cases)
    return {
        "n": n,
        "acc_at_1": round(hits / n, 4),
        "acc_at_1_ci95": wilson_interval(hits, n),
        "acc_at_3": round(float(cases["hit3"].mean()), 4),
        "mrr": round(float(cases["rr"].mean()), 4),
        "chance_at_1": round(float((1 / cases["candidates"]).mean()), 4),
        "root_missing_from_candidates": int((~cases["found"]).sum()),
    }


def breakdown(cases: pd.DataFrame) -> dict[str, Any]:
    code = cases["fault"].isin(CODE_FAULTS)
    return {
        "all": summary(cases),
        "code_faults": summary(cases[code]),
        "other_faults": summary(cases[~code]),
        "by_system": {str(k): summary(g) for k, g in cases.groupby("suite")},
        "by_fault": {str(k): summary(g) for k, g in cases.groupby("fault")},
    }


def paired_difference(new: pd.DataFrame, old: pd.DataFrame) -> dict[str, Any]:
    diff = (new["hit1"] - old["hit1"].reindex(new.index)).to_numpy()
    rng = np.random.default_rng(42)
    means = rng.choice(diff, size=(10_000, len(diff)), replace=True).mean(axis=1)
    return {
        "n": len(diff),
        "acc_at_1_change": round(float(diff.mean()), 4),
        "ci95": [round(float(q), 4) for q in np.quantile(means, [0.025, 0.975])],
        "newly_right": int((diff > 0).sum()),
        "newly_wrong": int((diff < 0).sum()),
    }


def load_tables(features: list[str]) -> dict[str, pd.DataFrame]:
    def rcaeval(specs: Any) -> pd.DataFrame:
        frames = [
            pd.read_parquet(base / "multimodal_features.parquet").assign(_suite=name)
            for name, base in specs
        ]
        return pd.concat(frames, ignore_index=True)

    placebo = pd.read_parquet(PLACEBO_PATH).assign(_label=0, _fault="none")
    placebo["_suite"] = placebo["dataset"].astype(str)
    orca = pd.read_parquet(OUT / "features.parquet")
    old = placebo["_suite"].str.startswith("RE2")
    tables = {
        "re2": rcaeval(RE2_SPECS),
        "re3": rcaeval(RE3_SPECS),
        "re2_healthy": placebo[old],
        "re3_healthy": placebo[~old],
        "orca": orca[~orca["_placebo"]],
        "orca_healthy": orca[orca["_placebo"]],
    }
    ready = {}
    for name, table in tables.items():
        frame = _mask_jsd(table, 10).reset_index(drop=True)
        for column in features:
            if column not in frame.columns:
                frame[column] = 0.0
        frame[features] = frame[features].fillna(0.0)
        if "_event_group" in frame.columns:
            frame["_group"] = frame["_suite"].astype(str) + "::" + frame["_event_group"].astype(str)
        ready[name] = frame
    return ready


def _listwise(train: pd.DataFrame, test: pd.DataFrame, features: list[str]) -> np.ndarray:
    columns = sorted({*features, "incident_id", "candidate_service_id", "_label"})
    split = _modality_split_cols([*features, "incident_id", "candidate_service_id", "_label"])
    scores, _ = _train_predict_listwise_fold(
        train[columns].reset_index(drop=True), test[columns].reset_index(drop=True), split
    )
    return np.asarray(scores, dtype="float64")


def fit_recipe(train: pd.DataFrame, features: list[str], *, stored: bool = False) -> Scorer:
    """The recipe of the current ranker. ``stored`` uses its saved parts where they exist."""
    if stored:
        manifest = json.loads((BUNDLE / "manifest.json").read_text(encoding="utf-8"))
        trees = joblib.load(BUNDLE / "pooled_re2_lgbm.joblib")
        linear = joblib.load(BUNDLE / "pooled_re2_platt_lr.joblib")
        gate = SchemaKnnShiftGate.from_arrays(
            manifest["schema_knn_gate"], np.load(BUNDLE / "schema_knn_ref_z.npy")
        )
    else:
        x = train[features].to_numpy(dtype="float64")
        y = train["_label"].to_numpy(dtype="int64")
        trees = _make_lgbm_clf(CFG).fit(x, y)
        linear = _fit_calibrated_lr(x, y, train["_group"].to_numpy(), CFG)
        gate = SchemaKnnShiftGate.fit(train, k=5, quantile=0.95)

    def score(test: pd.DataFrame) -> np.ndarray:
        x_test = test[features].to_numpy(dtype="float64")
        shifted = gate.score_incidents(test)
        return gate.blend_probabilities(
            p_lgbm=np.asarray(trees.predict_proba(x_test), dtype="float64")[:, 1],
            p_platt_lr=np.asarray(linear.predict_proba(x_test), dtype="float64")[:, 1],
            p_listwise=_listwise(train, test, features),
            is_shifted=np.asarray([shifted[str(i)][1] for i in test["incident_id"]], dtype=bool),
        )

    return score


def folds_by_group(df: pd.DataFrame, group: pd.Series) -> dict[str, int]:
    meta = pd.DataFrame({"id": df["incident_id"].astype(str), "group": group.astype(str)})
    meta = meta.drop_duplicates().sort_values("id")
    ids, groups = meta["id"].tolist(), meta["group"].tolist()
    fold_of: dict[str, int] = {}
    for fold, (_, test) in enumerate(GroupKFold(n_splits=CFG.cv_folds).split(ids, groups=groups)):
        fold_of |= {ids[int(i)]: fold for i in test}
    assert_no_group_overlap(ids, groups, fold_of)
    return fold_of


def cross_validate(
    faulty: pd.DataFrame,
    healthy: pd.DataFrame,
    extra_train: pd.DataFrame | None,
    fold_of: dict[str, int],
    features: list[str],
) -> tuple[np.ndarray, np.ndarray]:
    """Score every window, faulty and healthy, with a model that never saw its group."""
    fold = faulty["incident_id"].map(fold_of).to_numpy()
    healthy_fold = healthy["incident_id"].str.removesuffix(":placebo").map(fold_of).to_numpy()
    p_faulty, p_healthy = np.zeros(len(faulty)), np.zeros(len(healthy))
    for f in range(CFG.cv_folds):
        parts = [faulty[fold != f]] + ([extra_train] if extra_train is not None else [])
        test = pd.concat([faulty[fold == f], healthy[healthy_fold == f]], ignore_index=True)
        scores = fit_recipe(pd.concat(parts, ignore_index=True), features)(test)
        split = int((fold == f).sum())
        p_faulty[fold == f] = scores[:split]
        p_healthy[healthy_fold == f] = scores[split:]
        print(f"  fold {f + 1}/{CFG.cv_folds}", flush=True)
    return p_faulty, p_healthy


def upload_gate(df: pd.DataFrame, *, healthy: bool) -> dict[str, Any]:
    """How often the product names a culprit for an upload, and how often it is right."""
    named = right = 0
    for _, group in df.groupby("incident_id", sort=True):
        names = group["candidate_service_id"].astype(str)
        ranked = rank_candidates(dict(zip(names, group[UPLOAD], strict=True)))
        present = ["metrics"]
        present += [m for m in ("logs", "traces") if float(group[f"has_{m}"].max()) > 0]
        decision = evaluate_evidence_sufficiency(
            ranked_candidates=ranked,
            modalities_present=present,
            supporting_signal_count=len(present),
            contradiction_count=0,
            incident_exceedance=float(group["upload_exceedance"].max()),
            score_is_calibrated=False,
        )
        if decision.status == "SUPPORTED_HYPOTHESIS":
            named += 1
            right += int(not healthy and ranked[0][0] == _root_of(group))
    n = int(df["incident_id"].nunique())
    out: dict[str, Any] = {"n": n, "supported": named, "rate": round(named / n, 4)}
    out["ci95"] = wilson_interval(named, n)
    if not healthy:
        out["acc1_when_answered"] = round(right / named, 4) if named else None
    return out


def gates(tables: dict[str, pd.DataFrame], column: str, threshold: float) -> dict[str, Any]:
    return {
        name: _eval_rule_a(table, column, threshold, is_placebo=name.endswith("healthy"))
        for name, table in tables.items()
        if column in table.columns
    } | {"min_top_score": threshold}


def save(name: str, report: dict[str, Any]) -> None:
    head = {
        "experiment_id": f"{CFG.experiment_id}_{name}",
        "generated_at_utc": datetime.now(tz=UTC).isoformat().replace("+00:00", "Z"),
        "dataset": f"anon-ops/ops-lite@{REVISION}",
    }
    text = json.dumps(head | report, indent=2) + "\n"
    (OUT / f"{name}.json").write_text(text, encoding="utf-8", newline="\n")


def part_one(tables: dict[str, pd.DataFrame], features: list[str]) -> None:
    manifest = json.loads((BUNDLE / "manifest.json").read_text(encoding="utf-8"))
    current = fit_recipe(tables["re2"], features, stored=True)
    # One call for everything: the listwise part is trained once per call.
    names = ["re3", "re3_healthy", "orca", "orca_healthy"]
    columns = [*features, "incident_id", "candidate_service_id", "_label"]
    scores = current(pd.concat([tables[n][columns] for n in names], ignore_index=True))
    at = 0
    for name in names:
        tables[name][CURRENT] = scores[at : at + len(tables[name])]
        at += len(tables[name])
    stored = pd.read_parquet(BUNDLE / "oof_predictions.parquet")
    keys = ["incident_id", "candidate_service_id"]
    both = tables["re3"].merge(stored[[*keys, "prob_calibrated"]], on=keys)
    orca = tables["orca"]
    save(
        "part1_existing",
        {
            "reproduction_on_re3": {
                "acc_at_1_now": summary(per_case(tables["re3"], CURRENT))["acc_at_1"],
                "acc_at_1_stored": summary(per_case(both, "prob_calibrated"))["acc_at_1"],
                "largest_probability_gap": round(
                    float((both[CURRENT] - both["prob_calibrated"]).abs().max()), 6
                ),
            },
            "current_ranker": breakdown(per_case(orca, CURRENT)),
            "upload_formula": breakdown(per_case(orca, UPLOAD)),
            "strongest_metric_change_only": breakdown(per_case(orca, "cusum_max")),
            "current_minus_upload": paired_difference(
                per_case(orca, CURRENT), per_case(orca, UPLOAD)
            ),
            "gate_current_ranker": gates(
                {n: tables[n] for n in ("orca", "orca_healthy")},
                CURRENT,
                float(manifest["recommended_min_top_score"]),
            ),
            "gate_upload_formula": {
                "orca": upload_gate(orca, healthy=False),
                "orca_healthy": upload_gate(tables["orca_healthy"], healthy=True),
            },
        },
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--part", type=int, choices=(1, 2, 3), required=True)
    args = parser.parse_args()
    manifest = json.loads((BUNDLE / "manifest.json").read_text(encoding="utf-8"))
    features = [str(f) for f in manifest["shared_e6_features"]]
    tables = load_tables(features)
    {1: part_one, 2: part_two, 3: part_three}[args.part](tables, features)


def part_two(tables: dict[str, pd.DataFrame], features: list[str]) -> None:
    re2, orca = tables["re2"], tables["orca"]
    re2_folds = folds_by_group(re2, re2["_group"])
    orca_folds = folds_by_group(orca, orca["_root"])
    names = ["re3", "re3_healthy", "orca", "orca_healthy"]
    columns = [*features, "incident_id", "candidate_service_id", "_label"]

    print("current recipe, RE2 folds")
    re2[CURRENT], tables["re2_healthy"][CURRENT] = cross_validate(
        re2, tables["re2_healthy"], None, re2_folds, features
    )
    scores = fit_recipe(re2, features, stored=True)(
        pd.concat([tables[n][columns] for n in names], ignore_index=True)
    )
    at = 0
    for name in names:
        tables[name][CURRENT] = scores[at : at + len(tables[name])]
        at += len(tables[name])

    print("challenger C1, RE2 folds")
    re2[CHALLENGER], tables["re2_healthy"][CHALLENGER] = cross_validate(
        re2, tables["re2_healthy"], orca, re2_folds, features
    )
    print("challenger C1, OpenRCA 2.0 folds")
    orca[CHALLENGER], tables["orca_healthy"][CHALLENGER] = cross_validate(
        orca, tables["orca_healthy"], re2, orca_folds, features
    )
    both = pd.concat([re2, orca], ignore_index=True)
    names = ["re3", "re3_healthy"]
    scores = fit_recipe(both, features)(
        pd.concat([tables[n][columns] for n in names], ignore_index=True)
    )
    tables["re3"][CHALLENGER] = scores[: len(tables["re3"])]
    tables["re3_healthy"][CHALLENGER] = scores[len(tables["re3"]) :]

    cases = {
        model: {name: per_case(tables[name], model) for name in ("re2", "re3", "orca")}
        for model in (CURRENT, CHALLENGER)
    }
    for by_table in cases.values():
        orca_cases = by_table["orca"]
        code = orca_cases[orca_cases["fault"].isin(CODE_FAULTS)]
        by_table["code_faults"] = pd.concat([by_table["re3"], code])
        by_table["orca_code_faults"] = code
    change = {
        name: paired_difference(cases[CHALLENGER][name], cases[CURRENT][name])
        for name in cases[CURRENT]
    }
    gate = {
        model: gates(tables, model, _quiet_thr(tables["re2_healthy"], model))
        for model in (CURRENT, CHALLENGER)
    }
    healthy = ("re2_healthy", "re3_healthy", "orca_healthy")
    checks = {
        "code_faults_better": change["code_faults"]["ci95"][0] > 0,
        "old_test_not_worse": change["re2"]["acc_at_1_change"] >= -0.01,
        "false_alarms_not_higher": all(
            gate[CHALLENGER][n]["rate"] <= gate[CURRENT][n]["rate"] for n in healthy
        ),
    }
    keep = ["incident_id", "candidate_service_id", "_label", "_fault", "_suite"]
    scored = [
        tables[n][[*keep, CURRENT, CHALLENGER]].assign(table=n)
        for n in ("re2", "re3", "orca", *healthy)
    ]
    pd.concat(scored, ignore_index=True).to_parquet(OUT / "part2_scores.parquet", index=False)
    save(
        "part2_challenger_c1",
        {
            "acc": {m: {n: summary(c) for n, c in t.items()} for m, t in cases.items()},
            "orca_breakdown_c1": breakdown(cases[CHALLENGER]["orca"]),
            "c1_minus_current": change,
            "gates": gate,
            "promotion_checks": checks,
            "promoted": all(checks.values()),
        },
    )


def part_three(tables: dict[str, pd.DataFrame], features: list[str]) -> None:
    """Leave a whole system out, for C1 and for its tree model alone (no neural part)."""
    re2, orca, healthy = tables["re2"], tables["orca"], tables["orca_healthy"]
    trees_only = "p_trees_only"
    for table in (orca, healthy):
        table[CHALLENGER] = 0.0
        table[trees_only] = 0.0
    for system in sorted(orca["_suite"].unique()):
        train = pd.concat([re2, orca[orca["_suite"] != system]], ignore_index=True)
        rows, quiet = orca["_suite"] == system, healthy["_suite"] == system
        test = pd.concat([orca[rows], healthy[quiet]], ignore_index=True)
        trees = _make_lgbm_clf(CFG).fit(
            train[features].to_numpy(dtype="float64"), train["_label"].to_numpy(dtype="int64")
        )
        scores = {
            CHALLENGER: fit_recipe(train, features)(test),
            trees_only: np.asarray(
                trees.predict_proba(test[features].to_numpy(dtype="float64")), dtype="float64"
            )[:, 1],
        }
        for name, values in scores.items():
            orca.loc[rows, name] = values[: int(rows.sum())]
            healthy.loc[quiet, name] = values[int(rows.sum()) :]
        print(f"  left out {system}", flush=True)
    upload = per_case(orca, UPLOAD)
    report: dict[str, Any] = {"note": "exploratory, designed after parts 1 and 2 were read"}
    for name in (CHALLENGER, trees_only):
        cases = per_case(orca, name)
        report[name] = {
            "whole_system_left_out": breakdown(cases),
            "minus_upload_formula": paired_difference(cases, upload),
            # The threshold is set on these same healthy windows, so this is optimistic.
            "answers_at_5_percent_false_alarms": _answers_at(orca, healthy, name, 0.05),
        }
    report["upload_formula_answers"] = _answers_at(orca, healthy, UPLOAD, 0.05)
    save("part3_unseen_system_exploratory", report)


def _answers_at(
    faulty: pd.DataFrame, healthy: pd.DataFrame, column: str, rate: float
) -> dict[str, Any]:
    """Name a culprit only above the score that ``rate`` of healthy windows exceed."""
    quiet = healthy.groupby("incident_id")[column].max().to_numpy()
    threshold = float(np.quantile(quiet, 1 - rate))
    top = faulty.groupby("incident_id")[column].max()
    answered = per_case(faulty, column).loc[top[top > threshold].index]
    return {
        "threshold": round(threshold, 4),
        "faults_answered": round(len(answered) / len(top), 4),
        "right_when_answered": round(float(answered["hit1"].mean()), 4) if len(answered) else None,
    }


if __name__ == "__main__":
    main()
