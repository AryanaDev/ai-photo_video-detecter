from __future__ import annotations

from app.models.domain import LayerExecutionResult, LayerKey, LayerStatus
from app.services.scoring.fusion import build_layer_results, fuse_layer_results


def _layer(
    layer_key: LayerKey,
    *,
    status: LayerStatus = LayerStatus.COMPLETED,
    details: dict | None = None,
    warnings: list[str] | None = None,
) -> LayerExecutionResult:
    return LayerExecutionResult(
        layer_key=layer_key,
        status=status,
        summary=f"{layer_key.value} summary",
        score_signal=0.5,
        confidence=0.7,
        details=details or {},
        warnings=warnings or [],
    )


def _fuse(*layers: LayerExecutionResult):
    normalized, _ = build_layer_results(list(layers))
    return fuse_layer_results(normalized)


def test_missing_exif_alone_is_not_likely_ai() -> None:
    result = _fuse(
        _layer(
            LayerKey.L1_METADATA,
            details={
                "exif_present": False,
                "metadata_authenticity_score": 0.22,
                "stripped_metadata_risk": 0.8,
            },
            warnings=["Camera EXIF metadata was not found."],
        ),
        _layer(LayerKey.L2_VISUAL, details={"synthetic_artifact_score": 0.22}),
        _layer(
            LayerKey.L3_PHYSICS,
            details={"natural_sensor_noise_score": 0.45, "weak_sensor_noise_score": 0.18},
        ),
        _layer(LayerKey.L4_PROVENANCE, details={"manifest_status": "not_present"}),
        _layer(LayerKey.L5_AUDIO, status=LayerStatus.NOT_APPLICABLE, details={"status": "not_applicable"}),
    )

    assert result.verdict.value != "likely_ai"
    assert result.verdict.value == "inconclusive"
    assert result.confidence < 0.5
    assert result.binary_decision.value == "uncertain"
    assert result.ai_likelihood_score < 50
    assert result.human_score == 100 - result.ai_likelihood_score
    assert result.result_label == "Real / Human-Origin"


def test_missing_c2pa_alone_is_not_likely_ai() -> None:
    result = _fuse(
        _layer(
            LayerKey.L1_METADATA,
            details={
                "exif_present": True,
                "camera_make": "Canon",
                "camera_model": "R5",
                "metadata_authenticity_score": 0.78,
            },
        ),
        _layer(LayerKey.L2_VISUAL, details={"synthetic_artifact_score": 0.18}),
        _layer(
            LayerKey.L3_PHYSICS,
            details={"natural_sensor_noise_score": 0.7, "screen_recapture_risk": 0.12},
        ),
        _layer(LayerKey.L4_PROVENANCE, details={"manifest_status": "not_present"}),
        _layer(LayerKey.L5_AUDIO, status=LayerStatus.NOT_APPLICABLE, details={"status": "not_applicable"}),
    )

    assert result.verdict.value == "likely_real"
    assert result.verdict.value != "likely_ai"
    assert result.synthetic_ai_probability < 0.35
    assert result.binary_decision.value == "uncertain"
    assert result.ai_likelihood_score < 50
    assert result.human_score == 100 - result.ai_likelihood_score
    assert result.result_label == "Real / Human-Origin"


def test_medium_suspicious_visual_and_weak_origin_is_not_inconclusive() -> None:
    result = _fuse(
        _layer(
            LayerKey.L1_METADATA,
            details={
                "exif_present": False,
                "metadata_authenticity_score": 0.32,
                "stripped_metadata_risk": 0.7,
            },
        ),
        _layer(
            LayerKey.L2_VISUAL,
            details={"synthetic_artifact_score": 0.39, "manipulation_visual_risk": 0.56},
        ),
        _layer(
            LayerKey.L3_PHYSICS,
            details={"natural_sensor_noise_score": 0.22, "screen_recapture_risk": 0.14},
        ),
        _layer(LayerKey.L4_PROVENANCE, details={"manifest_status": "not_present"}),
        _layer(LayerKey.L5_AUDIO, status=LayerStatus.NOT_APPLICABLE, details={"status": "not_applicable"}),
    )

    assert result.verdict.value == "suspicious"
    assert result.verdict.value != "inconclusive"
    assert 41 <= result.final_trust_score <= 55
    assert any("Visual AI artifacts" in reason for reason in result.top_reasons)
    assert any("Manipulation signs" in reason for reason in result.top_reasons)
    assert any("No verified provenance" in reason for reason in result.top_reasons)
    assert result.binary_decision.value == "uncertain"
    assert result.binary_confidence < 90
    assert result.binary_reason == "Suspicious evidence exists, but not enough for a 90% AI/Real decision."


