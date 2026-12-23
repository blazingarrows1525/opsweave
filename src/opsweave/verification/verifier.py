"""Claim-level verification and evidence sufficiency gating policy (Section 14)."""

from __future__ import annotations

from opsweave.schemas.multimodal import (
    ClaimKind,
    EvidenceItem,
    SufficiencyDecision,
    VerifiedClaim,
)


def verify_claim(
    *,
    claim_id: str,
    claim_text: str,
    claim_kind: ClaimKind,
    cited_evidence_ids: list[str],
    evidence_index: dict[str, EvidenceItem],
    expected_service_id: str | None = None,
    contradicting_ids: list[str] | None = None,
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
        resolved.append(eid)

    if claim_kind in ("observation", "derived_calculation") and not resolved:
        issues.append("factual_claim_missing_resolved_evidence")

    contra_resolved = [cid for cid in (contradicting_ids or []) if cid in evidence_index]
    if contra_resolved:
        issues.append(f"contradicting_evidence_present:{len(contra_resolved)}")

    supported = (
        len(unresolved) == 0
        and not any(i.startswith("service_mismatch:") for i in issues)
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
) -> SufficiencyDecision:
    """Apply explicit, configurable abstention policy before issuing a root-cause claim.

    Thresholds MUST be calibrated on held-out validation splits before production use.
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
