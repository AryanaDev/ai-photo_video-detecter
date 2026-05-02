from __future__ import annotations

from app.services.scoring.forensics_types import LayerResults


def detect_contradictions(layer_results: LayerResults) -> list[str]:
    metadata = layer_results.metadata
    visual = layer_results.visual_artifacts
    physics = layer_results.camera_physics
    provenance = layer_results.provenance
    audio = layer_results.audio_timeline

    contradictions: list[str] = []

    if metadata.exif_present and physics.screen_recapture_score >= 0.68:
        contradictions.append("Camera metadata conflicts with strong screen-recapture artifacts.")

    if metadata.exif_present and visual.synthetic_artifact_score >= 0.72 and physics.weak_sensor_noise_score >= 0.55:
        contradictions.append("Camera EXIF is present, but AI-like artifacts align with weak sensor noise.")

    if not metadata.exif_present and visual.synthetic_artifact_score >= 0.72 and physics.weak_sensor_noise_score >= 0.55:
        contradictions.append("Missing EXIF, strong AI-like artifacts, and weak sensor noise align together.")

    weak_metadata = metadata.metadata_authenticity_score <= 0.35 or not metadata.exif_present
    absent_provenance = not provenance.c2pa_verified and provenance.manifest_status in {
        None,
        "not_present",
        "warning",
    }
    if visual.manipulation_visual_risk >= 0.5 and weak_metadata and absent_provenance:
        contradictions.append("Visual manipulation risk conflicts with weak metadata and absent provenance.")

    if visual.synthetic_artifact_score >= 0.45 and physics.direct_camera_origin_proof_score < 0.45:
        contradictions.append("Visual AI-like evidence aligns with weak direct camera-origin proof.")

    if visual.manipulation_visual_risk >= 0.65 and visual.synthetic_artifact_score >= 0.45:
        contradictions.append("High manipulation risk overlaps with AI-like visual evidence.")

    if (
        physics.screen_recapture_score <= 0.25
        and physics.direct_camera_origin_proof_score < 0.45
        and physics.natural_sensor_noise_score < 0.55
        and physics.demosaicing_hint_score < 0.45
    ):
        contradictions.append("Low screen replay risk does not by itself establish camera authenticity.")

    if provenance.declared_ai_generation and visual.synthetic_artifact_score < 0.4:
        contradictions.append("Declared AI provenance is present, but the visual artifact layer is comparatively weak.")

    if metadata.editor_tags or provenance.trusted_editor_chain:
        contradictions.append("An editor/export path is present in metadata or provenance.")
        if visual.synthetic_artifact_score < 0.45 and not metadata.generator_tags and not provenance.declared_ai_generation:
            contradictions.append("Edited/exported evidence should not be confused with AI generation.")

    if metadata.social_recompression_tags:
        contradictions.append("Social-platform recompression markers weaken provenance confidence.")

    if metadata.frame_rate and audio.frame_rate and abs(metadata.frame_rate - audio.frame_rate) > 0.5:
        contradictions.append("Video frame-rate metadata does not match the timeline analysis view.")

    if audio.available and audio.continuity_risk >= 0.65:
        contradictions.append("Audio continuity signals suggest a timeline mismatch or splice.")

    return contradictions
