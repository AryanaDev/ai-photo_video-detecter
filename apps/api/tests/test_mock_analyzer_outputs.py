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