def test_medium_ai_visual_signs_land_in_ai_like_band() -> None:
    result = _fuse(
        _layer(
            LayerKey.L1_METADATA,
            details={
                "exif_present": False,
                "metadata_authenticity_score": 0.24,
                "stripped_metadata_risk": 0.78,
            },
        ),
        _layer(
            LayerKey.L2_VISUAL,
            details={"synthetic_artifact_score": 0.64, "manipulation_visual_risk": 0.32},
        ),
        _layer(
            LayerKey.L3_PHYSICS,
            details={"weak_sensor_noise_score": 0.42, "natural_sensor_noise_score": 0.18},
        ),
        _layer(LayerKey.L4_PROVENANCE, details={"manifest_status": "not_present"}),
        _layer(LayerKey.L5_AUDIO, status=LayerStatus.NOT_APPLICABLE, details={"status": "not_applicable"}),
    )

    assert result.ai_likelihood_score >= 50
    assert result.ai_likelihood_score <= 89
    assert result.result_label == "AI-like / Suspicious"
    assert result.ai_likelihood_label == "AI-like / Suspicious"


def test_low_screen_replay_risk_without_sensor_origin_proof_stays_neutral() -> None:
    result = _fuse(
        _layer(
            LayerKey.L1_METADATA,
            details={"exif_present": False, "metadata_authenticity_score": 0.28},
        ),
        _layer(
            LayerKey.L2_VISUAL,
            details={"synthetic_artifact_score": 0.18, "manipulation_visual_risk": 0.22},
        ),
        _layer(
            LayerKey.L3_PHYSICS,
            details={"natural_sensor_noise_score": 0.2, "screen_recapture_risk": 0.08},
        ),
        _layer(LayerKey.L4_PROVENANCE, details={"manifest_status": "not_present"}),
        _layer(LayerKey.L5_AUDIO, status=LayerStatus.NOT_APPLICABLE, details={"status": "not_applicable"}),
    )

    assert result.verdict.value != "likely_real"
    assert result.camera_origin_probability < 0.45
    assert result.final_trust_score <= 55
    assert "Low screen replay risk stayed neutral because direct camera-origin proof was weak." in result.warnings
    assert result.binary_decision.value == "uncertain"
    assert result.ai_likelihood_score < 50
    assert result.result_label == "Real / Human-Origin"


def test_no_exif_plus_ai_artifacts_and_weak_sensor_noise_flags_likely_ai() -> None:
    result = _fuse(
        _layer(
            LayerKey.L1_METADATA,
            details={
                "exif_present": False,
                "metadata_authenticity_score": 0.18,
                "stripped_metadata_risk": 0.9,
            },
        ),
        _layer(LayerKey.L2_VISUAL, details={"synthetic_artifact_score": 0.88}),
        _layer(
            LayerKey.L3_PHYSICS,
            details={"weak_sensor_noise_score": 0.79, "screen_recapture_risk": 0.18},
        ),
        _layer(LayerKey.L4_PROVENANCE, details={"manifest_status": "warning"}),
        _layer(LayerKey.L5_AUDIO, status=LayerStatus.NOT_APPLICABLE, details={"status": "not_applicable"}),
    )

    assert result.verdict.value == "likely_ai"
    assert result.final_trust_score < 40
    assert result.binary_decision.value == "ai"
    assert result.binary_confidence >= 90
    assert result.ai_likelihood_score >= 90
    assert result.result_label == "AI"
    assert result.ai_likelihood_label == "AI Detected"


