"""Claim-level verification and evidence sufficiency gating policy (Section 14)."""

from __future__ import annotations

import re

from opsweave.schemas.multimodal import (
    ClaimKind,
    EvidenceItem,
    SufficiencyDecision,
    VerifiedClaim,
)

# Calibrated on 375 real fault-free windows (alpha=0.05): `pooled_thresholds.faulty_tp_rate` in
# experiments/evaluation/e12_offline_no_fault_v1/results.json. The statistic is the largest
# per-service share of post-alert metric samples with robust |z| > 3.5 against the baseline.
HEALTHY_EXCEEDANCE_THRESHOLD = 0.41203703703703703

# Calibrated strictly on RE2 quiet fault-free multimodal windows (n=245, alpha=0.05):
# `chosen_threshold_re2_alpha005_lgbm` in
# experiments/evaluation/e12_offline_multimodal_no_fault_v1/calibration_summary.json.
# Matches pooled RE2+RE3 (n=323) to 4 decimals and cuts RE3 zero-shot FA 12.2% -> 4.4%.
QUIET_CALIBRATED_MIN_TOP_SCORE = 0.746517

# Model-aware global min_top_score companion for M5C_tri_blend_oof_v2_jsd_min10 (ADR-0013).
# Used strictly AS A DUAL GATE alongside QUIET_CALIBRATED_MIN_TOP_SCORE=0.746517 (Rule A):
#   PL_RE2=1.11% (3/270), PL_RE3=3.33% (3/90), RE2 Acc@1|ans=0.9832, RE3 Acc@1|ans=0.9167.
# Do NOT replace QUIET_CALIBRATED_MIN_TOP_SCORE with 0.4693 (raises PL_RE3 to 13.33%).
TRI_BLEND_MIN_TOP_SCORE = 0.4693

# Global min_top_score companion for M5E_knn_gated_oof_v3_jsd_min10 (M19/M20 Rule A dual gate).
KNN_GATED_V3_MIN_TOP_SCORE = 0.590887

# Decoupled ordering/confidence thresholds for M5F_decoupled_lambdarank_v4_jsd_min10 (M28).
DECOUPLED_V4_MIN_TOP_SCORE = 0.48715
DECOUPLED_V4_CONF_MIN_TOP_SCORE = 0.459535


def recommended_min_top_score_for_model(model_id: str | None) -> float:
    """Return global ``min_top_score`` calibrated for ``model_id`` under the dual gate."""
    if model_id and model_id.startswith("M5F_decoupled_lambdarank_v4"):
        return DECOUPLED_V4_MIN_TOP_SCORE
    if model_id and model_id.startswith("M5E_knn_gated_oof_v3"):
        return KNN_GATED_V3_MIN_TOP_SCORE
    if model_id and model_id.startswith("M5C_tri_blend_oof_v2"):
        return TRI_BLEND_MIN_TOP_SCORE
    return 0.35


# Standalone numbers only: skips digits inside names such as "db-cluster-99" or "p95".
_NUMBER = re.compile(r"(?<![\w.\-])-?\d+(?:\.\d+)?")


def _unsupported_numbers(claim_text: str, evidence: list[EvidenceItem]) -> list[str]:
    """Numbers stated in a claim that no cited record contains (at the claim's precision)."""
    known = [float(n) for ev in evidence for n in _NUMBER.findall(ev.summary)]
    known += [
        float(v)
        for ev in evidence
        for v in ev.structured_facts.values()
        if isinstance(v, (int, float)) and not isinstance(v, bool)
    ]
    missing = []
    for text in _NUMBER.findall(claim_text):
        decimals = len(text.partition(".")[2])
        if not any(round(k, decimals) == float(text) for k in known):
            missing.append(text)
    return missing


