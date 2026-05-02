from __future__ import annotations

from app.services.scoring.contradictions import detect_contradictions
from app.services.scoring.forensics_types import (
    AudioTimelineLayerResult,
    CameraPhysicsLayerResult,
    LayerResults,
    MetadataLayerResult,
    ProvenanceLayerResult,
    VisualArtifactsLayerResult,
)


def test_detects_camera_exif_vs_screen_artifacts() -> None:
    contradictions = detect_contradictions(
        LayerResults(
            metadata=MetadataLayerResult(
                available=True,
                status="completed",
                exif_present=True,
                camera_make="Canon",
                metadata_authenticity_score=0.82,
            ),
            visual_artifacts=VisualArtifactsLayerResult(
                available=True,
                status="completed",
                synthetic_artifact_score=0.24,
            ),
            camera_physics=CameraPhysicsLayerResult(
                available=True,
                status="completed",
                screen_recapture_score=0.84,
            ),
            provenance=ProvenanceLayerResult(available=True, status="completed"),
            audio_timeline=AudioTimelineLayerResult(available=False, status="not_applicable"),
        )
    )

    assert "Camera metadata conflicts with strong screen-recapture artifacts." in contradictions


def test_detects_editor_and_audio_continuity_paths() -> None:
    contradictions = detect_contradictions(
        LayerResults(
            metadata=MetadataLayerResult(
                available=True,
                status="completed",
                editor_tags=["Photoshop"],
                social_recompression_tags=["WhatsApp"],
            ),
            visual_artifacts=VisualArtifactsLayerResult(available=True, status="completed"),
            camera_physics=CameraPhysicsLayerResult(available=True, status="completed"),
            provenance=ProvenanceLayerResult(
                available=True,
                status="completed",
                trusted_editor_chain=["Photoshop"],
            ),
            audio_timeline=AudioTimelineLayerResult(
                available=True,
                status="completed",
                continuity_risk=0.72,
            ),
        )
    )

    assert "An editor/export path is present in metadata or provenance." in contradictions
    assert "Social-platform recompression markers weaken provenance confidence." in contradictions
    assert "Audio continuity signals suggest a timeline mismatch or splice." in contradictions


def test_detects_visual_manipulation_with_weak_metadata_and_absent_provenance() -> None:
    contradictions = detect_contradictions(
        LayerResults(
            metadata=MetadataLayerResult(
                available=True,
                status="completed",
                exif_present=False,
                metadata_authenticity_score=0.32,
            ),
            visual_artifacts=VisualArtifactsLayerResult(
                available=True,
                status="completed",
                manipulation_visual_risk=0.56,
            ),
            camera_physics=CameraPhysicsLayerResult(available=True, status="completed"),
            provenance=ProvenanceLayerResult(
                available=True,
                status="completed",
                manifest_status="not_present",
            ),
            audio_timeline=AudioTimelineLayerResult(available=False, status="not_applicable"),
        )
    )

    assert "Visual manipulation risk conflicts with weak metadata and absent provenance." in contradictions
