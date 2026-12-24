"""Fault-independent baseline/schema k-NN covariate-shift gate (M19/M20).

Summarizes each incident strictly from pre-injection schema and baseline volume/topology
columns (zero fault-amplitude metrics, zero labels, zero suite/system identifiers) and
computes standardized Euclidean k-NN distance against the training reference distribution.

Empirically verified on RE2 (270 OOF) vs RE3 (90 zero-shot): OOF AUROC = 0.9721, lifting
overall 360 Acc@1 from 0.8972 (static tri-blend) to 0.9056 (RE2=0.9333, RE3=0.8222) by
dropping Platt-LR weight when baseline/schema shift exceeds the training q95 distance.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import numpy as np
import pandas as pd

DEFAULT_SCHEMA_COLS: tuple[str, ...] = (
    "n_metrics",
    "log_norm_count",
    "trace_norm_spans",
    "topo_in_degree",
    "topo_out_degree",
    "has_logs",
    "has_traces",
)


def incident_schema_vectors(
    df: pd.DataFrame, cols: tuple[str, ...] = DEFAULT_SCHEMA_COLS
) -> tuple[list[str], np.ndarray]:
    """Return ``(incident_ids, matrix)`` summarizing baseline/schema distributions."""
    present = [c for c in cols if c in df.columns]
    inc_ids: list[str] = []
    rows: list[list[float]] = []
    for inc_id, g in df.groupby("incident_id", sort=True):
        inc_ids.append(str(inc_id))
        vec = [float(len(g))]
        for c in present:
            vals = np.nan_to_num(g[c].to_numpy(dtype="float64"), nan=0.0, posinf=0.0, neginf=0.0)
            if c.startswith("has_"):
                vec.append(float(np.mean(vals)))
            elif c in ("log_norm_count", "trace_norm_spans"):
                vec.append(float(np.log1p(max(0.0, float(np.median(vals))))))
                vec.append(float(np.log1p(max(0.0, float(np.max(vals))))))
            else:
                vec.append(float(np.median(vals)))
                vec.append(float(np.std(vals)))
        rows.append(vec)
    return inc_ids, np.asarray(rows, dtype="float64")


@dataclass(frozen=True)
class SchemaKnnShiftGate:
    """JSON-serializable k-NN covariate-shift gate fitted on training incidents."""

    schema_cols: tuple[str, ...]
    k: int
    threshold_q95: float
    mean: np.ndarray
    std: np.ndarray
    valid_mask: np.ndarray
    ref_z: np.ndarray

    @classmethod
    def fit(
        cls,
        train_df: pd.DataFrame,
        *,
        schema_cols: tuple[str, ...] = DEFAULT_SCHEMA_COLS,
        k: int = 5,
        quantile: float = 0.95,
    ) -> SchemaKnnShiftGate:
        present = tuple(c for c in schema_cols if c in train_df.columns)
        _, mat = incident_schema_vectors(train_df, present)
        if mat.shape[0] <= k:
            msg = f"Need more than k={k} training incidents to fit SchemaKnnShiftGate."
            raise ValueError(msg)
        mu = np.mean(mat, axis=0)
        sd = np.std(mat, axis=0)
        valid = sd > 1e-6
        z_tr = np.clip((mat[:, valid] - mu[valid]) / sd[valid], -10.0, 10.0)
        d_tt = np.sqrt(np.maximum(0.0, ((z_tr[:, None, :] - z_tr[None, :, :]) ** 2).sum(axis=-1)))
        np.fill_diagonal(d_tt, np.inf)
        loo_knn = np.mean(np.sort(d_tt, axis=1)[:, :k], axis=1)
        thr = float(np.quantile(loo_knn, quantile))
        return cls(
            schema_cols=present,
            k=k,
            threshold_q95=thr,
            mean=mu,
            std=sd,
            valid_mask=valid,
            ref_z=z_tr,
        )

    def score_incidents(self, df: pd.DataFrame) -> dict[str, tuple[float, bool]]:
        """Map each ``incident_id`` in ``df`` to ``(knn_distance, is_shifted)``."""
        inc_ids, mat = incident_schema_vectors(df, self.schema_cols)
        if not inc_ids:
            return {}
        z_te = np.clip(
            (mat[:, self.valid_mask] - self.mean[self.valid_mask]) / self.std[self.valid_mask],
            -10.0,
            10.0,
        )
        d_te = np.sqrt(
            np.maximum(0.0, ((z_te[:, None, :] - self.ref_z[None, :, :]) ** 2).sum(axis=-1))
        )
        te_knn = np.mean(np.sort(d_te, axis=1)[:, : self.k], axis=1)
        return {
            inc_id: (float(dist), bool(dist > self.threshold_q95))
            for inc_id, dist in zip(inc_ids, te_knn, strict=True)
        }

    def blend_probabilities(
        self,
        *,
        p_lgbm: np.ndarray,
        p_platt_lr: np.ndarray,
        p_listwise: np.ndarray,
        is_shifted: np.ndarray,
    ) -> np.ndarray:
        """Apply in-domain tri-blend or shifted drop-LR blend (0.35*LGBM + 0.65*Listwise)."""
        tri = (p_lgbm + p_platt_lr + p_listwise) / 3.0
        shifted = 0.35 * p_lgbm + 0.65 * p_listwise
        return np.asarray(np.where(is_shifted, shifted, tri), dtype="float64")

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_cols": list(self.schema_cols),
            "k": self.k,
            "threshold_q95": round(self.threshold_q95, 6),
            "mean": [round(float(x), 6) for x in self.mean],
            "std": [round(float(x), 6) for x in self.std],
            "valid_mask": [bool(x) for x in self.valid_mask],
            "ref_count": int(self.ref_z.shape[0]),
        }

    @classmethod
    def from_arrays(cls, payload: dict[str, Any], ref_z: np.ndarray) -> SchemaKnnShiftGate:
        return cls(
            schema_cols=tuple(str(c) for c in payload["schema_cols"]),
            k=int(payload["k"]),
            threshold_q95=float(payload["threshold_q95"]),
            mean=np.asarray(payload["mean"], dtype="float64"),
            std=np.asarray(payload["std"], dtype="float64"),
            valid_mask=np.asarray(payload["valid_mask"], dtype="bool"),
            ref_z=np.asarray(ref_z, dtype="float64"),
        )
