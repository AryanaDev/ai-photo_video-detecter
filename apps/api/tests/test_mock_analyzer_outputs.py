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


def test_photoshop_tag_returns_manipulated_not_ai() -> None:
    result = _fuse(
        _layer(LayerKey.L1_METADATA, details={"editor_tags": ["Photoshop"], "metadata_authenticity_score": 0.42}),
        _layer(LayerKey.L2_VISUAL, details={"synthetic_artifact_score": 0.22, "manipulation_visual_risk": 0.58}),
        _layer(LayerKey.L3_PHYSICS, details={"natural_sensor_noise_score": 0.44}),
        _layer(LayerKey.L4_PROVENANCE, details={"manifest_status": "not_present"}),
        _layer(LayerKey.L5_AUDIO, status=LayerStatus.NOT_APPLICABLE, details={"status": "not_applicable"}),
    )

    assert result.verdict.value == "manipulated"
    assert result.binary_decision.value == "uncertain"
    assert result.binary_decision.value != "ai"
    assert result.ai_likelihood_score < 50
    assert result.result_label == "Real / Human-Origin"


def test_capcut_tag_returns_manipulated_not_ai() -> None:
    result = _fuse(
        _layer(LayerKey.L1_METADATA, details={"editor_tags": ["CapCut"], "metadata_authenticity_score": 0.36}),
        _layer(LayerKey.L2_VISUAL, details={"synthetic_artifact_score": 0.2, "manipulation_visual_risk": 0.55}),
        _layer(LayerKey.L3_PHYSICS, details={"natural_sensor_noise_score": 0.38}),
        _layer(LayerKey.L4_PROVENANCE, details={"manifest_status": "not_present"}),
        _layer(
            LayerKey.L5_AUDIO,
            details={"continuity_risk": 0.22, "audio_presence": True},
        ),
    )

    assert result.verdict.value == "manipulated"
    assert result.binary_decision.value == "uncertain"
    assert result.binary_decision.value != "ai"
    assert result.ai_likelihood_score < 50
    assert result.result_label == "Real / Human-Origin"


def test_lightroom_tag_returns_manipulated_not_ai() -> None:
    result = _fuse(
        _layer(LayerKey.L1_METADATA, details={"editor_tags": ["Lightroom"], "metadata_authenticity_score": 0.44}),
        _layer(LayerKey.L2_VISUAL, details={"synthetic_artifact_score": 0.24, "manipulation_visual_risk": 0.52}),
        _layer(LayerKey.L3_PHYSICS, details={"natural_sensor_noise_score": 0.46}),
        _layer(LayerKey.L4_PROVENANCE, details={"manifest_status": "not_present"}),
        _layer(LayerKey.L5_AUDIO, status=LayerStatus.NOT_APPLICABLE, details={"status": "not_applicable"}),
    )

    assert result.verdict.value == "manipulated"
    assert result.verdict.value != "likely_ai"
    assert result.binary_decision.value == "uncertain"
    assert result.ai_likelihood_score < 50
    assert result.result_label == "Real / Human-Origin"


def test_social_recompression_lowers_confidence_only() -> None:
    base = _fuse(
        _layer(
            LayerKey.L1_METADATA,
            details={
                "exif_present": True,
                "camera_make": "Canon",
                "camera_model": "EOS",
                "metadata_authenticity_score": 0.8,
            },
        ),
        _layer(LayerKey.L2_VISUAL, details={"synthetic_artifact_score": 0.16}),
        _layer(LayerKey.L3_PHYSICS, details={"natural_sensor_noise_score": 0.72, "screen_recapture_risk": 0.12}),
        _layer(LayerKey.L4_PROVENANCE, details={"manifest_status": "not_present"}),
        _layer(LayerKey.L5_AUDIO, status=LayerStatus.NOT_APPLICABLE, details={"status": "not_applicable"}),
    )
    recompressed = _fuse(
        _layer(
            LayerKey.L1_METADATA,
            details={
                "exif_present": True,
                "camera_make": "Canon",
                "camera_model": "EOS",
                "metadata_authenticity_score": 0.8,
                "social_recompression_tags": ["WhatsApp", "Instagram"],
            },
        ),
        _layer(LayerKey.L2_VISUAL, details={"synthetic_artifact_score": 0.16}),
        _layer(LayerKey.L3_PHYSICS, details={"natural_sensor_noise_score": 0.72, "screen_recapture_risk": 0.12}),
        _layer(LayerKey.L4_PROVENANCE, details={"manifest_status": "not_present"}),
        _layer(LayerKey.L5_AUDIO, status=LayerStatus.NOT_APPLICABLE, details={"status": "not_applicable"}),
    )

    assert base.verdict.value == "likely_real"
    assert recompressed.verdict.value == "likely_real"
    assert recompressed.confidence < base.confidence
    assert base.ai_likelihood_score < 50
    assert recompressed.ai_likelihood_score < 50
    assert recompressed.result_label == "Real / Human-Origin"


