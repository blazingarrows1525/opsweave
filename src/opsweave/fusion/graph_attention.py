"""M7A Edge-Weighted Cross-Modal Graph Attention Ranker & M7C Multi-Task Fault-Class Head.

Directly fuses service multimodal embeddings across observed (non-causal) call edges
using batched (B, N_max, H) bidirectional edge-weighted scaled dot-product message passing.
Falls back cleanly to self-loop attention on trace-free suites (e.g. RE2-SS / RE3-SS).
"""

from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd
from sklearn.preprocessing import RobustScaler


def _build_incident_adjacency(inc_df: pd.DataFrame, edges_df: pd.DataFrame) -> np.ndarray:
    """Return symmetric row-normalised (N, N) adjacency with self-loops + log-count weights."""
    svcs = inc_df["candidate_service_id"].astype(str).tolist()
    n = len(svcs)
    idx_map = {s: i for i, s in enumerate(svcs)}
    adj = np.eye(n, dtype="float32")
    if not edges_df.empty:
        for row in edges_df.itertuples(index=False):
            u = idx_map.get(str(row.caller_service_id))
            v = idx_map.get(str(row.callee_service_id))
            if u is None or v is None or u == v:
                continue
            w = float(np.log1p(max(1, getattr(row, "faulty_call_count", 1) or 1)))
            adj[u, v] = max(adj[u, v], w)
            adj[v, u] = max(adj[v, u], 0.5 * w)
    return adj


