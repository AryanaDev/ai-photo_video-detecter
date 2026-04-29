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
    assert result.final_trust_score < 40
