from __future__ import annotations

from app.services.scoring.forensics_types import (
    AILikelihoodResult,
    LayerResults,
    ProductVerdict,
)


def clamp(value: float, low: float, high: float) -> float:
    return max(low, min(value, high))


def _has_camera_metadata(layer_results: LayerResults) -> bool:
    metadata = layer_results.metadata
    return bool(metadata.exif_present and (metadata.camera_make or metadata.camera_model))


def _sensor_fingerprint_strength(layer_results: LayerResults) -> float:
    physics = layer_results.camera_physics
    jpeg_fingerprint = max(
        physics.camera_compression_fingerprint_score,
        physics.jpeg_quantization_score,
        min(physics.jpeg_quantization_hint, physics.compression_pattern_score),
    )
    return clamp(
        max(
            physics.natural_sensor_noise_score,
            physics.demosaicing_hint_score,
            jpeg_fingerprint,
            physics.direct_camera_origin_proof_score,
        ),
        0.0,
        1.0,
    )


def _label_for_score(score: int) -> str:
    if score >= 90:
        return "AI"
    if score >= 50:
        return "AI-like / Suspicious"
    return "Real / Human-Origin"


def _likelihood_label_for_score(score: int) -> str:
    if score >= 90:
        return "AI Detected"
    if score >= 50:
        return "AI-like / Suspicious"
    if score <= 10:
        return "Human / Real"
    return "Likely Human / Real"


def _reason_for_score(
    *,
    score: int,
    layer_results: LayerResults,
    synthetic_ai_probability: float,
    camera_origin_probability: float,
    verdict: ProductVerdict,
) -> str:
    metadata = layer_results.metadata
    visual = layer_results.visual_artifacts
    provenance = layer_results.provenance

    verified_ai_provenance = bool(provenance.c2pa_verified and provenance.declared_ai_generation)
    generator_metadata = bool(metadata.generator_tags)
    visual_ai_risk = max(visual.synthetic_artifact_score, visual.visual_ai_artifact_risk, visual.global_ai_score)
    strong_visual_ai = visual_ai_risk >= 0.78
    medium_visual_ai = visual_ai_risk >= 0.52
    very_strong_camera_origin = (
        camera_origin_probability >= 0.9 and _sensor_fingerprint_strength(layer_results) >= 0.78
    ) or bool(provenance.c2pa_verified and provenance.declared_camera_origin)
    strong_camera_origin = camera_origin_probability >= 0.72 and (
        _has_camera_metadata(layer_results) or _sensor_fingerprint_strength(layer_results) >= 0.65
    )
    editing_only = bool(
        (metadata.editor_tags or provenance.trusted_editor_chain or verdict == ProductVerdict.MANIPULATED)
        and not generator_metadata
        and not provenance.declared_ai_generation
        and visual_ai_risk < 0.5
        and synthetic_ai_probability < 0.5
    )

    if verified_ai_provenance:
        return "Verified provenance declares AI generation."
    if generator_metadata and strong_visual_ai:
        return "Generator metadata and visual artifacts agree on AI origin."
    if generator_metadata:
        return "Generator metadata strongly indicates synthetic origin."
    if strong_visual_ai and synthetic_ai_probability >= 0.8 and camera_origin_probability < 0.4:
        return "Strong visual AI artifacts align with weak camera-origin proof."
    if medium_visual_ai and score >= 50:
        return "Several AI-like visual signs are present, but not conclusive."
    if editing_only:
        return "Editing/export evidence exists, but that alone is not AI evidence."
    if very_strong_camera_origin and visual_ai_risk < 0.2:
        return "Strong camera provenance and sensor evidence support a real capture."
    if strong_camera_origin and visual_ai_risk < 0.3:
        return "Camera metadata and sensor fingerprints support a real capture."
    if metadata.social_recompression_tags and score < 50:
        return "Recompression markers reduce certainty, but they are not AI evidence."
    if not metadata.exif_present and score < 50:
        return "Missing EXIF alone is not direct AI evidence."
    if provenance.manifest_status == "not_present" and score < 50:
        return "Missing C2PA alone is not direct AI evidence."
    if score >= 90:
        return "Multiple AI signals agree strongly."
    if score >= 50:
        return "AI-like signals are present, but the evidence is mixed."
    return "AI evidence is weak and camera-origin proof is more plausible."


