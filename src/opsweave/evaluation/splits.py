"""Deterministic incident-grouped split builder and leakage auditor."""

from __future__ import annotations

import hashlib
import json

from sklearn.model_selection import GroupKFold

from opsweave.schemas.canonical import IncidentCase


def _assign_group_folds(
    incident_ids: list[str],
    groups: list[str],
    n_splits: int,
    seed: int,
) -> dict[str, int]:
    """Deterministically assign incident IDs to folds with strict group isolation."""
    unique_groups = sorted(set(groups))
    if len(unique_groups) < n_splits:
        msg = f"Cannot build {n_splits} folds from only {len(unique_groups)} unique groups"
        raise ValueError(msg)

    # Deterministic group permutation before GroupKFold so fold assignment respects seed
    ranked_groups = sorted(
        unique_groups,
        key=lambda g: hashlib.sha256(f"{seed}|{g}".encode()).hexdigest(),
    )
    remap = {g: f"g_{i:04d}" for i, g in enumerate(ranked_groups)}
    remapped = [remap[g] for g in groups]

    gkf = GroupKFold(n_splits=n_splits)
    folds: dict[str, int] = {}
    for fold_idx, (_, test_idx) in enumerate(gkf.split(incident_ids, groups=remapped)):
        for idx in test_idx:
            folds[incident_ids[int(idx)]] = fold_idx

    assert_no_group_overlap(incident_ids, groups, folds)
    return folds


def assert_no_group_overlap(
    incident_ids: list[str],
    groups: list[str],
    folds: dict[str, int],
) -> None:
    """Raise AssertionError if any group appears in more than one CV fold."""
    group_to_folds: dict[str, set[int]] = {}
    for inc_id, grp in zip(incident_ids, groups, strict=True):
        if inc_id not in folds:
            msg = f"Incident {inc_id} missing from fold assignment"
            raise AssertionError(msg)
        group_to_folds.setdefault(grp, set()).add(folds[inc_id])
    leaks = {g: sorted(fs) for g, fs in group_to_folds.items() if len(fs) > 1}
    if leaks:
        msg = f"Data leakage detected: groups span multiple folds: {leaks}"
        raise AssertionError(msg)


def build_split_manifest(
    incidents: list[IncidentCase],
    *,
    n_splits: int = 5,
    seed: int = 42,
) -> dict[str, object]:
    """Create reproducible grouped CV manifests for event, fault, and service holdouts."""
    ordered = sorted(incidents, key=lambda inc: inc.incident_id)
    ids = [inc.incident_id for inc in ordered]
    schemes = {
        "event_grouped": [inc.split_group_event for inc in ordered],
        "leave_one_fault_out": [inc.split_group_fault for inc in ordered],
        "leave_one_service_out": [inc.split_group_service for inc in ordered],
    }

    split_data: dict[str, object] = {}
    for name, groups in schemes.items():
        n_eff = min(n_splits, len(set(groups)))
        folds = _assign_group_folds(ids, groups, n_splits=n_eff, seed=seed)
        split_data[name] = {
            "n_splits": n_eff,
            "n_groups": len(set(groups)),
            "folds": folds,
        }

    digest_payload = json.dumps(split_data, sort_keys=True).encode("utf-8")
    return {
        "seed": seed,
        "incident_count": len(ordered),
        "split_hash_sha256": hashlib.sha256(digest_payload).hexdigest().upper(),
        "schemes": split_data,
    }
