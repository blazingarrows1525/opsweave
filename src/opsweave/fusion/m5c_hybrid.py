"""M5B-Listwise (per-incident 1-of-K Cross-Entropy) & M5C classical+neural hybrid ranker.

Design rule: root-cause localisation picks ONE root-cause service per incident window.
Listwise group softmax trains directly on that 1-of-K ranking objective while preserving
calibrated probability outputs (softmax naturally sums to 1.0 per incident!).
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
from opsweave.evaluation.runner import _fit_calibrated_lr, _make_lgbm_clf
from opsweave.evaluation.splits import assert_no_group_overlap
from opsweave.fusion.multimodal_runner import _feature_groups
from opsweave.fusion.neural_ranker import _modality_split_cols, _train_and_predict_torch_fold


def _group_softmax_np(logits: np.ndarray, inc_ids: np.ndarray) -> np.ndarray:
    probs = np.zeros_like(logits, dtype="float64")
    df_idx = pd.Series(np.arange(len(logits))).groupby(inc_ids, sort=False).groups
    for idxs in df_idx.values():
        pos = np.asarray(list(idxs), dtype="int64")
        z = logits[pos] - float(np.max(logits[pos]))
        ez = np.exp(z)
        probs[pos] = ez / max(float(ez.sum()), 1e-12)
    return probs


def _train_predict_listwise_fold(
    tr_df: pd.DataFrame,
    te_df: pd.DataFrame,
    mod_cols: dict[str, list[str]],
    *,
    seeds: tuple[int, ...] = (42, 101, 202),
    epochs: int = 75,
    hidden_dim: int = 48,
    lr: float = 3e-3,
    modality_dropout: float = 0.25,
) -> tuple[np.ndarray, dict[str, Any]]:
    """Train multi-seed CrossModalGatedMLP using exact per-incident 1-of-K softmax loss."""
    import torch
    from torch import nn

    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    if device.type == "cuda":
        torch.cuda.reset_peak_memory_stats(device)

    x_tr_p: dict[str, np.ndarray] = {}
    x_te_p: dict[str, np.ndarray] = {}
    dims: dict[str, int] = {}
    for k, cols in mod_cols.items():
        if not cols:
            x_tr_p[k] = np.zeros((len(tr_df), 1), dtype="float32")
            x_te_p[k] = np.zeros((len(te_df), 1), dtype="float32")
            dims[k] = 1
            continue
        sc = RobustScaler()
        tr_raw = np.nan_to_num(
            tr_df[cols].to_numpy(dtype="float64"), nan=0.0, posinf=0.0, neginf=0.0
        )
        te_raw = np.nan_to_num(
            te_df[cols].to_numpy(dtype="float64"), nan=0.0, posinf=0.0, neginf=0.0
        )
        x_tr_p[k] = np.clip(sc.fit_transform(tr_raw), -10.0, 10.0).astype("float32")
        x_te_p[k] = np.clip(sc.transform(te_raw), -10.0, 10.0).astype("float32")
        dims[k] = x_tr_p[k].shape[1]

    class _ListwiseGatedMLP(nn.Module):  # type: ignore[misc,unused-ignore]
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

    xm_tr = torch.tensor(x_tr_p["metrics"], device=device)
    xl_tr = torch.tensor(x_tr_p["logs"], device=device)
    xt_tr = torch.tensor(x_tr_p["traces"], device=device)
    xg_tr = torch.tensor(x_tr_p["topo"], device=device)

    xm_te = torch.tensor(x_te_p["metrics"], device=device)
    xl_te = torch.tensor(x_te_p["logs"], device=device) * has_l_te
    xt_te = torch.tensor(x_te_p["traces"], device=device) * has_t_te
    xg_te = torch.tensor(x_te_p["topo"], device=device) * has_t_te

    # Pre-index incident groups for exact 1-of-K cross-entropy loss
    inc_groups: list[tuple[torch.Tensor, int]] = []
    y_np = tr_df["_label"].to_numpy(dtype="int64")
    for _, idx_obj in tr_df.groupby("incident_id", sort=True).groups.items():
        pos = np.asarray(list(idx_obj), dtype="int64")
        if int(y_np[pos].sum()) == 1:
            gt_local = int(np.argmax(y_np[pos]))
            inc_groups.append((torch.tensor(pos, dtype=torch.long, device=device), gt_local))

    te_inc_arr = te_df["incident_id"].astype(str).to_numpy()
    preds_seeds: list[np.ndarray] = []
    for s in seeds:
        torch.manual_seed(s)
        if device.type == "cuda":
            torch.cuda.manual_seed_all(s)
        model = _ListwiseGatedMLP().to(device)
        opt = torch.optim.AdamW(model.parameters(), lr=lr, weight_decay=3e-3)
        scheduler = torch.optim.lr_scheduler.CosineAnnealingLR(opt, T_max=epochs)

        model.train()
        for _ep in range(epochs):
            opt.zero_grad()
            # Incident-level modality dropout (consistent across candidates inside one incident)
            keep_l = (
                torch.rand((len(tr_df), 1), device=device) >= modality_dropout
            ).float() * has_l_tr
            keep_t = (
                torch.rand((len(tr_df), 1), device=device) >= modality_dropout
            ).float() * has_t_tr
            logits = model(xm_tr, xl_tr * keep_l, xt_tr * keep_t, xg_tr * keep_t)
            losses = []
            for pos_t, gt_local in inc_groups:
                z = logits[pos_t]
                log_p = torch.log_softmax(z, dim=0)
                losses.append(-log_p[gt_local])
            loss = torch.stack(losses).mean()
            loss.backward()  # type: ignore[no-untyped-call,unused-ignore]
            opt.step()
            scheduler.step()

        model.eval()
        with torch.no_grad():
            te_logits = model(xm_te, xl_te, xt_te, xg_te).detach().cpu().numpy().astype("float64")
            preds_seeds.append(_group_softmax_np(te_logits, te_inc_arr))

    peak_vram = (
        round(float(torch.cuda.max_memory_allocated(device)) / (1024.0 * 1024.0), 2)
        if device.type == "cuda"
        else 0.0
    )
    return np.mean(np.stack(preds_seeds, axis=0), axis=0), {
        "device": str(device),
        "peak_vram_allocated_mib": peak_vram,
        "loss": "listwise_group_softmax_ce",
    }


def _score_dict(df: pd.DataFrame, scores: np.ndarray, seed: int = 42) -> dict[str, object]:
    clipped = np.clip(scores, 0.0, 1.0)
    tmp = df[["incident_id", "candidate_service_id", "_label"]].copy()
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


def _fit_classical_e6(
    tr_df: pd.DataFrame, te_df: pd.DataFrame, cols: list[str], cfg: EvaluationConfig
) -> tuple[np.ndarray, np.ndarray]:
    x_tr = tr_df[cols].fillna(0.0).to_numpy(dtype="float64")
    y_tr = tr_df["_label"].to_numpy(dtype="int64")
    g_tr = tr_df["_event_group"].to_numpy()
    x_te = te_df[cols].fillna(0.0).to_numpy(dtype="float64")
    p_lgb = np.asarray(_make_lgbm_clf(cfg).fit(x_tr, y_tr).predict_proba(x_te), dtype="float64")[
        :, 1
    ]
    p_plr = np.asarray(
        _fit_calibrated_lr(x_tr, y_tr, g_tr, cfg).predict_proba(x_te), dtype="float64"
    )[:, 1]
    return p_lgb, p_plr


def _bundle(
    df: pd.DataFrame,
    p_lgb: np.ndarray,
    p_plr: np.ndarray,
    p_bce: np.ndarray,
    p_lst: np.ndarray,
    seed: int,
    vram_meta: dict[str, Any],
) -> dict[str, object]:
    p_m5a = 0.5 * p_lgb + 0.5 * p_plr
    return {
        "runtime_meta": vram_meta,
        "models": {
            "E6_lgbm": _score_dict(df, p_lgb, seed),
            "M5A_soft_blend": _score_dict(df, p_m5a, seed),
            "M5B_bce_mlp": _score_dict(df, p_bce, seed),
            "M5B_listwise_mlp": _score_dict(df, p_lst, seed),
            "M5C_blend_m5a_bce": _score_dict(df, 0.5 * p_m5a + 0.5 * p_bce, seed),
            "M5C_blend_m5a_listwise": _score_dict(df, 0.5 * p_m5a + 0.5 * p_lst, seed),
            "M5C_tri_blend": _score_dict(df, (p_lgb + p_plr + p_lst) / 3.0, seed),
        },
    }


def evaluate_m5c_cv(
    df: pd.DataFrame,
    group_col: str,
    cfg: EvaluationConfig,
    *,
    zero_test_prefixes: tuple[str, ...] = (),
) -> dict[str, object]:
    t0 = time.perf_counter()
    e6_cols = _feature_groups(list(df.columns))["E6_all_plus_topology"]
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
    p_lgb = np.zeros(len(df), dtype="float64")
    p_plr = np.zeros(len(df), dtype="float64")
    p_bce = np.zeros(len(df), dtype="float64")
    p_lst = np.zeros(len(df), dtype="float64")
    meta: dict[str, Any] = {}
    for fi in range(n_splits):
        tr = folds != fi
        te = folds == fi
        tr_df = df.iloc[tr].reset_index(drop=True)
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
        pl, pp = _fit_classical_e6(tr_df, te_df, e6_cols, cfg)
        pb, _ = _train_and_predict_torch_fold(tr_df, te_df, mod_cols)
        pls, meta = _train_predict_listwise_fold(tr_df, te_df, mod_cols)
        p_lgb[te], p_plr[te], p_bce[te], p_lst[te] = pl, pp, pb, pls
    res = _bundle(df, p_lgb, p_plr, p_bce, p_lst, cfg.random_seed, meta)
    res["runtime_seconds"] = round(time.perf_counter() - t0, 3)
    return res


def evaluate_m5c_transfer(
    train_df: pd.DataFrame, test_df: pd.DataFrame, cfg: EvaluationConfig
) -> dict[str, object]:
    t0 = time.perf_counter()
    tr_g = _feature_groups(list(train_df.columns))["E6_all_plus_topology"]
    te_g = _feature_groups(list(test_df.columns))["E6_all_plus_topology"]
    shared_e6 = sorted(set(tr_g) & set(te_g))
    tr_m = _modality_split_cols(list(train_df.columns))
    te_m = _modality_split_cols(list(test_df.columns))
    shared_m = {k: sorted(set(tr_m[k]) & set(te_m[k])) for k in tr_m}
    tr_r = train_df.reset_index(drop=True)
    te_r = test_df.reset_index(drop=True)
    pl, pp = _fit_classical_e6(tr_r, te_r, shared_e6, cfg)
    pb, _ = _train_and_predict_torch_fold(tr_r, te_r, shared_m)
    pls, meta = _train_predict_listwise_fold(tr_r, te_r, shared_m)
    res = _bundle(te_r, pl, pp, pb, pls, cfg.random_seed, meta)
    res["runtime_seconds"] = round(time.perf_counter() - t0, 3)
    return res
