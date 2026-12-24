"""Exact native LightGBM TreeSHAP attribution & Markdown post-mortem exporter."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

import joblib
import numpy as np
import pandas as pd

from opsweave.fusion.neural_ranker import _modality_split_cols


class NativeTreeShapExplainer:
    """Computes exact TreeSHAP contributions via LightGBM ``pred_contrib=True``."""

    def __init__(self, repo_root: Path = Path(".")) -> None:
        self._model: Any = None
        self._features: list[str] = []
        self._feat_to_mod: dict[str, str] = {}
        self._lac_q90: float | None = None
        self._lac_q95: float | None = None
        self._load(repo_root)

    def _load(self, repo_root: Path) -> None:
        pref = os.getenv("OPSWEAVE_MODEL_BUNDLE", "auto").strip()
        if pref == "auto":
            names: tuple[str, ...] = ("m5_prod_v4", "m5_prod_v3", "m5_prod_v2", "m5_prod_v1")
        elif "/" in pref or "\\" in pref or ".." in pref:
            names = ()
        else:
            names = (pref,)
        bundle_dir = repo_root / "artifacts" / "m5_prod_v1"
        for nm in names:
            cand = repo_root / "artifacts" / nm
            if (cand / "manifest.json").exists():
                bundle_dir = cand
                self._bundle_name = cand.name
                break
        lgb_p = bundle_dir / "pooled_re2_lgbm.joblib"
        man_p = bundle_dir / "manifest.json"
        if not (lgb_p.exists() and man_p.exists()):
            return
        try:
            man = json.loads(man_p.read_text(encoding="utf-8"))
            feats = list(man.get("shared_e6_features", []))
            if not feats:
                return
            self._model = joblib.load(lgb_p)
            self._features = feats
            mod_map = _modality_split_cols(feats)
            self._feat_to_mod = {f: m for m, fs in mod_map.items() for f in fs}
        except Exception:
            self._model = None
            self._features = []
            self._feat_to_mod = {}

        conf_p = (
            repo_root / "experiments" / "evaluation" / "m6_conformal_ppr_drift_v1" / "results.json"
        )
        if conf_p.exists():
            try:
                cd = json.loads(conf_p.read_text(encoding="utf-8"))
                m5c_c = cd["M6A_conformal_prediction"]["prob_calibrated"]
                self._lac_q90 = float(m5c_c["target_0.90"]["lac_q_hat_re2"])
                self._lac_q95 = float(m5c_c["target_0.95"]["lac_q_hat_re2"])
            except Exception:
                self._lac_q90 = None
                self._lac_q95 = None

    @property
    def ready(self) -> bool:
        return self._model is not None and bool(self._features)

    def conformal_shortlist(self, ranked_candidates: list[dict[str, Any]]) -> dict[str, Any]:
        """Return empirical split-conformal candidate sets (90% / 95% RE2-calibrated LAC)."""
        if not ranked_candidates or self._lac_q90 is None or self._lac_q95 is None:
            return {"calibrated": False, "note": "Conformal calibration quantiles unavailable."}
        raw = np.clip(np.asarray([float(c["score"]) for c in ranked_candidates]), 0.0, None)
        tot = float(raw.sum())
        probs = raw / tot if tot > 1e-12 else np.full(len(raw), 1.0 / max(1, len(raw)))
        set90 = [
            str(c["service_id"])
            for c, p in zip(ranked_candidates, probs, strict=True)
            if float(p) >= (1.0 - self._lac_q90)
        ]
        set95 = [
            str(c["service_id"])
            for c, p in zip(ranked_candidates, probs, strict=True)
            if float(p) >= (1.0 - self._lac_q95)
        ]
        return {
            "calibrated": True,
            "calibration_source": "RE2_OOF_270_cases_LAC",
            "warning": "In-domain guarantee only; OOD code faults reduce empirical coverage.",
            "target_90_set": set90,
            "target_90_size": len(set90),
            "target_95_set": set95,
            "target_95_size": len(set95),
        }

    def explain_service_row(
        self,
        case_df: pd.DataFrame,
        target_service_id: str,
        *,
        top_k_features: int = 10,
    ) -> dict[str, Any]:
        if not self.ready or case_df.empty:
            return {
                "available": False,
                "reason": "Native LightGBM explainer artifact not loaded for this environment.",
            }
        match = case_df[case_df["candidate_service_id"].astype(str) == target_service_id]
        if match.empty:
            return {"available": False, "reason": f"Service {target_service_id} not in features."}
        missing = [f for f in self._features if f not in match.columns]
        if missing:
            return {"available": False, "reason": f"Missing E6 columns: {len(missing)}"}

        x_row = match.iloc[[0]][self._features].fillna(0.0).to_numpy(dtype="float64")
        # LightGBM native exact TreeSHAP: last column is bias/expected value
        contrib = np.asarray(self._model.predict_proba(x_row, pred_contrib=True), dtype="float64")
        # Binary classifier returns shape (1, n_features + 1)
        vals = contrib[0, : len(self._features)]
        base_value = float(contrib[0, len(self._features)])

        mod_totals: dict[str, float] = {"metrics": 0.0, "logs": 0.0, "traces": 0.0, "topo": 0.0}
        items: list[dict[str, Any]] = []
        for idx, feat in enumerate(self._features):
            mod = self._feat_to_mod.get(feat, "metrics")
            sh = float(vals[idx])
            mod_totals[mod] = mod_totals.get(mod, 0.0) + sh
            items.append(
                {
                    "feature": feat,
                    "modality": mod,
                    "value": round(float(x_row[0, idx]), 5),
                    "shap_logit": round(sh, 5),
                }
            )
        items.sort(key=lambda r: -abs(float(r["shap_logit"])))
        return {
            "available": True,
            "method": "lightgbm_native_treeshap_pred_contrib",
            "model_explained": "pooled_re2_lgbm (1/3 component of M5C_tri_blend_oof_v1)",
            "service_id": target_service_id,
            "base_logit": round(base_value, 5),
            "modality_contributions": {k: round(v, 5) for k, v in mod_totals.items()},
            "top_features": items[:top_k_features],
        }


def render_investigation_markdown(
    report: dict[str, Any],
    attribution: dict[str, Any] | None = None,
) -> str:
    """Render an SRE-ready read-only incident post-mortem summary in Markdown."""
    inv_id = report.get("investigation_id", "unknown")
    inc_id = report.get("incident_id", "unknown")
    status = report.get("status", "UNKNOWN")
    lines = [
        f"# OpsWeave Incident Investigation Post-Mortem — `{inv_id}`",
        "",
        f"- **Incident:** `{inc_id}`",
        f"- **Status:** `{status}`",
        f"- **Graph / Provider / Model:** `{report.get('graph_version')}` / "
        f"`{report.get('provider_name')}` / `{report.get('model_id')}`",
        f"- **Modalities:** {', '.join(report.get('data_availability') or ['none'])}",
        "- **Causality Notice:** Observed call edges and ranking scores indicate "
        "correlation/association, **not** proven structural causation (`is_causal=False`).",
        "",
        "## Executive Summary",
        "",
        str(report.get("summary", "")),
        "",
    ]
    if report.get("abstention_reason"):
        lines.extend(
            [
                f"> **Abstention / Gate Reason:** `{report['abstention_reason']}`",
                "",
            ]
        )

    lines.extend(
        ["## Top Ranked Candidates", "", "| # | Service | Score | Type |", "|---|---|---|---|"]
    )
    for c in (report.get("ranked_candidates") or [])[:10]:
        kind = "calibrated_prob" if c.get("score_is_probability") else "ranking_score"
        lines.append(
            f"| {c.get('rank')} | `{c.get('service_id')}`"
            f" | `{float(c.get('score', 0.0)):.4f}` | `{kind}` |"
        )

    if attribution and attribution.get("conformal", {}).get("calibrated"):
        cf = attribution["conformal"]
        lines.extend(
            [
                "",
                "## Split-Conformal Prediction Sets (RE2-Calibrated LAC)",
                "",
                f"- **90% Target Set (size={cf['target_90_size']}):** "
                f"{', '.join(f'`{s}`' for s in cf['target_90_set']) or '_empty (abstain)_'}",
                f"- **95% Target Set (size={cf['target_95_size']}):** "
                f"{', '.join(f'`{s}`' for s in cf['target_95_set']) or '_empty (abstain)_'}",
                f"- _{cf['warning']}_",
            ]
        )

    if attribution and attribution.get("treeshap", {}).get("available"):
        ts = attribution["treeshap"]
        lines.extend(
            [
                "",
                f"## Feature Attribution (`{ts['service_id']}`, Native TreeSHAP)",
                "",
                "- **Modality contributions (logit):** "
                + ", ".join(f"{k}=`{v:+.4f}`" for k, v in ts["modality_contributions"].items()),
                "",
                "| Feature | Modality | Value | SHAP (logit) |",
                "|---|---|---|---|",
            ]
        )
        for f in ts["top_features"][:8]:
            lines.append(
                f"| `{f['feature']}` | `{f['modality']}`"
                f" | `{f['value']}` | `{f['shap_logit']:+.4f}` |"
            )

    lines.extend(["", "## Verified Claims & Evidence Provenance", ""])
    for vc in report.get("verified_claims") or []:
        badge = "VERIFIED" if vc.get("supported") else "UNSUPPORTED"
        refs = ", ".join(vc.get("resolved_evidence_ids") or []) or "none"
        lines.append(
            f"- **[{badge} | `{vc.get('claim_kind')}`]** {vc.get('claim_text')} (refs: `{refs}`)"
        )

    lines.extend(["", "## Safe Read-Only Next Checks", ""])
    for chk in report.get("read_only_next_checks") or []:
        lines.append(f"- {chk}")
    lines.append("")
    return "\n".join(lines)
