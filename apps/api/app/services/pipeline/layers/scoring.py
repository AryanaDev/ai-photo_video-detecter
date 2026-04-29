from __future__ import annotations

from app.models.domain import LayerExecutionResult, LayerKey, LayerStatus
from app.services.scoring.engine import ScoringEngine


def run_scoring_layer(
    engine: ScoringEngine, prior_results: list[LayerExecutionResult]
) -> LayerExecutionResult:
    decision = engine.score(prior_results)
    report_json = decision.breakdown.get("report_json") or {}
    return LayerExecutionResult(
        layer_key=LayerKey.L6_SCORING,
        status=LayerStatus.COMPLETED,
        summary=decision.summary,
        score_signal=decision.final_score / 100.0,
        confidence=decision.confidence,
        details={
            "trust_score": decision.final_score,
            "verdict_label": decision.verdict_label.value,
            "report_json": report_json,
            "breakdown": decision.breakdown,
        },
        candidate_contradictions=decision.contradiction_items,
    )