def test_strong_camera_chain_crosses_real_binary_gate() -> None:
    result = _fuse(
        _layer(
            LayerKey.L1_METADATA,
            details={
                "exif_present": True,
                "camera_make": "Nikon",
                "camera_model": "Z8",
                "metadata_authenticity_score": 0.93,
            },
        ),
        _layer(
            LayerKey.L2_VISUAL,
            details={"synthetic_artifact_score": 0.08, "manipulation_visual_risk": 0.12},
        ),
        _layer(
            LayerKey.L3_PHYSICS,
            details={
                "natural_sensor_noise_score": 0.9,
                "jpeg_quantization_hint": 0.86,
                "compression_pattern_score": 0.84,
                "screen_recapture_risk": 0.06,
            },
        ),
        _layer(LayerKey.L4_PROVENANCE, details={"manifest_status": "not_present"}),
        _layer(LayerKey.L5_AUDIO, status=LayerStatus.NOT_APPLICABLE, details={"status": "not_applicable"}),
    )

    assert result.verdict.value == "likely_real"
    assert result.camera_origin_probability >= 0.9
    assert result.final_trust_score >= 80
    assert result.binary_decision.value == "real"
    assert result.binary_confidence >= 90
    assert result.ai_likelihood_score <= 10
    assert result.human_score == 100 - result.ai_likelihood_score
    assert result.result_label == "Real / Human-Origin"
    assert result.ai_likelihood_label == "Human / Real"


def test_camera_exif_plus_screen_artifacts_returns_screen_replay() -> None:
    result = _fuse(
        _layer(
            LayerKey.L1_METADATA,
            details={
                "exif_present": True,
                "camera_make": "Sony",
                "camera_model": "A7",
                "metadata_authenticity_score": 0.8,
            },
        ),
        _layer(LayerKey.L2_VISUAL, details={"synthetic_artifact_score": 0.24}),
        _layer(
            LayerKey.L3_PHYSICS,
            details={"screen_recapture_risk": 0.86, "screen_grid_score": 0.82, "moire_score": 0.76},
        ),
        _layer(LayerKey.L4_PROVENANCE, details={"manifest_status": "not_present"}),
        _layer(LayerKey.L5_AUDIO, status=LayerStatus.NOT_APPLICABLE, details={"status": "not_applicable"}),
    )

    assert result.verdict.value == "screen_replay"
    assert result.internal_verdict.value == "likely_screen_recapture"
    assert result.final_trust_score < 40
    assert result.binary_decision.value == "uncertain"
    assert result.binary_decision.value != "real"
    assert result.ai_likelihood_score < 50
    assert result.ai_likelihood_label != "AI Detected"


def test_ai_generated_human_portrait_is_still_ai_when_origin_signals_are_strong() -> None:
    result = _fuse(
        _layer(
            LayerKey.L1_METADATA,
            details={
                "exif_present": False,
                "metadata_authenticity_score": 0.12,
                "stripped_metadata_risk": 0.86,
            },
        ),
        _layer(
            LayerKey.L2_VISUAL,
            details={
                "synthetic_artifact_score": 0.9,
                "visual_ai_artifact_risk": 0.93,
                "global_ai_score": 0.92,
                "patch_ai_score": 0.88,
                "frequency_ai_score": 0.9,
                "noise_synthetic_score": 0.82,
                "model_agreement": 0.86,
                "manipulation_visual_risk": 0.24,
            },
        ),
        _layer(
            LayerKey.L3_PHYSICS,
            details={
                "weak_sensor_noise_score": 0.78,
                "direct_camera_origin_proof_score": 0.12,
                "screen_replay_risk": 0.1,
            },
        ),
        _layer(LayerKey.L4_PROVENANCE, details={"manifest_status": "not_present"}),
        _layer(LayerKey.L5_AUDIO, status=LayerStatus.NOT_APPLICABLE, details={"status": "not_applicable"}),
    )

    assert result.ai_likelihood_score >= 90
    assert result.result_label == "AI"
