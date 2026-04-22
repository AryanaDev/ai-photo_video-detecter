from __future__ import annotations

from app.core.config import Settings
from app.models.domain import LayerExecutionResult, LayerKey, LayerStatus, VerdictLabel
from app.services.scoring.config import get_scoring_config
from app.services.scoring.engine import ScoringEngine


def _layer(
    layer_key: LayerKey,
    *,
    score_signal: float,
    confidence: float,
    status: LayerStatus = LayerStatus.COMPLETED,
    details: dict | None = None,
) -> LayerExecutionResult:
    return LayerExecutionResult(
        layer_key=layer_key,
        status=status,
        summary=f"{layer_key.value} summary",
        score_signal=score_signal,
        confidence=confidence,
        details=details or {},
    )


def test_scoring_engine_favors_verified_camera_capture() -> None:
    settings = Settings.model_validate({"APP_ENV": "test"})
    engine = ScoringEngine(get_scoring_config(settings))

    decision = engine.score(
        [
            _layer(
                LayerKey.L1_METADATA,
                score_signal=0.88,
                confidence=0.92,
                details={"camera_signature_strength": 0.83, "edit_software_category": None},
            ),
            _layer(
                LayerKey.L2_VISUAL,
                score_signal=0.84,
                confidence=0.68,
                details={"ai_artifact_risk": 0.16},
            ),
            _layer(
                LayerKey.L3_PHYSICS,
                score_signal=0.79,
                confidence=0.67,
                details={"screen_recapture_risk": 0.18},
            ),
            _layer(
                LayerKey.L4_PROVENANCE,
                score_signal=0.96,
                confidence=0.95,
                details={"manifest_status": "verified"},
            ),
            _layer(
                LayerKey.L5_AUDIO,
                score_signal=0.5,
                confidence=0.0,
                status=LayerStatus.NOT_APPLICABLE,
                details={"status": "not_applicable"},
            ),
        ]
    )

    assert decision.final_score >= 75
    assert decision.verdict_label == VerdictLabel.REAL_CAMERA_CAPTURE


def test_scoring_engine_flags_ai_generated_pattern() -> None:
    settings = Settings.model_validate({"APP_ENV": "test"})
    engine = ScoringEngine(get_scoring_config(settings))

    decision = engine.score(
        [
            _layer(
                LayerKey.L1_METADATA,
                score_signal=0.18,
                confidence=0.78,
                details={"camera_signature_strength": 0.12, "edit_software_category": "generative"},
            ),
            _layer(
                LayerKey.L2_VISUAL,
                score_signal=0.05,
                confidence=0.72,
                details={"ai_artifact_risk": 0.94},
            ),
            _layer(
                LayerKey.L3_PHYSICS,
                score_signal=0.46,
                confidence=0.55,
                details={"screen_recapture_risk": 0.31},
            ),
            _layer(
                LayerKey.L4_PROVENANCE,
                score_signal=0.5,
                confidence=0.2,
                status=LayerStatus.UNSUPPORTED,
                details={"manifest_status": "unsupported"},
            ),
            _layer(
                LayerKey.L5_AUDIO,
                score_signal=0.5,
                confidence=0.0,
                status=LayerStatus.NOT_APPLICABLE,
                details={"status": "not_applicable"},
            ),
        ]
    )

    assert decision.final_score < 40
    assert decision.verdict_label == VerdictLabel.AI_GENERATED
