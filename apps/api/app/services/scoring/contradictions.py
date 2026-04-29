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

    if provenance.declared_ai_generation and visual.synthetic_artifact_score < 0.4:
        contradictions.append("Declared AI provenance is present, but the visual artifact layer is comparatively weak.")

    if metadata.editor_tags or provenance.trusted_editor_chain:
        contradictions.append("An editor/export path is present in metadata or provenance.")

    if metadata.social_recompression_tags:
        contradictions.append("Social-platform recompression markers weaken provenance confidence.")

    if metadata.frame_rate and audio.frame_rate and abs(metadata.frame_rate - audio.frame_rate) > 0.5:
        contradictions.append("Video frame-rate metadata does not match the timeline analysis view.")

    if audio.available and audio.continuity_risk >= 0.65:
        contradictions.append("Audio continuity signals suggest a timeline mismatch or splice.")

    return contradictions