def calculate_ai_likelihood(
    *,
    layer_results: LayerResults,
    synthetic_ai_probability: float,
    camera_origin_probability: float,
    manipulation_probability: float,
    verdict: ProductVerdict,
) -> AILikelihoodResult:
    metadata = layer_results.metadata
    visual = layer_results.visual_artifacts
    provenance = layer_results.provenance
    physics = layer_results.camera_physics

    visual_ai_risk = clamp(
        max(visual.synthetic_artifact_score, visual.visual_ai_artifact_risk, visual.global_ai_score),
        0.0,
        1.0,
    )
    sensor_fingerprint_strength = _sensor_fingerprint_strength(layer_results)
    jpeg_fingerprint = max(
        physics.camera_compression_fingerprint_score,
        physics.jpeg_quantization_score,
        min(physics.jpeg_quantization_hint, physics.compression_pattern_score),
    )
    direct_camera_origin_proof = clamp(physics.direct_camera_origin_proof_score, 0.0, 1.0)
    verified_ai_provenance = bool(provenance.c2pa_verified and provenance.declared_ai_generation)
    generator_metadata = bool(metadata.generator_tags)
    declared_ai_provenance = bool(provenance.declared_ai_generation)
    strong_visual_ai = visual_ai_risk >= 0.78
    medium_visual_ai = visual_ai_risk >= 0.52
    strong_camera_metadata = _has_camera_metadata(layer_results) and metadata.metadata_authenticity_score >= 0.75
    verified_camera_origin = bool(provenance.c2pa_verified and provenance.declared_camera_origin)
    camera_capture_chain = (
        strong_camera_metadata
        and physics.natural_sensor_noise_score >= 0.7
        and (jpeg_fingerprint >= 0.6 or physics.demosaicing_hint_score >= 0.6)
    )
    strong_camera_origin = camera_origin_probability >= 0.72 and (
        verified_camera_origin or strong_camera_metadata or sensor_fingerprint_strength >= 0.65
    )
    very_strong_camera_origin = (
        verified_camera_origin
        or (
            camera_origin_probability >= 0.92
            and camera_capture_chain
            and sensor_fingerprint_strength >= 0.78
            and direct_camera_origin_proof >= 0.75
        )
    )
    weak_camera_origin = camera_origin_probability < 0.35
    weak_sensor_origin = sensor_fingerprint_strength < 0.35 or physics.weak_sensor_origin
    model_visual_agreement = (
        synthetic_ai_probability >= 0.65
        and visual_ai_risk >= 0.55
        and visual.model_agreement >= 0.45
    ) or (synthetic_ai_probability >= 0.82 and strong_visual_ai)
    meaningful_ai_evidence = bool(
        generator_metadata
        or declared_ai_provenance
        or visual_ai_risk >= 0.5
        or synthetic_ai_probability >= 0.5
    )

    score = (
        synthetic_ai_probability * 24.0
        + visual_ai_risk * 38.0
        + (14.0 if strong_visual_ai else 6.0 if medium_visual_ai else 0.0)
        + (8.0 * visual.model_agreement)
        + (10.0 if model_visual_agreement else 0.0)
        + (8.0 if visual_ai_risk >= 0.55 and weak_camera_origin else 0.0)
        + (6.0 if visual_ai_risk >= 0.55 and weak_sensor_origin else 0.0)
        + (4.0 if visual.noise_synthetic_score >= 0.55 else 0.0)
    )

    if generator_metadata:
        score = max(score, 96.0)
    if verified_ai_provenance:
        score = max(score, 99.0)
    elif declared_ai_provenance and visual_ai_risk >= 0.45:
        score = max(score, 92.0)
    if (
        strong_visual_ai
        and synthetic_ai_probability >= 0.82
        and weak_camera_origin
        and weak_sensor_origin
        and direct_camera_origin_proof < 0.35
    ):
        score = max(score, 92.0)
    elif medium_visual_ai and synthetic_ai_probability >= 0.55 and weak_camera_origin:
        score = max(score, 58.0)

    editing_only = bool(
        (metadata.editor_tags or provenance.trusted_editor_chain or verdict == ProductVerdict.MANIPULATED)
        and not generator_metadata
        and not declared_ai_provenance
        and visual_ai_risk < 0.5
        and synthetic_ai_probability < 0.5
    )
    social_only = bool(
        metadata.social_recompression_tags
        and not meaningful_ai_evidence
        and not metadata.editor_tags
    )
    missing_exif_only = bool(
        not metadata.exif_present
        and not meaningful_ai_evidence
        and not metadata.editor_tags
        and not metadata.social_recompression_tags
    )
    missing_c2pa_only = bool(
        provenance.manifest_status == "not_present"
        and not meaningful_ai_evidence
        and not metadata.editor_tags
        and not metadata.social_recompression_tags
    )

    if very_strong_camera_origin and visual_ai_risk < 0.2 and not generator_metadata and not declared_ai_provenance:
        score = min(score, 6.0)
    elif strong_camera_origin and visual_ai_risk < 0.3 and synthetic_ai_probability < 0.35:
        score = min(score, 18.0)
    elif (
        camera_origin_probability >= 0.65
        and sensor_fingerprint_strength >= 0.55
        and direct_camera_origin_proof >= 0.55
        and visual_ai_risk < 0.35
    ):
        score = min(score, 35.0)

    if editing_only:
        score = min(score, 42.0)
    if social_only:
        score = min(score, 28.0)
    if missing_exif_only:
        score = min(score, 30.0)
    if missing_c2pa_only:
        score = min(score, 24.0)
    if verdict == ProductVerdict.SCREEN_REPLAY and not meaningful_ai_evidence:
        score = min(score, 35.0)

    if manipulation_probability >= 0.6 and meaningful_ai_evidence:
        score = max(score, 54.0)

    ai_likelihood_score = int(round(clamp(score, 0.0, 100.0)))
    human_score = 100 - ai_likelihood_score
    result_label = _label_for_score(ai_likelihood_score)
    ai_likelihood_label = _likelihood_label_for_score(ai_likelihood_score)
    ai_likelihood_reason = _reason_for_score(
        score=ai_likelihood_score,
        layer_results=layer_results,
        synthetic_ai_probability=synthetic_ai_probability,
        camera_origin_probability=camera_origin_probability,
        verdict=verdict,
    )

    return AILikelihoodResult(
        ai_likelihood_score=ai_likelihood_score,
        human_score=human_score,
        result_label=result_label,
        ai_likelihood_label=ai_likelihood_label,
        ai_likelihood_reason=ai_likelihood_reason,
    )
