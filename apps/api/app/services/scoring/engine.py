from __future__ import annotations

from typing import Any

from app.models.domain import (
    LayerContradiction,
    LayerExecutionResult,
    LayerKey,
    ScoringResult,
    Severity,
    VerdictLabel,
)
from app.services.scoring.forensics_types import ProductVerdict
from app.services.scoring.fusion import (
    build_layer_results,
    fuse_layer_results,
    structured_result_to_dict,
)


def _map_verdict(verdict: ProductVerdict) -> VerdictLabel:
    mapping = {
        ProductVerdict.LIKELY_REAL: VerdictLabel.LIKELY_REAL,
        ProductVerdict.LIKELY_AI: VerdictLabel.LIKELY_AI,
        ProductVerdict.MANIPULATED: VerdictLabel.MANIPULATED,
        ProductVerdict.SCREEN_REPLAY: VerdictLabel.REPLAYED_SCREEN,
        ProductVerdict.SUSPICIOUS: VerdictLabel.SUSPICIOUS,
        ProductVerdict.INCONCLUSIVE: VerdictLabel.INCONCLUSIVE,
    }
    return mapping[verdict]


def _severity_for_contradiction(message: str) -> Severity:
    lowered = message.lower()
    if "screen" in lowered or "ai-like" in lowered or "splice" in lowered:
        return Severity.HIGH
    if "editor" in lowered or "recompression" in lowered:
        return Severity.LOW
    return Severity.MEDIUM


def _impacted_layers(message: str) -> list[LayerKey]:
    lowered = message.lower()
    impacted: list[LayerKey] = []
    if "metadata" in lowered or "exif" in lowered or "editor" in lowered or "recompression" in lowered:
        impacted.append(LayerKey.L1_METADATA)
    if "visual" in lowered or "ai-like" in lowered:
        impacted.append(LayerKey.L2_VISUAL)
    if "screen" in lowered or "sensor noise" in lowered:
        impacted.append(LayerKey.L3_PHYSICS)
    if "provenance" in lowered or "c2pa" in lowered or "declared ai" in lowered:
        impacted.append(LayerKey.L4_PROVENANCE)
    if "audio" in lowered or "timeline" in lowered or "splice" in lowered:
        impacted.append(LayerKey.L5_AUDIO)
    return impacted or [LayerKey.L6_SCORING]


class ScoringEngine:
    def __init__(self, config: dict[str, Any]) -> None:
        self.config = config

    def score(self, layer_results: list[LayerExecutionResult]) -> ScoringResult:
        normalized_layers, _context = build_layer_results(layer_results)
        structured = fuse_layer_results(normalized_layers)
        report_json = structured_result_to_dict(structured)
        contradictions = [
            LayerContradiction(
                title="Cross-layer contradiction",
                detail=message,
                severity=_severity_for_contradiction(message),
                impacted_layers=_impacted_layers(message),
            )
            for message in structured.contradictions
        ]
        contradictions.extend(
            contradiction
            for item in layer_results
            for contradiction in item.candidate_contradictions
        )

        summary = (
            f"{structured.result_label} with AI score {structured.ai_likelihood_score}/100 "
            f"and real/human-origin score {structured.human_score}/100. "
            + " ".join(structured.top_reasons[:2])
        ).strip()

        return ScoringResult(
            final_score=structured.final_trust_score,
            verdict_label=_map_verdict(structured.verdict),
            summary=summary,
            confidence=structured.confidence,
            contradiction_items=contradictions,
            breakdown={
                "report_json": report_json,
                "top_reasons": structured.top_reasons,
                "warnings": structured.warnings,
                "contradictions": structured.contradictions,
            },
        )
