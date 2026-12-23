"""Compact Cross-Modal Gated MLP candidate ranker (Experiment M5B, optional PyTorch).

Uses per-modality linear+LayerNorm+GELU encoders for (metrics, logs, traces, topology),
modality-dropout training augmentation so absent traces/logs degrade gracefully, and a
learnable sigmoid gate conditioned on modality availability + summary signal energy.
"""

from __future__ import annotations

import time
from typing import Any

import numpy as np
import pandas as pd
from sklearn.metrics import brier_score_loss
from sklearn.model_selection import GroupKFold
from sklearn.preprocessing import RobustScaler

from opsweave.config.settings import EvaluationConfig
from opsweave.evaluation.metrics import (
    aggregate_ranking_metrics,
    expected_calibration_error,
    ranking_metrics_for_case,
)
from opsweave.evaluation.splits import assert_no_group_overlap
from opsweave.fusion.multimodal_runner import _feature_groups


def _modality_split_cols(columns: list[str]) -> dict[str, list[str]]:
    g = _feature_groups(columns)
    m = set(g["E1_metrics_only"])
    l_set = set(g["E2_logs_only"])
    t = set(g["E3_traces_only"])
    e6 = set(g["E6_all_plus_topology"])
    topo = sorted(e6 - m - l_set - t)
    return {
        "metrics": sorted(m),
        "logs": sorted(l_set),
        "traces": sorted(t),
        "topo": topo,
    }


def build_cross_modal_gated_mlp(dims: dict[str, int], hidden_dim: int = 32) -> Any:
    """Build shared modality-gated MLP encoder used by both M5B (BCE) and M5B-Listwise."""
    import torch
    from torch import nn

    class _SharedCrossModalGatedMLP(nn.Module):  # type: ignore[misc,unused-ignore]
        def __init__(self) -> None:
            super().__init__()
            self.enc_m = nn.Sequential(
                nn.Linear(dims["metrics"], hidden_dim),
                nn.LayerNorm(hidden_dim),
                nn.GELU(),
                nn.Dropout(0.15),
            )
            self.enc_l = nn.Sequential(
                nn.Linear(dims["logs"], hidden_dim),
                nn.LayerNorm(hidden_dim),
                nn.GELU(),
                nn.Dropout(0.15),
            )
            self.enc_t = nn.Sequential(
                nn.Linear(dims["traces"], hidden_dim),
                nn.LayerNorm(hidden_dim),
                nn.GELU(),
                nn.Dropout(0.15),
            )
            self.enc_g = nn.Sequential(
                nn.Linear(dims["topo"], hidden_dim),
                nn.LayerNorm(hidden_dim),
                nn.GELU(),
                nn.Dropout(0.15),
            )
            self.gate = nn.Sequential(nn.Linear(hidden_dim * 4, 4), nn.Sigmoid())
            self.head = nn.Sequential(
                nn.Linear(hidden_dim * 4, hidden_dim),
                nn.GELU(),
                nn.Dropout(0.15),
                nn.Linear(hidden_dim, 1),
            )

        def forward(
            self, xm: torch.Tensor, xl: torch.Tensor, xt: torch.Tensor, xg: torch.Tensor
        ) -> torch.Tensor:
            hm = self.enc_m(xm)
            hl = self.enc_l(xl)
            ht = self.enc_t(xt)
            hg = self.enc_g(xg)
            cat = torch.cat([hm, hl, ht, hg], dim=-1)
            gw = self.gate(cat)
            gated = torch.cat(
                [hm * gw[:, 0:1], hl * gw[:, 1:2], ht * gw[:, 2:3], hg * gw[:, 3:4]], dim=-1
            )
            out: torch.Tensor = self.head(gated).squeeze(-1)
            return out

    return _SharedCrossModalGatedMLP()