def test_strong_real_camera_metadata_and_sensor_noise_returns_high_trust() -> None:
    result = _fuse(
        _layer(
            LayerKey.L1_METADATA,
            details={
                "exif_present": True,
                "camera_make": "Fujifilm",
                "camera_model": "X100V",
                "metadata_authenticity_score": 0.88,
            },
        ),
        _layer(LayerKey.L2_VISUAL, details={"synthetic_artifact_score": 0.12}),
        _layer(LayerKey.L3_PHYSICS, details={"natural_sensor_noise_score": 0.82, "screen_recapture_risk": 0.08}),
        _layer(LayerKey.L4_PROVENANCE, details={"manifest_status": "verified", "declared_camera_origin": True}),
        _layer(LayerKey.L5_AUDIO, status=LayerStatus.NOT_APPLICABLE, details={"status": "not_applicable"}),
    )

    assert result.verdict.value == "likely_real"
    assert result.final_trust_score > 70
    assert result.binary_decision.value == "real"
    assert result.binary_confidence >= 90
    assert result.ai_likelihood_score <= 10
    assert result.human_score == 100 - result.ai_likelihood_score
    assert result.result_label == "Real / Human-Origin"


def test_strong_ai_evidence_does_not_get_stuck_in_mid_range() -> None:
    result = _fuse(
        _layer(
            LayerKey.L1_METADATA,
            details={
                "generator_tags": ["Stable Diffusion"],
                "metadata_authenticity_score": 0.08,
            },
        ),
        _layer(LayerKey.L2_VISUAL, details={"synthetic_artifact_score": 0.92}),
        _layer(LayerKey.L3_PHYSICS, details={"weak_sensor_noise_score": 0.72, "screen_recapture_risk": 0.18}),
        _layer(LayerKey.L4_PROVENANCE, details={"manifest_status": "warning"}),
        _layer(LayerKey.L5_AUDIO, status=LayerStatus.NOT_APPLICABLE, details={"status": "not_applicable"}),
    )

    assert result.verdict.value == "likely_ai"
    assert result.final_trust_score < 40
    assert result.binary_decision.value == "ai"
    assert result.binary_confidence >= 90
    assert result.ai_likelihood_score >= 90
    assert result.human_score == 100 - result.ai_likelihood_score
    assert result.result_label == "AI"


def test_manipulated_media_with_strong_ai_visuals_can_cross_ai_like_threshold() -> None:
    result = _fuse(
        _layer(
            LayerKey.L1_METADATA,
            details={"editor_tags": ["Photoshop"], "metadata_authenticity_score": 0.22},
        ),
        _layer(
            LayerKey.L2_VISUAL,
            details={"synthetic_artifact_score": 0.72, "manipulation_visual_risk": 0.78},
        ),
        _layer(
            LayerKey.L3_PHYSICS,
            details={"weak_sensor_noise_score": 0.64, "screen_recapture_risk": 0.12},
        ),
        _layer(LayerKey.L4_PROVENANCE, details={"manifest_status": "not_present"}),
        _layer(LayerKey.L5_AUDIO, status=LayerStatus.NOT_APPLICABLE, details={"status": "not_applicable"}),
    )

    assert result.verdict.value in {"manipulated", "suspicious", "likely_ai"}
    assert result.ai_likelihood_score >= 50
    assert result.result_label == "AI-like / Suspicious"
    assert result.ai_likelihood_label == "AI-like / Suspicious"


def test_real_human_camera_photo_stays_real_when_origin_proof_is_strong() -> None:
    result = _fuse(
        _layer(
            LayerKey.L1_METADATA,
            details={
                "exif_present": True,
                "camera_make": "Canon",
                "camera_model": "R6",
                "metadata_authenticity_score": 0.92,
            },
        ),
        _layer(
            LayerKey.L2_VISUAL,
            details={
                "synthetic_artifact_score": 0.08,
                "visual_ai_artifact_risk": 0.09,
                "global_ai_score": 0.09,
                "model_agreement": 0.18,
            },
        ),
        _layer(
            LayerKey.L3_PHYSICS,
            details={
                "natural_sensor_noise_score": 0.86,
                "camera_compression_fingerprint_score": 0.82,
                "jpeg_quantization_score": 0.8,
                "demosaicing_hint_score": 0.79,
                "direct_camera_origin_proof_score": 0.88,
                "screen_replay_risk": 0.08,
            },
        ),
        _layer(
            LayerKey.L4_PROVENANCE,
            details={"manifest_status": "verified", "declared_camera_origin": True},
        ),
        _layer(LayerKey.L5_AUDIO, status=LayerStatus.NOT_APPLICABLE, details={"status": "not_applicable"}),
    )

    assert result.ai_likelihood_score <= 20
    assert result.result_label == "Real / Human-Origin"


def test_unavailable_tools_do_not_fake_results() -> None:
    result = _fuse(
        _layer(
            LayerKey.L1_METADATA,
            status=LayerStatus.WARNING,
            details={"exif_present": False, "metadata_authenticity_score": 0.22},
            warnings=["exiftool unavailable"],
        ),
        _layer(
            LayerKey.L2_VISUAL,
            status=LayerStatus.WARNING,
            details={"synthetic_artifact_score": 0.0},
            warnings=["Visual decoder unavailable"],
        ),
        _layer(
            LayerKey.L3_PHYSICS,
            status=LayerStatus.WARNING,
            details={"screen_recapture_risk": 0.0},
            warnings=["Physics decoder unavailable"],
        ),
        _layer(
            LayerKey.L4_PROVENANCE,
            status=LayerStatus.WARNING,
            details={"manifest_status": "warning"},
            warnings=["C2PA tooling unavailable"],
        ),
        _layer(
            LayerKey.L5_AUDIO,
            status=LayerStatus.UNSUPPORTED,
            details={"status": "unsupported"},
            warnings=["FFmpeg unavailable"],
        ),
    )

    assert result.verdict.value in {"inconclusive", "suspicious"}
    assert result.confidence < 0.75
    assert result.binary_decision.value == "uncertain"
