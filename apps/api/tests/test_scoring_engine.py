from __future__ import annotations

from app.models.domain import LayerExecutionResult, LayerKey, LayerStatus, VerdictLabel
from app.services.scoring.config import get_scoring_config
from app.services.scoring.engine import ScoringEngine
from app.core.config import Settings


def _layer(
    layer_key: LayerKey,
    *,
    status: LayerStatus = LayerStatus.COMPLETED,
    details: dict | None = None,
) -> LayerExecutionResult:
    return LayerExecutionResult(
        layer_key=layer_key,
        status=status,
        summary=f"{layer_key.value} summary",
        score_signal=0.5,
        confidence=0.7,
        details=details or {},
    )


def test_scoring_engine_favors_verified_camera_capture() -> None:
    settings = Settings.model_validate({"APP_ENV": "test"})
    engine = ScoringEngine(get_scoring_config(settings))

    decision = engine.score(
        [
            _layer(
                LayerKey.L1_METADATA,
                details={
                    "exif_present": True,
                    "camera_make": "Canon",
                    "camera_model": "R5",
                    "metadata_authenticity_score": 0.86,
                },
            ),
            _layer(LayerKey.L2_VISUAL, details={"synthetic_artifact_score": 0.12}),
            _layer(
                LayerKey.L3_PHYSICS,
                details={"natural_sensor_noise_score": 0.8, "screen_recapture_risk": 0.1},
            ),
            _layer(
                LayerKey.L4_PROVENANCE,
                details={"manifest_status": "verified", "declared_camera_origin": True},
            ),
            _layer(
                LayerKey.L5_AUDIO,
                status=LayerStatus.NOT_APPLICABLE,
                details={"status": "not_applicable"},
            ),
        ]
    )

    assert decision.final_score >= 75
    assert decision.verdict_label == VerdictLabel.LIKELY_REAL


def test_scoring_engine_flags_ai_generated_pattern() -> None:
    settings = Settings.model_validate({"APP_ENV": "test"})
    engine = ScoringEngine(get_scoring_config(settings))

    decision = engine.score(
        [
            _layer(
                LayerKey.L1_METADATA,
                details={
                    "generator_tags": ["Stable Diffusion"],
                    "metadata_authenticity_score": 0.06,
                },
            ),
            _layer(LayerKey.L2_VISUAL, details={"synthetic_artifact_score": 0.95}),
            _layer(
                LayerKey.L3_PHYSICS,
                details={"weak_sensor_noise_score": 0.72, "screen_recapture_risk": 0.2},
            ),
            _layer(
                LayerKey.L4_PROVENANCE,
                status=LayerStatus.WARNING,
                details={"manifest_status": "warning"},
            ),
            _layer(
                LayerKey.L5_AUDIO,
                status=LayerStatus.NOT_APPLICABLE,
                details={"status": "not_applicable"},
            ),
        ]
    )

    assert decision.final_score < 40
    assert decision.verdict_label == VerdictLabel.LIKELY_AI