def verify_claim(
    *,
    claim_id: str,
    claim_text: str,
    claim_kind: ClaimKind,
    cited_evidence_ids: list[str],
    evidence_index: dict[str, EvidenceItem],
    expected_service_id: str | None = None,
    contradicting_ids: list[str] | None = None,
    expected_incident_id: str | None = None,
) -> VerifiedClaim:
    """Verify a single claim against source-resolvable EvidenceItem records."""
    issues: list[str] = []
    resolved: list[str] = []
    unresolved: list[str] = []

    for eid in cited_evidence_ids:
        item = evidence_index.get(eid)
        if item is None:
            unresolved.append(eid)
            issues.append(f"unresolved_evidence_id:{eid}")
            continue
        if (
            expected_service_id is not None
            and item.service_ids
            and expected_service_id not in item.service_ids
        ):
            issues.append(f"service_mismatch:{eid}")
        if expected_incident_id is not None and item.incident_id != expected_incident_id:
            issues.append(f"incident_mismatch:{eid}")
        resolved.append(eid)

    if claim_kind == "observation" and resolved:
        cited = [evidence_index[eid] for eid in resolved]
        issues += [f"unsupported_number:{n}" for n in _unsupported_numbers(claim_text, cited)]

    if claim_kind in ("observation", "derived_calculation") and not resolved:
        issues.append("factual_claim_missing_resolved_evidence")

    contra_resolved = [cid for cid in (contradicting_ids or []) if cid in evidence_index]
    if contra_resolved:
        issues.append(f"contradicting_evidence_present:{len(contra_resolved)}")

    supported = (
        len(unresolved) == 0
        and not any(
            i.startswith(("service_mismatch:", "incident_mismatch:", "unsupported_number:"))
            for i in issues
        )
        and (claim_kind == "interpretation" or len(resolved) > 0)
        and len(contra_resolved) == 0
    )
    return VerifiedClaim(
        claim_id=claim_id,
        claim_text=claim_text,
        claim_kind=claim_kind,
        cited_evidence_ids=list(cited_evidence_ids),
        resolved_evidence_ids=resolved,
        unresolved_evidence_ids=unresolved,
        contradicting_evidence_ids=contra_resolved,
        supported=supported,
        issues=issues,
    )