def train_predict_gat_multitask_fold(
    tr_df: pd.DataFrame,
    te_df: pd.DataFrame,
    tr_edges: pd.DataFrame,
    te_edges: pd.DataFrame,
    mod_cols: dict[str, list[str]],
    *,
    fault_classes: list[str] | None = None,
    multitask_weight: float = 0.25,
    seeds: tuple[int, ...] = (42, 101, 202),
    epochs: int = 75,
    hidden_dim: int = 48,
    lr: float = 3e-3,
    modality_dropout: float = 0.25,
) -> tuple[np.ndarray, np.ndarray | None, dict[str, Any]]:
    """Train batched multi-seed CrossModalGAT (1-of-K softmax CE + optional fault-class head)."""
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

    f_to_i = {f: i for i, f in enumerate(fault_classes or [])}
    n_faults = len(f_to_i)

    def _pack_batched(
        df: pd.DataFrame, x_p: dict[str, np.ndarray], edges: pd.DataFrame, is_train: bool
    ) -> dict[str, Any]:
        e_groups = (
            {str(k): v for k, v in edges.groupby("incident_id", sort=False)}
            if (not edges.empty and "incident_id" in edges.columns)
            else {}
        )
        inc_list = []
        for inc_id, grp in df.groupby("incident_id", sort=True):
            y = grp["_label"].to_numpy(dtype="int64")
            if is_train and int(y.sum()) != 1:
                continue
            inc_list.append((str(inc_id), grp, y))
        b = len(inc_list)
        n_max = max(len(g) for _, g, _ in inc_list)
        feat_b = {k: np.zeros((b, n_max, dims[k]), dtype="float32") for k in dims}
        adj_b = np.zeros((b, n_max, n_max), dtype="float32")
        # Default diag=1 on padded slots so softmax never hits all -inf
        for bi in range(b):
            np.fill_diagonal(adj_b[bi], 1.0)
        node_mask = np.zeros((b, n_max), dtype="bool")
        has_l = np.zeros((b, n_max, 1), dtype="float32")
        has_t = np.zeros((b, n_max, 1), dtype="float32")
        gt_idx = np.zeros(b, dtype="int64")
        flt_idx = np.full(b, -1, dtype="int64")
        pos_list: list[np.ndarray] = []

        for bi, (inc_id, grp, y) in enumerate(inc_list):
            pos = grp.index.to_numpy(dtype="int64")
            n = len(pos)
            pos_list.append(pos)
            node_mask[bi, :n] = True
            for k in dims:
                feat_b[k][bi, :n, :] = x_p[k][pos]
            adj_b[bi, :n, :n] = _build_incident_adjacency(grp, e_groups.get(inc_id, pd.DataFrame()))
            if "has_logs" in grp.columns:
                has_l[bi, :n, 0] = grp["has_logs"].to_numpy(dtype="float32")
            else:
                has_l[bi, :n, 0] = 1.0
            if "has_traces" in grp.columns:
                has_t[bi, :n, 0] = grp["has_traces"].to_numpy(dtype="float32")
            else:
                has_t[bi, :n, 0] = 1.0
            if int(y.sum()) == 1:
                gt_idx[bi] = int(np.argmax(y))
            flt_str = str(grp["_fault"].iloc[0]) if "_fault" in grp.columns else ""
            flt_idx[bi] = f_to_i.get(flt_str, -1)

        return {
            "b": b,
            "n_max": n_max,
            "xm": torch.tensor(feat_b["metrics"], device=device),
            "xl": torch.tensor(feat_b["logs"], device=device),
            "xt": torch.tensor(feat_b["traces"], device=device),
            "xg": torch.tensor(feat_b["topo"], device=device),
            "adj": torch.tensor(adj_b, device=device),
            "node_mask": torch.tensor(node_mask, device=device),
            "has_l": torch.tensor(has_l, device=device),
            "has_t": torch.tensor(has_t, device=device),
            "gt": torch.tensor(gt_idx, dtype=torch.long, device=device),
            "flt": torch.tensor(flt_idx, dtype=torch.long, device=device),
            "pos_list": pos_list,
        }

    tr_b = _pack_batched(tr_df, x_tr_p, tr_edges, is_train=True)
    te_b = _pack_batched(te_df, x_te_p, te_edges, is_train=False)

    class _BatchedCrossModalGAT(nn.Module):  # type: ignore[misc,unused-ignore]
        def __init__(self) -> None:
            super().__init__()
            self.enc_m = nn.Sequential(
                nn.Linear(dims["metrics"], hidden_dim), nn.LayerNorm(hidden_dim), nn.GELU()
            )
            self.enc_l = nn.Sequential(
                nn.Linear(dims["logs"], hidden_dim), nn.LayerNorm(hidden_dim), nn.GELU()
            )
            self.enc_t = nn.Sequential(
                nn.Linear(dims["traces"], hidden_dim), nn.LayerNorm(hidden_dim), nn.GELU()
            )
            self.enc_g = nn.Sequential(
                nn.Linear(dims["topo"], hidden_dim), nn.LayerNorm(hidden_dim), nn.GELU()
            )
            d_cat = hidden_dim * 4
            self.gate = nn.Sequential(nn.Linear(d_cat, 4), nn.Sigmoid())
            self.proj = nn.Sequential(
                nn.Linear(d_cat, hidden_dim), nn.LayerNorm(hidden_dim), nn.GELU()
            )
            self.q_proj = nn.Linear(hidden_dim, hidden_dim, bias=False)
            self.k_proj = nn.Linear(hidden_dim, hidden_dim, bias=False)
            self.v_proj = nn.Linear(hidden_dim, hidden_dim, bias=False)
            self.msg_gate = nn.Linear(hidden_dim * 2, hidden_dim)
            self.norm_out = nn.LayerNorm(hidden_dim)
            self.rca_head = nn.Sequential(nn.Dropout(0.15), nn.Linear(hidden_dim, 1))
            self.fault_head = (
                nn.Sequential(
                    nn.Linear(hidden_dim, hidden_dim), nn.GELU(), nn.Linear(hidden_dim, n_faults)
                )
                if n_faults > 1
                else None
            )

        def forward(
            self,
            xm: torch.Tensor,
            xl: torch.Tensor,
            xt: torch.Tensor,
            xg: torch.Tensor,
            adj: torch.Tensor,
            node_mask: torch.Tensor,
        ) -> tuple[torch.Tensor, torch.Tensor]:
            hm, hl, ht, hg = self.enc_m(xm), self.enc_l(xl), self.enc_t(xt), self.enc_g(xg)
            cat = torch.cat([hm, hl, ht, hg], dim=-1)
            gw = self.gate(cat)
            gated = torch.cat(
                [hm * gw[:, :, 0:1], hl * gw[:, :, 1:2], ht * gw[:, :, 2:3], hg * gw[:, :, 3:4]],
                dim=-1,
            )
            h = self.proj(gated)
            q, k, v = self.q_proj(h), self.k_proj(h), self.v_proj(h)
            att = torch.bmm(q, k.transpose(1, 2)) * (float(hidden_dim) ** -0.5)
            att = att + torch.log(torch.clamp(adj, min=1e-4))
            att = att.masked_fill(adj <= 0, -1e9)
            w = torch.softmax(att, dim=-1)
            nbr = torch.bmm(w, v)
            alpha = torch.sigmoid(self.msg_gate(torch.cat([h, nbr], dim=-1)))
            h_out = self.norm_out(h + alpha * nbr)
            logits: torch.Tensor = self.rca_head(h_out).squeeze(-1)
            logits = logits.masked_fill(~node_mask, -1e9)
            return logits, h_out

    rca_preds_seeds: list[np.ndarray] = []
    fault_probs_seeds: list[np.ndarray] = []
    for s in seeds:
        torch.manual_seed(s)
        if device.type == "cuda":
            torch.cuda.manual_seed_all(s)
        model = _BatchedCrossModalGAT().to(device)
        opt = torch.optim.AdamW(model.parameters(), lr=lr, weight_decay=3e-3)
        sched = torch.optim.lr_scheduler.CosineAnnealingLR(opt, T_max=epochs)

        model.train()
        for _ep in range(epochs):
            opt.zero_grad()
            keep_l = (
                torch.rand((tr_b["b"], 1, 1), device=device) >= modality_dropout
            ).float() * tr_b["has_l"]
            keep_t = (
                torch.rand((tr_b["b"], 1, 1), device=device) >= modality_dropout
            ).float() * tr_b["has_t"]
            logits, h_out = model(
                tr_b["xm"],
                tr_b["xl"] * keep_l,
                tr_b["xt"] * keep_t,
                tr_b["xg"] * keep_t,
                tr_b["adj"],
                tr_b["node_mask"],
            )
            loss = nn.functional.cross_entropy(logits, tr_b["gt"])
            if model.fault_head is not None and multitask_weight > 0.0:
                valid_f = tr_b["flt"] >= 0
                if bool(valid_f.any()):
                    wt = torch.softmax(logits.detach()[valid_f], dim=-1).unsqueeze(-1)
                    inc_emb = torch.sum(h_out[valid_f] * wt, dim=1)
                    f_logits = model.fault_head(inc_emb)
                    loss = loss + multitask_weight * nn.functional.cross_entropy(
                        f_logits, tr_b["flt"][valid_f]
                    )
            loss.backward()  # type: ignore[no-untyped-call,unused-ignore]
            opt.step()
            sched.step()

        model.eval()
        rca_out = np.zeros(len(te_df), dtype="float64")
        flt_out: np.ndarray | None = None
        with torch.no_grad():
            logits_te, h_te = model(
                te_b["xm"],
                te_b["xl"] * te_b["has_l"],
                te_b["xt"] * te_b["has_t"],
                te_b["xg"] * te_b["has_t"],
                te_b["adj"],
                te_b["node_mask"],
            )
            probs_te = torch.softmax(logits_te, dim=-1).detach().cpu().numpy().astype("float64")
            for bi, pos in enumerate(te_b["pos_list"]):
                rca_out[pos] = probs_te[bi, : len(pos)]
            if model.fault_head is not None:
                wt_te = torch.softmax(logits_te, dim=-1).unsqueeze(-1)
                inc_te = torch.sum(h_te * wt_te, dim=1)
                flt_out = torch.softmax(model.fault_head(inc_te), dim=-1).detach().cpu().numpy()
        rca_preds_seeds.append(rca_out)
        if flt_out is not None:
            fault_probs_seeds.append(flt_out)

    peak_vram = (
        round(float(torch.cuda.max_memory_allocated(device)) / (1024.0 * 1024.0), 2)
        if device.type == "cuda"
        else 0.0
    )
    mean_rca = np.mean(np.stack(rca_preds_seeds, axis=0), axis=0)
    mean_flt = np.mean(np.stack(fault_probs_seeds, axis=0), axis=0) if fault_probs_seeds else None
    return (
        mean_rca,
        mean_flt,
        {
            "device": str(device),
            "peak_vram_allocated_mib": peak_vram,
            "multitask_fault_classes": fault_classes or [],
            "batched_bmm": True,
        },
    )
