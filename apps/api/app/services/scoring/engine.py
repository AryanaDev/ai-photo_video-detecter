from __future__ import annotations

from typing import Any

from app.models.domain import (
    LayerContradiction,
    LayerExecutionResult,
    LayerKey,
    LayerStatus,
    ScoringResult,
    Severity,
    VerdictLabel,
)


def clamp(value: float, low: float, high: float) -> float:
    return max(low, min(value, high))


class ScoringEngine:
    def __init__(self, config: dict[str, Any]) -> None:
        self.config = config

    def score(self, layer_results: list[LayerExecutionResult]) -> ScoringResult:
        results_map = {item.layer_key.value: item for item in layer_results}
        contradictions = self._build_cross_layer_contradictions(results_map)
        contradictions.extend(
            contradiction
            for item in layer_results
            for contradiction in item.candidate_contradictions
        )

        layer_weights = self.config["layerWeights"]
        status_modifiers = self.config["confidenceModifiers"]
        contradiction_penalties = self.config["contradictionPenalties"]

        weighted_sum = 0.0
        total_weight = 0.0
        confidence_sum = 0.0
        breakdown_layers: list[dict[str, Any]] = []

        for layer_key, weight in layer_weights.items():
            result = results_map.get(layer_key)
            if result is None:
                continue
            if result.status == LayerStatus.NOT_APPLICABLE:
                continue

            confidence = clamp(
                result.confidence + status_modifiers.get(result.status.value, 0.0),
                self.config["confidenceFloor"],
                1.0,
            )
            signal = clamp(result.score_signal, 0.0, 1.0)
            if result.status == LayerStatus.FAILED:
                signal = max(signal, self.config["layerFloorOnFailure"])
            adjusted_signal = (signal * confidence) + (0.5 * (1 - confidence))

            weighted_sum += adjusted_signal * weight
            total_weight += weight
            confidence_sum += confidence * weight
            breakdown_layers.append(
                {
                    "layerKey": layer_key,
                    "status": result.status.value,
                    "weight": weight,
                    "confidence": round(confidence, 4),
                    "signal": round(signal, 4),
                    "adjustedSignal": round(adjusted_signal, 4),
                }
            )

        base_score = 50 if total_weight == 0 else round((weighted_sum / total_weight) * 100)
        contradiction_penalty = sum(
            contradiction_penalties[item.severity.value] for item in contradictions
        )
        coverage = round(total_weight / sum(layer_weights.values()), 4)
        coverage_penalty = 0 if coverage >= 0.7 else round((0.7 - coverage) * 20)
        final_score = int(clamp(base_score - contradiction_penalty - coverage_penalty, 0, 100))
        average_confidence = (
            0.0 if total_weight == 0 else clamp(confidence_sum / total_weight, 0.0, 1.0)
        )
        verdict = self._derive_verdict(final_score, results_map, contradictions)
        summary = self._build_summary(final_score, verdict, results_map, contradictions)

        return ScoringResult(
            final_score=final_score,
            verdict_label=verdict,
            summary=summary,
            confidence=average_confidence,
            contradiction_items=contradictions,
            breakdown={
                "baseScore": base_score,
                "contradictionPenalty": contradiction_penalty,
                "coverage": coverage,
                "coveragePenalty": coverage_penalty,
                "averageConfidence": round(average_confidence, 4),
                "layers": breakdown_layers,
            },
        )

    def _build_cross_layer_contradictions(
        self,
        results_map: dict[str, LayerExecutionResult],
    ) -> list[LayerContradiction]:
        contradictions: list[LayerContradiction] = []
        metadata = results_map.get(LayerKey.L1_METADATA.value)
        visual = results_map.get(LayerKey.L2_VISUAL.value)
        physics = results_map.get(LayerKey.L3_PHYSICS.value)
        provenance = results_map.get(LayerKey.L4_PROVENANCE.value)

        camera_strength = float(
            (metadata.details if metadata else {}).get("camera_signature_strength", 0.0)
        )
        edit_category = (metadata.details if metadata else {}).get("edit_software_category")
        ai_risk = float((visual.details if visual else {}).get("ai_artifact_risk", 0.0))
        screen_risk = float((physics.details if physics else {}).get("screen_recapture_risk", 0.0))
        manifest_status = (provenance.details if provenance else {}).get("manifest_status")

        if camera_strength >= 0.65 and ai_risk >= 0.72:
            contradictions.append(
                LayerContradiction(
                    title="Camera metadata conflicts with visual artifact pattern",
                    detail="Strong capture metadata is present, but the visual layer still sees AI-like texture or smoothing signals.",
                    severity=Severity.MEDIUM,
                    impacted_layers=[LayerKey.L1_METADATA, LayerKey.L2_VISUAL],
                )
            )

        if camera_strength >= 0.6 and screen_risk >= 0.72:
            contradictions.append(
                LayerContradiction(
                    title="Camera provenance conflicts with screen-recapture signals",
                    detail="Metadata resembles direct capture, while the physics layer reports moire or grid patterns consistent with a display replay.",
                    severity=Severity.HIGH,
                    impacted_layers=[LayerKey.L1_METADATA, LayerKey.L3_PHYSICS],
                )
            )

        if edit_category == "generative" and manifest_status == "verified":
            contradictions.append(
                LayerContradiction(
                    title="Signed provenance conflicts with generative software tag",
                    detail="The file reports a verified provenance chain, but metadata also references software typically used for AI generation.",
                    severity=Severity.MEDIUM,
                    impacted_layers=[LayerKey.L1_METADATA, LayerKey.L4_PROVENANCE],
                )
            )

        return contradictions

    def _derive_verdict(
        self,
        final_score: int,
        results_map: dict[str, LayerExecutionResult],
        contradictions: list[LayerContradiction],
    ) -> VerdictLabel:
        metadata = results_map.get(LayerKey.L1_METADATA.value)
        visual = results_map.get(LayerKey.L2_VISUAL.value)
        physics = results_map.get(LayerKey.L3_PHYSICS.value)
        provenance = results_map.get(LayerKey.L4_PROVENANCE.value)

        ai_risk = float((visual.details if visual else {}).get("ai_artifact_risk", 0.0))
        screen_risk = float((physics.details if physics else {}).get("screen_recapture_risk", 0.0))
        manifest_status = (provenance.details if provenance else {}).get("manifest_status")
        edit_category = (metadata.details if metadata else {}).get("edit_software_category")
        contradiction_penalty = sum(
            self.config["contradictionPenalties"][item.severity.value] for item in contradictions
        )

        if manifest_status == "verified" and final_score >= 78 and contradiction_penalty <= 4:
            return VerdictLabel.REAL_CAMERA_CAPTURE
        if screen_risk >= 0.72:
            return VerdictLabel.REPLAYED_FROM_SCREEN
        if ai_risk >= 0.78 and edit_category in {"generative", "synthetic"}:
            return VerdictLabel.AI_GENERATED
        if contradiction_penalty >= 18 or (
            edit_category in {"editor", "generative"} and final_score <= 48
        ):
            return VerdictLabel.MANIPULATED
        if final_score >= 78 and contradiction_penalty <= 4:
            return VerdictLabel.REAL_CAMERA_CAPTURE
        if final_score <= 28:
            return VerdictLabel.SUSPICIOUS
        return VerdictLabel.INCONCLUSIVE

    def _build_summary(
        self,
        final_score: int,
        verdict: VerdictLabel,
        results_map: dict[str, LayerExecutionResult],
        contradictions: list[LayerContradiction],
    ) -> str:
        visual = results_map.get(LayerKey.L2_VISUAL.value)
        physics = results_map.get(LayerKey.L3_PHYSICS.value)
        provenance = results_map.get(LayerKey.L4_PROVENANCE.value)

        ai_risk = float((visual.details if visual else {}).get("ai_artifact_risk", 0.0))
        screen_risk = float((physics.details if physics else {}).get("screen_recapture_risk", 0.0))
        manifest_status = (provenance.details if provenance else {}).get(
            "manifest_status", "unsupported"
        )

        return (
            f"Trust score {final_score}/100 with verdict '{verdict.value}'. "
            f"Visual AI risk is {ai_risk:.2f}, screen-recapture risk is {screen_risk:.2f}, "
            f"and provenance state is {manifest_status}. "
            f"{len(contradictions)} contradiction signal(s) affected the final decision."
        )