def _train_and_predict_torch_fold(
    tr_df: pd.DataFrame,
    te_df: pd.DataFrame,
    mod_cols: dict[str, list[str]],
    *,
    seeds: tuple[int, ...] = (42, 101, 202),
    epochs: int = 45,
    hidden_dim: int = 32,
    lr: float = 2e-3,
    modality_dropout: float = 0.25,
) -> tuple[np.ndarray, dict[str, Any]]:
    """Train a multi-seed CrossModalGatedMLP ensemble on one grouped fold."""
    import torch
    from torch import nn

    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    if device.type == "cuda":
        torch.cuda.reset_peak_memory_stats(device)

    scalers: dict[str, RobustScaler] = {}
    x_tr_parts: dict[str, np.ndarray] = {}
    x_te_parts: dict[str, np.ndarray] = {}
    dims: dict[str, int] = {}
    for k, cols in mod_cols.items():
        if not cols:
            x_tr_parts[k] = np.zeros((len(tr_df), 1), dtype="float32")
            x_te_parts[k] = np.zeros((len(te_df), 1), dtype="float32")
            dims[k] = 1
            continue
        sc = RobustScaler()
        tr_raw = np.nan_to_num(
            tr_df[cols].to_numpy(dtype="float64"), nan=0.0, posinf=0.0, neginf=0.0
        )
        te_raw = np.nan_to_num(
            te_df[cols].to_numpy(dtype="float64"), nan=0.0, posinf=0.0, neginf=0.0
        )
        x_tr_parts[k] = np.clip(sc.fit_transform(tr_raw), -10.0, 10.0).astype("float32")
        x_te_parts[k] = np.clip(sc.transform(te_raw), -10.0, 10.0).astype("float32")
        scalers[k] = sc
        dims[k] = x_tr_parts[k].shape[1]

    y_tr_np = tr_df["_label"].to_numpy(dtype="float32")
    # Compute inner positive class weight capped reasonably for stable calibration
    pos_rate = max(float(y_tr_np.mean()), 1e-4)
    pos_w = float(min(12.0, max(1.0, (1.0 - pos_rate) / pos_rate)))

    has_l_tr = (
        torch.tensor(tr_df["has_logs"].to_numpy(dtype="float32"), device=device).unsqueeze(-1)
        if "has_logs" in tr_df.columns
        else torch.ones((len(tr_df), 1), device=device)
    )
    has_t_tr = (
        torch.tensor(tr_df["has_traces"].to_numpy(dtype="float32"), device=device).unsqueeze(-1)
        if "has_traces" in tr_df.columns
        else torch.ones((len(tr_df), 1), device=device)
    )
    has_l_te = (
        torch.tensor(te_df["has_logs"].to_numpy(dtype="float32"), device=device).unsqueeze(-1)
        if "has_logs" in te_df.columns
        else torch.ones((len(te_df), 1), device=device)
    )
    has_t_te = (
        torch.tensor(te_df["has_traces"].to_numpy(dtype="float32"), device=device).unsqueeze(-1)
        if "has_traces" in te_df.columns
        else torch.ones((len(te_df), 1), device=device)
    )

    xm_tr = torch.tensor(x_tr_parts["metrics"], device=device)
    xl_tr = torch.tensor(x_tr_parts["logs"], device=device)
    xt_tr = torch.tensor(x_tr_parts["traces"], device=device)
    xg_tr = torch.tensor(x_tr_parts["topo"], device=device)
    y_tr = torch.tensor(y_tr_np, device=device)

    xm_te = torch.tensor(x_te_parts["metrics"], device=device)
    xl_te = torch.tensor(x_te_parts["logs"], device=device) * has_l_te
    xt_te = torch.tensor(x_te_parts["traces"], device=device) * has_t_te
    xg_te = torch.tensor(x_te_parts["topo"], device=device) * has_t_te

    preds_seeds: list[np.ndarray] = []
    # Also compute prior correction so balanced training logit aligns with true base rate
    prior_shift = float(np.log(pos_w))

    for s in seeds:
        torch.manual_seed(s)
        if device.type == "cuda":
            torch.cuda.manual_seed_all(s)
        model = build_cross_modal_gated_mlp(dims, hidden_dim).to(device)
        opt = torch.optim.AdamW(model.parameters(), lr=lr, weight_decay=2e-3)
        crit = nn.BCEWithLogitsLoss(pos_weight=torch.tensor(pos_w, device=device))

        model.train()
        for _ep in range(epochs):
            opt.zero_grad()
            # Stochastic modality dropout for missing-modality robustness
            keep_l = (
                torch.rand((len(tr_df), 1), device=device) >= modality_dropout
            ).float() * has_l_tr
            keep_t = (
                torch.rand((len(tr_df), 1), device=device) >= modality_dropout
            ).float() * has_t_tr
            logits = model(xm_tr, xl_tr * keep_l, xt_tr * keep_t, xg_tr * keep_t)
            loss = crit(logits, y_tr)
            loss.backward()
            opt.step()

        model.eval()
        with torch.no_grad():
            te_logits = model(xm_te, xl_te, xt_te, xg_te)
            # Undo pos_weight prior odds shift so probabilities remain calibrated
            probs = torch.sigmoid(te_logits - prior_shift).detach().cpu().numpy().astype("float64")
            preds_seeds.append(probs)

    peak_vram_mib = (
        round(float(torch.cuda.max_memory_allocated(device)) / (1024.0 * 1024.0), 2)
        if device.type == "cuda"
        else 0.0
    )
    meta = {
        "device": str(device),
        "torch_version": torch.__version__,
        "cuda_available": bool(torch.cuda.is_available()),
        "peak_vram_allocated_mib": peak_vram_mib,
        "seeds": list(seeds),
        "epochs": epochs,
        "hidden_dim": hidden_dim,
    }
    return np.mean(np.stack(preds_seeds, axis=0), axis=0), meta