def evaluate_evidence_sufficiency(
    *,
    ranked_candidates: list[tuple[str, float]],
    modalities_present: list[str],
    supporting_signal_count: int,
    contradiction_count: int,
    data_quality_failed: bool = False,
    min_top_score: float = 0.35,
    min_margin: float = 0.10,
    min_modalities: int = 1,
    incident_exceedance: float | None = None,
    score_is_calibrated: bool = False,
    quiet_calibrated_min_top_score: float = QUIET_CALIBRATED_MIN_TOP_SCORE,
    confidence_candidates: list[tuple[str, float]] | None = None,
    min_confidence_score: float | None = None,
) -> SufficiencyDecision:
    """Apply explicit, configurable abstention policy before issuing a root-cause claim.

    Candidate scores are relative within one incident, so the top service scores high even when
    nothing is wrong. ``incident_exceedance`` is the absolute check: at or below the healthy-window
    threshold, metric-only incidents abstain and uncalibrated multimodal ones are low confidence.
    """
    if data_quality_failed:
        return SufficiencyDecision(
            status="DATA_QUALITY_FAILURE",
            modalities_present=sorted(set(modalities_present)),
            supporting_signal_count=supporting_signal_count,
            contradiction_count=contradiction_count,
            reasons=["critical_data_quality_failure"],
        )

    if not ranked_candidates or len(set(modalities_present)) < min_modalities:
        return SufficiencyDecision(
            status="INSUFFICIENT_EVIDENCE",
            modalities_present=sorted(set(modalities_present)),
            supporting_signal_count=supporting_signal_count,
            contradiction_count=contradiction_count,
            reasons=["missing_candidates_or_insufficient_modalities"],
        )

    top_svc, top_score = ranked_candidates[0]
    second_score = ranked_candidates[1][1] if len(ranked_candidates) > 1 else 0.0
    margin = float(top_score - second_score)

    if contradiction_count > 0:
        return SufficiencyDecision(
            status="CONFLICTING_EVIDENCE",
            top_candidate_service_id=top_svc,
            top_candidate_score=float(top_score),
            margin_over_second=margin,
            modalities_present=sorted(set(modalities_present)),
            supporting_signal_count=supporting_signal_count,
            contradiction_count=contradiction_count,
            reasons=[f"contradictions={contradiction_count}"],
        )

    if supporting_signal_count == 0 or top_score < min_top_score:
        return SufficiencyDecision(
            status="INSUFFICIENT_EVIDENCE",
            top_candidate_service_id=top_svc,
            top_candidate_score=float(top_score),
            margin_over_second=margin,
            modalities_present=sorted(set(modalities_present)),
            supporting_signal_count=supporting_signal_count,
            contradiction_count=contradiction_count,
            reasons=[f"top_score_below_threshold:{top_score:.4f}<{min_top_score:.4f}"],
        )

    if incident_exceedance is not None and incident_exceedance <= HEALTHY_EXCEEDANCE_THRESHOLD:
        metrics_only = set(modalities_present) <= {"metrics"}
        if metrics_only or not score_is_calibrated:
            return SufficiencyDecision(
                status="INSUFFICIENT_EVIDENCE" if metrics_only else "LOW_CONFIDENCE",
                top_candidate_service_id=top_svc,
                top_candidate_score=float(top_score),
                margin_over_second=margin,
                modalities_present=sorted(set(modalities_present)),
                supporting_signal_count=supporting_signal_count,
                contradiction_count=contradiction_count,
                reasons=[
                    "metrics_within_healthy_range:"
                    f"{incident_exceedance:.4f}<={HEALTHY_EXCEEDANCE_THRESHOLD:.4f}"
                ],
            )
        if top_score <= quiet_calibrated_min_top_score:
            return SufficiencyDecision(
                status="LOW_CONFIDENCE",
                top_candidate_service_id=top_svc,
                top_candidate_score=float(top_score),
                margin_over_second=margin,
                modalities_present=sorted(set(modalities_present)),
                supporting_signal_count=supporting_signal_count,
                contradiction_count=contradiction_count,
                reasons=[
                    "quiet_metrics_calibrated_score_below_threshold:"
                    f"{top_score:.4f}<={quiet_calibrated_min_top_score:.4f}"
                ],
            )

    if margin < min_margin:
        return SufficiencyDecision(
            status="LOW_CONFIDENCE",
            top_candidate_service_id=top_svc,
            top_candidate_score=float(top_score),
            margin_over_second=margin,
            modalities_present=sorted(set(modalities_present)),
            supporting_signal_count=supporting_signal_count,
            contradiction_count=contradiction_count,
            reasons=[f"margin_below_threshold:{margin:.4f}<{min_margin:.4f}"],
        )

    if confidence_candidates is not None and min_confidence_score is not None:
        conf_decision = evaluate_evidence_sufficiency(
            ranked_candidates=confidence_candidates,
            modalities_present=modalities_present,
            supporting_signal_count=supporting_signal_count,
            contradiction_count=contradiction_count,
            data_quality_failed=data_quality_failed,
            min_top_score=min_confidence_score,
            min_margin=min_margin,
            min_modalities=min_modalities,
            incident_exceedance=incident_exceedance,
            score_is_calibrated=score_is_calibrated,
            quiet_calibrated_min_top_score=quiet_calibrated_min_top_score,
        )
        if conf_decision.status != "SUPPORTED_HYPOTHESIS":
            return SufficiencyDecision(
                status=conf_decision.status,
                top_candidate_service_id=top_svc,
                top_candidate_score=float(top_score),
                margin_over_second=margin,
                modalities_present=sorted(set(modalities_present)),
                supporting_signal_count=supporting_signal_count,
                contradiction_count=contradiction_count,
                reasons=[f"decoupled_confidence_gate:{r}" for r in conf_decision.reasons],
            )

    return SufficiencyDecision(
        status="SUPPORTED_HYPOTHESIS",
        top_candidate_service_id=top_svc,
        top_candidate_score=float(top_score),
        margin_over_second=margin,
        modalities_present=sorted(set(modalities_present)),
        supporting_signal_count=supporting_signal_count,
        contradiction_count=contradiction_count,
        reasons=["score_margin_and_evidence_checks_passed"],
    )