def _score_df(df: pd.DataFrame, scores: np.ndarray, seed: int = 42) -> dict[str, object]:
    clipped = np.clip(scores, 0.0, 1.0)
    tmp = df[["incident_id", "candidate_service_id", "_label", "_fault"]].copy()
    tmp["_s"] = clipped
    rows: list[dict[str, float]] = []
    for _, g in tmp.groupby("incident_id", sort=True):
        pos = g[g["_label"] == 1]
        if pos.empty:
            continue
        gt = str(pos["candidate_service_id"].iloc[0])
        sc_map = {str(s): float(v) for s, v in zip(g["candidate_service_id"], g["_s"], strict=True)}
        rows.append(ranking_metrics_for_case(sc_map, gt))
    agg = aggregate_ranking_metrics(rows, bootstrap_samples=1000, seed=seed)
    y_all = df["_label"].to_numpy(dtype="float64")
    base_rate = float(np.mean(y_all))
    b_const = base_rate * (1.0 - base_rate)
    brier = float(brier_score_loss(y_all, clipped))
    agg["brier_score"] = round(brier, 6)
    agg["brier_skill_vs_const"] = round(1.0 - brier / b_const, 4) if b_const > 0 else 0.0
    agg["ece_10bin"] = expected_calibration_error(y_all, clipped, n_bins=10)
    return agg


def evaluate_m5b_cv(
    df: pd.DataFrame,
    group_col: str,
    cfg: EvaluationConfig,
    *,
    zero_test_prefixes: tuple[str, ...] = (),
) -> dict[str, object]:
    """Run leak-free grouped CV for the compact CrossModalGatedMLP ranker."""
    t0 = time.perf_counter()
    mod_cols = _modality_split_cols(list(df.columns))
    inc_ids = df["incident_id"].drop_duplicates().sort_values().tolist()
    inc_grp = df[["incident_id", group_col]].drop_duplicates().sort_values("incident_id")[group_col]
    groups = inc_grp.astype(str).tolist()
    n_splits = min(cfg.cv_folds, len(set(groups)))
    gkf = GroupKFold(n_splits=n_splits)
    fold_map: dict[str, int] = {}
    for fi, (_, test_idx) in enumerate(gkf.split(inc_ids, groups=groups)):
        for idx in test_idx:
            fold_map[inc_ids[int(idx)]] = fi
    assert_no_group_overlap(inc_ids, groups, fold_map)

    folds = np.asarray([fold_map[str(i)] for i in df["incident_id"]])
    oof = np.zeros(len(df), dtype="float64")
    last_meta: dict[str, Any] = {}
    for fi in range(n_splits):
        tr = folds != fi
        te = folds == fi
        te_df = df.iloc[te].reset_index(drop=True).copy()
        if zero_test_prefixes:
            for col in te_df.columns:
                if any(
                    col.startswith(p)
                    or (p == "log_" and col == "has_logs")
                    or (p == "trace_" and col == "has_traces")
                    for p in zero_test_prefixes
                ):
                    te_df[col] = 0.0
        preds, last_meta = _train_and_predict_torch_fold(
            df.iloc[tr].reset_index(drop=True),
            te_df,
            mod_cols,
        )
        oof[te] = preds

    return {
        "overall": _score_df(df, oof, seed=cfg.random_seed),
        "runtime_seconds": round(time.perf_counter() - t0, 3),
        "runtime_meta": last_meta,
    }


def evaluate_m5b_transfer(
    train_df: pd.DataFrame, test_df: pd.DataFrame, cfg: EvaluationConfig
) -> dict[str, object]:
    """Zero-shot transfer using CrossModalGatedMLP trained strictly on ``train_df``."""
    t0 = time.perf_counter()
    tr_cols = _modality_split_cols(list(train_df.columns))
    te_cols = _modality_split_cols(list(test_df.columns))
    shared = {k: sorted(set(tr_cols[k]) & set(te_cols[k])) for k in tr_cols}
    preds, meta = _train_and_predict_torch_fold(
        train_df.reset_index(drop=True),
        test_df.reset_index(drop=True),
        shared,
    )
    return {
        "overall": _score_df(test_df.reset_index(drop=True), preds, seed=cfg.random_seed),
        "runtime_seconds": round(time.perf_counter() - t0, 3),
        "runtime_meta": meta,
    }
