from __future__ import annotations

from dataclasses import asdict
from typing import Any

from app.models.domain import LayerExecutionResult, LayerKey, LayerStatus, MediaKind
from app.services.scoring.ai_likelihood import calculate_ai_likelihood
from app.services.scoring.contradictions import detect_contradictions
from app.services.scoring.forensics_types import (
    AudioTimelineLayerResult,
    BinaryDecision,
    BinaryDecisionResult,
    CameraPhysicsLayerResult,
    ConfidenceLabel,
    ForensicAnalysisContext,
    ForensicHintBundle,
    InternalVerdict,
    LayerResults,
    MetadataLayerResult,
    ProductVerdict,
    ProvenanceLayerResult,
    StructuredForensicResult,
    VisualArtifactsLayerResult,
    create_empty_layer_results,
)


def clamp(value: float, low: float, high: float) -> float:
    return max(low, min(value, high))


def _unique(items: list[str]) -> list[str]:
    seen: set[str] = set()
    ordered: list[str] = []
    for item in items:
        if not item or item in seen:
            continue
        seen.add(item)
        ordered.append(item)
    return ordered


def _confidence_label(value: float) -> ConfidenceLabel:
    if value < 0.4:
        return ConfidenceLabel.LOW
    if value < 0.75:
        return ConfidenceLabel.MEDIUM
    return ConfidenceLabel.HIGH


def _internal_verdict(verdict: ProductVerdict) -> InternalVerdict:
    mapping = {
        ProductVerdict.LIKELY_REAL: InternalVerdict.LIKELY_CAMERA_CAPTURED,
        ProductVerdict.LIKELY_AI: InternalVerdict.LIKELY_AI_GENERATED,
        ProductVerdict.MANIPULATED: InternalVerdict.LIKELY_MANIPULATED,
        ProductVerdict.SCREEN_REPLAY: InternalVerdict.LIKELY_SCREEN_RECAPTURE,
        ProductVerdict.SUSPICIOUS: InternalVerdict.INCONCLUSIVE,
        ProductVerdict.INCONCLUSIVE: InternalVerdict.INCONCLUSIVE,
    }
    return mapping[verdict]


def build_layer_results(prior_results: list[LayerExecutionResult]) -> tuple[LayerResults, ForensicAnalysisContext]:
    results = create_empty_layer_results()
    hints = ForensicHintBundle()
    media_kind = MediaKind.IMAGE

    for item in prior_results:
        details = item.details or {}
        if item.layer_key == LayerKey.L1_METADATA:
            raw_generator_tags = list(details.get("generator_tags") or [])
            raw_editor_tags = list(details.get("editor_tags") or [])
            edit_category = str(details.get("edit_software_category") or "")
            if edit_category == "generative" and not raw_generator_tags:
                raw_generator_tags = ["Metadata software category indicates generative tooling"]
            if edit_category == "editor" and not raw_editor_tags:
                raw_editor_tags = ["Metadata software category indicates editor/export tooling"]
            media_kind = MediaKind.VIDEO if details.get("video_container") else MediaKind.IMAGE
            results.metadata = MetadataLayerResult(
                available=item.status not in {LayerStatus.FAILED},
                status=item.status.value,
                warnings=list(item.warnings),
                exif_present=bool(details.get("exif_present")),
                camera_make=details.get("camera_make"),
                camera_model=details.get("camera_model"),
                lens_info=details.get("lens_info"),
                timestamp=details.get("timestamp"),
                gps_present=details.get("gps_present"),
                orientation=details.get("orientation"),
                software_tag=details.get("software_tag"),
                edit_history_tags=list(details.get("edit_history_tags") or []),
                xmp_present=details.get("xmp_present"),
                png_text_chunks=list(details.get("png_text_chunks") or []),
                heic_metadata_present=details.get("heic_metadata_present"),
                c2pa_hint_present=details.get("c2pa_hint_present"),
                video_container=details.get("video_container"),
                video_codec=details.get("video_codec"),
                audio_codec=details.get("audio_codec"),
                frame_rate=float(details["frame_rate"]) if details.get("frame_rate") is not None else None,
                bitrate_kbps=float(details["bitrate_kbps"]) if details.get("bitrate_kbps") is not None else None,
                encoder=details.get("encoder"),
                audio_sample_rate=int(details["audio_sample_rate"])
                if details.get("audio_sample_rate") is not None
                else None,
                audio_channels=int(details["audio_channels"])
                if details.get("audio_channels") is not None
                else None,
                generator_tags=raw_generator_tags,
                editor_tags=raw_editor_tags,
                social_recompression_tags=list(details.get("social_recompression_tags") or []),
                metadata_authenticity_score=float(
                    details.get("metadata_authenticity_score", details.get("camera_signature_strength", 0.0))
                    or 0.0
                ),
                metadata_manipulation_risk=float(details.get("metadata_manipulation_risk", 0.0) or 0.0),
                stripped_metadata_risk=float(details.get("stripped_metadata_risk", 0.0) or 0.0),
            )
            hints.generator_tags = list(results.metadata.generator_tags)
            hints.editor_tags = list(results.metadata.editor_tags)
            hints.social_recompression_tags = list(results.metadata.social_recompression_tags)
            hints.warnings.extend(item.warnings)
        elif item.layer_key == LayerKey.L2_VISUAL:
            frame_count = details.get("frame_count")
            results.visual_artifacts = VisualArtifactsLayerResult(
                available=item.status not in {LayerStatus.FAILED}
                and (frame_count is None or bool(frame_count)),
                status=item.status.value,
                warnings=list(item.warnings),
                oversmoothing_score=float(details.get("oversmoothing_score", 0.0) or 0.0),
                high_frequency_weakness_score=float(
                    details.get("high_frequency_weakness_score", details.get("oversmoothing_score", 0.0)) or 0.0
                ),
                repeated_texture_score=float(
                    details.get("repeated_texture_score", details.get("texture_repeat_score", 0.0)) or 0.0
                ),
                edge_blending_anomaly_score=float(
                    details.get("edge_blending_anomaly_score", details.get("detail_inconsistency_score", 0.0)) or 0.0
                ),
                text_logo_distortion_hint=float(
                    details.get("text_logo_distortion_hint", details.get("text_distortion_risk", 0.0)) or 0.0
                ),
                face_hand_geometry_hook=str(details.get("face_hand_geometry_hook", "unavailable")),
                diffusion_like_texture_score=float(
                    details.get("diffusion_like_texture_score", details.get("texture_repeat_score", 0.0)) or 0.0
                ),
                unnatural_lighting_hint=float(
                    details.get("unnatural_lighting_hint", details.get("banding_score", 0.0)) or 0.0
                ),
                synthetic_artifact_score=float(
                    details.get(
                        "synthetic_artifact_score",
                        details.get("visual_ai_artifact_risk", details.get("ai_artifact_risk", 0.0)),
                    )
                    or 0.0
                ),
                visual_ai_artifact_risk=float(
                    details.get("visual_ai_artifact_risk", details.get("ai_artifact_risk", 0.0)) or 0.0
                ),
                global_ai_score=float(
                    details.get("global_ai_score", details.get("visual_ai_artifact_risk", 0.0)) or 0.0
                ),
                patch_ai_score=float(details.get("patch_ai_score", 0.0) or 0.0),
                frequency_ai_score=float(details.get("frequency_ai_score", 0.0) or 0.0),
                noise_synthetic_score=float(details.get("noise_synthetic_score", 0.0) or 0.0),
                model_agreement=float(details.get("model_agreement", 0.0) or 0.0),
                manipulation_visual_risk=float(details.get("manipulation_visual_risk", 0.0) or 0.0),
                temporal_inconsistency_score=float(details.get("temporal_inconsistency_score", 0.0) or 0.0),
                computed_signals=list(details.get("computed_signals") or []),
            )
        elif item.layer_key == LayerKey.L3_PHYSICS:
            frame_count = details.get("frame_count")
            natural_sensor_noise_score = float(details.get("natural_sensor_noise_score", 0.0) or 0.0)
            weak_sensor_noise_score = float(details.get("weak_sensor_noise_score", 0.0) or 0.0)
            jpeg_quantization_hint = float(details.get("jpeg_quantization_hint", 0.0) or 0.0)
            jpeg_quantization_score = float(
                details.get("jpeg_quantization_score", details.get("jpeg_quantization_hint", 0.0)) or 0.0
            )
            camera_compression_fingerprint_score = float(
                details.get("camera_compression_fingerprint_score", details.get("compression_pattern_score", 0.0))
                or 0.0
            )
            compression_pattern_score = float(details.get("compression_pattern_score", 0.0) or 0.0)
            demosaicing_hint_score = float(details.get("demosaicing_hint_score", 0.0) or 0.0)
            direct_camera_origin_proof_score = float(details.get("direct_camera_origin_proof_score", 0.0) or 0.0)
            if direct_camera_origin_proof_score <= 0.0:
                direct_camera_origin_proof_score = clamp(
                    (natural_sensor_noise_score * 0.42)
                    + (max(camera_compression_fingerprint_score, compression_pattern_score) * 0.24)
                    + (max(jpeg_quantization_score, jpeg_quantization_hint) * 0.14)
                    + (demosaicing_hint_score * 0.2),
                    0.0,
                    1.0,
                )
            results.camera_physics = CameraPhysicsLayerResult(
                available=item.status not in {LayerStatus.FAILED}
                and (frame_count is None or bool(frame_count)),
                status=item.status.value,
                warnings=list(item.warnings),
                natural_sensor_noise_score=natural_sensor_noise_score,
                weak_sensor_noise_score=weak_sensor_noise_score,
                jpeg_quantization_hint=jpeg_quantization_hint,
                jpeg_quantization_score=jpeg_quantization_score,
                camera_compression_fingerprint_score=camera_compression_fingerprint_score,
                compression_pattern_score=compression_pattern_score,
                demosaicing_hint_score=demosaicing_hint_score,
                direct_camera_origin_proof_score=direct_camera_origin_proof_score,
                weak_sensor_origin=bool(
                    details.get("weak_sensor_origin")
                    or (weak_sensor_noise_score >= 0.55 and direct_camera_origin_proof_score < 0.45)
                ),
                screen_grid_score=float(details.get("screen_grid_score", 0.0) or 0.0),
                moire_score=float(details.get("moire_score", 0.0) or 0.0),
                periodicity_score=float(details.get("periodicity_score", 0.0) or 0.0),
                refresh_banding_score=float(details.get("refresh_banding_score", 0.0) or 0.0),
                glare_recapture_score=float(details.get("glare_recapture_score", 0.0) or 0.0),
                screen_recapture_score=float(
                    details.get(
                        "screen_recapture_score",
                        details.get("screen_replay_risk", details.get("screen_recapture_risk", 0.0)),
                    )
                    or 0.0
                ),
                screen_replay_risk=float(
                    details.get("screen_replay_risk", details.get("screen_recapture_risk", 0.0)) or 0.0
                ),
            )
        elif item.layer_key == LayerKey.L4_PROVENANCE:
            results.provenance = ProvenanceLayerResult(
                available=item.status not in {LayerStatus.FAILED},
                status=item.status.value,
                warnings=list(item.warnings),
                c2pa_presence=bool(details.get("c2pa_presence")),
                c2pa_verified=str(details.get("manifest_status")) == "verified",
                declared_ai_generation=bool(details.get("declared_ai_generation")),
                declared_camera_origin=bool(details.get("declared_camera_origin")),
                trusted_editor_chain=list(details.get("trusted_editor_chain") or []),
                signed_export_chain=list(details.get("signed_export_chain") or []),
                watermark_hints=list(details.get("watermark_hints") or []),
                manifest_status=details.get("manifest_status"),
            )
        elif item.layer_key == LayerKey.L5_AUDIO:
            status_value = item.status.value
            results.audio_timeline = AudioTimelineLayerResult(
                available=status_value not in {"failed", "not_applicable", "unsupported"},
                status=status_value,
                warnings=list(item.warnings),
                frame_rate=float(details["frame_rate"]) if details.get("frame_rate") is not None else None,
                duration_seconds=float(details["duration_seconds"])
                if details.get("duration_seconds") is not None
                else None,
                audio_presence=details.get("audio_presence"),
                temporal_flicker_hint=float(details.get("temporal_flicker_hint", 0.0) or 0.0),
                motion_inconsistency_hint=float(details.get("motion_inconsistency_hint", 0.0) or 0.0),
                identity_drift_hint=str(details.get("identity_drift_hint", "unavailable")),
                splice_point_hint=float(details.get("splice_point_hint", 0.0) or 0.0),
                room_tone_continuity_hint=float(details["room_tone_continuity_hint"])
                if details.get("room_tone_continuity_hint") is not None
                else None,
                lip_sync_hint=str(details.get("lip_sync_hint", "unavailable")),
                continuity_risk=float(details.get("continuity_risk", 0.0) or 0.0),
            )

    context = ForensicAnalysisContext(media_kind=media_kind, hints=hints)
    context.tool_warnings = _unique(
        results.metadata.warnings
        + results.visual_artifacts.warnings
        + results.camera_physics.warnings
        + results.provenance.warnings
        + results.audio_timeline.warnings
    )
    return results, context


def structured_result_to_dict(result: StructuredForensicResult) -> dict[str, Any]:
    return {
        "camera_origin_probability": round(result.camera_origin_probability, 4),
        "synthetic_ai_probability": round(result.synthetic_ai_probability, 4),
        "manipulation_probability": round(result.manipulation_probability, 4),
        "screen_recapture_probability": round(result.screen_recapture_probability, 4),
        "provenance_confidence": round(result.provenance_confidence, 4),
        "visual_ai_artifact_risk": round(
            float(result.layer_results["visual_artifacts"].get("visual_ai_artifact_risk", 0.0)),
            4,
        ),
        "direct_camera_origin_proof_score": round(
            float(result.layer_results["camera_physics"].get("direct_camera_origin_proof_score", 0.0)),
            4,
        ),
        "ai_score": result.ai_likelihood_score,
        "ai_likelihood_score": result.ai_likelihood_score,
        "human_score": result.human_score,
        "real_score": result.human_score,
        "human_origin_score": result.human_score,
        "result_label": result.result_label,
        "ai_likelihood_label": result.ai_likelihood_label,
        "ai_likelihood_reason": result.ai_likelihood_reason,
        "final_trust_score": result.final_trust_score,
        "verdict": result.verdict.value,
        "internal_verdict": result.internal_verdict.value,
        "confidence": round(result.confidence, 4),
        "confidence_label": result.confidence_label.value.title(),
        "binary_decision": result.binary_decision.value,
        "binary_confidence": result.binary_confidence,
        "binary_reason": result.binary_reason,
        "top_reasons": result.top_reasons,
        "warnings": result.warnings,
        "contradictions": result.contradictions,
        "layer_results": result.layer_results,
    }


def _has_camera_metadata(metadata: MetadataLayerResult) -> bool:
    return bool(metadata.exif_present and (metadata.camera_make or metadata.camera_model))


def _verified_camera_provenance(provenance: ProvenanceLayerResult) -> bool:
    return bool(provenance.c2pa_verified and provenance.declared_camera_origin)


def _sensor_fingerprint_strength(physics: CameraPhysicsLayerResult) -> float:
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


def apply_high_confidence_gate(
    *,
    layer_results: LayerResults,
    synthetic_ai_probability: float,
    camera_origin_probability: float,
    final_trust_score: int,
    confidence: float,
    contradictions: list[str],
) -> BinaryDecisionResult:
    metadata = layer_results.metadata
    visual = layer_results.visual_artifacts
    physics = layer_results.camera_physics
    provenance = layer_results.provenance

    weak_metadata = metadata.metadata_authenticity_score <= 0.35 or not metadata.exif_present
    weak_provenance = not provenance.c2pa_verified
    weak_sensor_origin = _sensor_fingerprint_strength(physics) < 0.65
    strong_confidence = confidence >= 0.75
    ai_probability_pct = int(round(synthetic_ai_probability * 100))
    real_probability_pct = int(round(camera_origin_probability * 100))
    uncertain_confidence = max(ai_probability_pct, real_probability_pct)

    verified_ai_provenance = bool(provenance.c2pa_verified and provenance.declared_ai_generation)
    generator_metadata = bool(metadata.generator_tags)
    strong_visual_ai_chain = (
        visual.synthetic_artifact_score >= 0.75
        and weak_sensor_origin
        and weak_metadata
        and weak_provenance
    )
    independent_ai_signal_count = sum(
        [
            1 if generator_metadata else 0,
            1 if provenance.declared_ai_generation else 0,
            1 if visual.synthetic_artifact_score >= 0.75 else 0,
            1 if physics.weak_sensor_noise_score >= 0.55 and weak_sensor_origin else 0,
        ]
    )
    ai_gate_evidence = (
        verified_ai_provenance
        or generator_metadata
        or strong_visual_ai_chain
        or independent_ai_signal_count >= 2
    )
    if synthetic_ai_probability >= 0.9 and strong_confidence and ai_gate_evidence:
        return BinaryDecisionResult(
            binary_decision=BinaryDecision.AI,
            binary_confidence=ai_probability_pct,
            binary_reason="Strong AI evidence crossed the 90% high-confidence decision gate.",
        )

    jpeg_fingerprint = min(physics.jpeg_quantization_hint, physics.compression_pattern_score)
    camera_metadata_strong = _has_camera_metadata(metadata) and metadata.metadata_authenticity_score >= 0.85
    camera_sensor_chain = (
        camera_metadata_strong
        and physics.natural_sensor_noise_score >= 0.75
        and (jpeg_fingerprint >= 0.65 or physics.demosaicing_hint_score >= 0.65)
    )
    low_risk_visuals = (
        visual.synthetic_artifact_score < 0.25
        and visual.manipulation_visual_risk < 0.35
        and physics.screen_recapture_score < 0.35
    )
    serious_contradictions = [
        item for item in contradictions if "Social-platform recompression" not in item
    ]
    real_gate_evidence = _verified_camera_provenance(provenance) or camera_sensor_chain
    if (
        camera_origin_probability >= 0.9
        and final_trust_score >= 80
        and strong_confidence
        and real_gate_evidence
        and low_risk_visuals
        and not serious_contradictions
    ):
        return BinaryDecisionResult(
            binary_decision=BinaryDecision.REAL,
            binary_confidence=real_probability_pct,
            binary_reason="Strong camera-origin evidence crossed the 90% high-confidence decision gate.",
        )

    if max(synthetic_ai_probability, camera_origin_probability) >= 0.8:
        reason = "Evidence is strong but does not satisfy the 90% high-confidence AI/Real decision gate."
    elif (
        visual.synthetic_artifact_score >= 0.35
        or visual.manipulation_visual_risk >= 0.5
        or layer_results.provenance.trusted_editor_chain
        or metadata.editor_tags
    ):
        reason = "Suspicious evidence exists, but not enough for a 90% AI/Real decision."
    else:
        reason = "Evidence is insufficient for a 90% AI/Real decision."

    return BinaryDecisionResult(
        binary_decision=BinaryDecision.UNCERTAIN,
        binary_confidence=min(uncertain_confidence, 89),
        binary_reason=reason,
    )


def fuse_layer_results(layer_results: LayerResults) -> StructuredForensicResult:
    metadata = layer_results.metadata
    visual = layer_results.visual_artifacts
    physics = layer_results.camera_physics
    provenance = layer_results.provenance
    audio = layer_results.audio_timeline
    contradictions = detect_contradictions(layer_results)
    camera_metadata_present = _has_camera_metadata(metadata)
    metadata_confidence = clamp(metadata.metadata_authenticity_score, 0.0, 1.0)
    weak_metadata_confidence = metadata_confidence <= 0.35
    weak_provenance = not provenance.c2pa_verified
    verified_camera_origin = _verified_camera_provenance(provenance)
    sensor_fingerprint_strength = _sensor_fingerprint_strength(physics)
    direct_camera_origin_proof = clamp(physics.direct_camera_origin_proof_score, 0.0, 1.0)
    strong_sensor_origin_proof = sensor_fingerprint_strength >= 0.65 or direct_camera_origin_proof >= 0.65
    strong_camera_metadata = camera_metadata_present and metadata_confidence >= 0.65
    has_strong_camera_origin_proof = bool(
        verified_camera_origin or strong_camera_metadata or strong_sensor_origin_proof
    )

    camera_metadata_score = metadata_confidence if strong_camera_metadata else 0.0
    sensor_origin_score = max(sensor_fingerprint_strength, direct_camera_origin_proof)
    if sensor_origin_score < 0.45:
        sensor_origin_score = 0.0
    provenance_origin_score = 0.95 if verified_camera_origin else 0.0
    jpeg_fingerprint = max(
        physics.camera_compression_fingerprint_score,
        physics.jpeg_quantization_score,
        min(physics.jpeg_quantization_hint, physics.compression_pattern_score),
    )
    camera_capture_chain_score = 0.0
    if camera_metadata_present and physics.natural_sensor_noise_score >= 0.65 and (
        jpeg_fingerprint >= 0.55 or physics.demosaicing_hint_score >= 0.55
    ):
        camera_capture_chain_score = clamp(
            (metadata_confidence * 0.58)
            + (direct_camera_origin_proof * 0.22)
            + (physics.natural_sensor_noise_score * 0.12)
            + (max(jpeg_fingerprint, physics.demosaicing_hint_score) * 0.08)
            + 0.08,
            0.0,
            0.98,
        )
    visual_ai_risk = max(visual.synthetic_artifact_score, visual.visual_ai_artifact_risk, visual.global_ai_score)
    camera_origin_probability = clamp(
        max(
            camera_metadata_score,
            sensor_origin_score,
            provenance_origin_score,
            camera_capture_chain_score,
        )
        - (visual_ai_risk * 0.18)
        - (visual.manipulation_visual_risk * 0.08)
        - (physics.screen_replay_risk * 0.22)
        - (metadata.metadata_manipulation_risk * 0.1),
        0.0,
        1.0,
    )
    missing_exif_ai_context = not metadata.exif_present and visual_ai_risk >= 0.35
    synthetic_ai_probability = clamp(
        max(
            0.98 if metadata.generator_tags else 0.0,
            0.94 if provenance.declared_ai_generation else 0.0,
            0.92
            if visual_ai_risk >= 0.82
            and physics.weak_sensor_noise_score >= 0.55
            and direct_camera_origin_proof < 0.35
            else 0.0,
            (visual_ai_risk * 0.56)
            + (visual.patch_ai_score * 0.08)
            + (visual.frequency_ai_score * 0.08)
            + (visual.noise_synthetic_score * 0.08)
            + (visual.model_agreement * 0.12)
            + (physics.weak_sensor_noise_score * 0.08)
            + ((1.0 - direct_camera_origin_proof) * 0.04)
            + (0.08 if missing_exif_ai_context else 0.0),
        ),
        0.0,
        1.0,
    )
    manipulation_probability = clamp(
        max(
            0.82 if metadata.editor_tags else 0.0,
            0.72 if provenance.trusted_editor_chain else 0.0,
            (visual.manipulation_visual_risk * 0.9),
            (audio.splice_point_hint * 0.74) if audio.available else 0.0,
        ),
        0.0,
        1.0,
    )
    screen_recapture_probability = clamp(
        max(
            physics.screen_replay_risk,
            (physics.screen_grid_score * 0.9) + (physics.moire_score * 0.1),
            (physics.glare_recapture_score * 0.65) + (physics.refresh_banding_score * 0.35),
        ),
        0.0,
        1.0,
    )
    provenance_confidence = {
        "verified": 0.95,
        "present_unverified": 0.68,
        "not_present": 0.38,
    }.get(str(provenance.manifest_status), 0.24)

    manipulation_visual_risk = visual.manipulation_visual_risk
    suspicious_visual_evidence = visual_ai_risk >= 0.35 or manipulation_visual_risk >= 0.5
    metadata_or_provenance_weak = weak_metadata_confidence or weak_provenance
    weak_origin_with_visual_risk = (
        suspicious_visual_evidence
        and metadata_or_provenance_weak
        and direct_camera_origin_proof < 0.45
    )
    meaningful_suspicious_signal = bool(
        suspicious_visual_evidence
        or metadata.generator_tags
        or metadata.editor_tags
        or provenance.declared_ai_generation
        or provenance.trusted_editor_chain
        or screen_recapture_probability >= 0.45
        or weak_origin_with_visual_risk
    )
    weak_evidence_only = not (
        suspicious_visual_evidence
        or metadata.generator_tags
        or metadata.editor_tags
        or provenance.declared_ai_generation
        or provenance.trusted_editor_chain
        or screen_recapture_probability >= 0.45
        or ((audio.splice_point_hint >= 0.5) if audio.available else False)
    )

    warnings = _unique(
        metadata.warnings
        + visual.warnings
        + physics.warnings
        + provenance.warnings
        + audio.warnings
    )
    if metadata.social_recompression_tags:
        warnings.append("Social-platform recompression markers reduce confidence but are not direct AI evidence.")
    if (
        physics.available
        and screen_recapture_probability <= 0.25
        and not strong_sensor_origin_proof
        and direct_camera_origin_proof < 0.45
    ):
        warnings.append("Low screen replay risk stayed neutral because direct camera-origin proof was weak.")
    if camera_origin_probability >= 0.62 and not has_strong_camera_origin_proof:
        warnings.append("Camera-origin scoring was blocked from likely_real without real camera-origin proof.")
    warnings = _unique(warnings)
    blocking_contradictions = [
        item for item in contradictions if "Social-platform recompression" not in item
    ]

    reasons: list[str] = []
    verdict = ProductVerdict.INCONCLUSIVE
    trust_score = 50

    strong_real_signal = (
        has_strong_camera_origin_proof
        and visual_ai_risk < 0.35
        and manipulation_visual_risk < 0.5
        and screen_recapture_probability < 0.45
        and not metadata.editor_tags
        and not metadata.generator_tags
        and not provenance.declared_ai_generation
    )
    strong_ai_without_exif = (
        not metadata.exif_present
        and visual_ai_risk >= 0.72
        and (physics.weak_sensor_noise_score >= 0.55 or direct_camera_origin_proof < 0.35)
        and direct_camera_origin_proof < 0.45
    )

    if camera_metadata_present and screen_recapture_probability >= 0.72:
        verdict = ProductVerdict.SCREEN_REPLAY
        trust_score = int(clamp(38 - (screen_recapture_probability * 18), 10, 39))
        reasons.append("Camera metadata is present, but screen-style grid or moire artifacts are strong.")
    elif metadata.generator_tags or (provenance.declared_ai_generation and synthetic_ai_probability >= 0.68):
        verdict = ProductVerdict.LIKELY_AI
        trust_score = int(clamp(34 - (synthetic_ai_probability * 20), 8, 39))
        reasons.append("Visual AI artifacts detected alongside explicit AI generation metadata or provenance.")
    elif strong_ai_without_exif:
        verdict = ProductVerdict.LIKELY_AI
        trust_score = int(
            clamp(
                36 - (visual_ai_risk * 14) - (physics.weak_sensor_noise_score * 10),
                10,
                39,
            )
        )
        reasons.append("Visual AI artifacts detected with weak sensor-origin evidence.")
    elif metadata.editor_tags or provenance.trusted_editor_chain:
        verdict = ProductVerdict.MANIPULATED
        trust_score = int(clamp(44 - (manipulation_probability * 18), 18, 49))
        reasons.append("Editing software indicates an edited/exported media path, not AI generation.")
    elif visual_ai_risk >= 0.55 and weak_metadata_confidence and direct_camera_origin_proof < 0.45:
        if visual_ai_risk >= 0.72 and (
            physics.weak_sensor_noise_score >= 0.5 or visual.model_agreement >= 0.55
        ):
            verdict = ProductVerdict.LIKELY_AI
            trust_score = int(clamp(38 - (visual_ai_risk * 16), 10, 39))
            reasons.append("Visual AI artifacts detected with weak metadata and weak sensor-origin proof.")
        else:
            verdict = ProductVerdict.SUSPICIOUS
            trust_score = int(clamp(55 - (visual_ai_risk * 16) - 4, 32, 55))
            reasons.append("Visual AI artifacts detected, but evidence is not strong enough for likely_ai.")
    elif manipulation_visual_risk >= 0.6 and metadata_or_provenance_weak:
        if visual_ai_risk >= 0.45 and direct_camera_origin_proof < 0.45:
            verdict = ProductVerdict.SUSPICIOUS
            trust_score = int(clamp(54 - (max(manipulation_visual_risk, visual_ai_risk) * 14), 38, 55))
            reasons.append("Manipulation signs overlap with AI-like visual evidence under weak origin proof.")
        elif manipulation_visual_risk >= 0.72:
            verdict = ProductVerdict.MANIPULATED
            trust_score = int(clamp(47 - (manipulation_visual_risk * 20), 18, 49))
            reasons.append("Manipulation signs detected with weak metadata or provenance support.")
        else:
            verdict = ProductVerdict.SUSPICIOUS
            trust_score = int(clamp(55 - (manipulation_visual_risk * 16) - 3, 32, 55))
            reasons.append("Manipulation signs detected with weak metadata or provenance support.")
    elif strong_real_signal and not blocking_contradictions:
        verdict = ProductVerdict.LIKELY_REAL
        trust_score = int(clamp(72 + (camera_origin_probability * 18), 71, 95))
        reasons.append("Real camera-origin evidence aligns without major contradictions.")
    else:
        strongest_risk = max(synthetic_ai_probability, manipulation_probability, screen_recapture_probability)
        suspicion_pressure = max(strongest_risk, visual_ai_risk, manipulation_visual_risk)
        if strongest_risk >= 0.62 or (meaningful_suspicious_signal and not weak_evidence_only):
            verdict = ProductVerdict.SUSPICIOUS
            origin_gap_penalty = (
                (2 if not has_strong_camera_origin_proof else 0)
                + (1 if weak_metadata_confidence else 0)
                + (1 if weak_provenance else 0)
            )
            trust_score = int(clamp(55 - (suspicion_pressure * 16) - origin_gap_penalty, 32, 55))
            reasons.append("Suspicious evidence was present and was not averaged away as inconclusive.")
        else:
            verdict = ProductVerdict.INCONCLUSIVE
            evidence_gap_penalty = (
                (4 if not has_strong_camera_origin_proof else 0)
                + (2 if weak_metadata_confidence else 0)
                + (1 if weak_provenance else 0)
            )
            trust_score = int(
                clamp(
                    50
                    + (camera_origin_probability * 18)
                    - (strongest_risk * 10)
                    - evidence_gap_penalty,
                    40,
                    62,
                )
            )
            reasons.append("The available signals are incomplete without meaningful suspicious evidence.")

    if (
        verdict == ProductVerdict.INCONCLUSIVE
        and 41 <= trust_score <= 55
        and meaningful_suspicious_signal
        and not weak_evidence_only
    ):
        verdict = ProductVerdict.SUSPICIOUS
        trust_score = min(trust_score, 55)
        reasons.append("Medium suspicious evidence is present, so the result is suspicious rather than inconclusive.")
    if verdict == ProductVerdict.INCONCLUSIVE and suspicious_visual_evidence:
        warnings.append("Medium visual risk exists even though final verdict remains inconclusive.")
        warnings = _unique(warnings)

    if verdict in {ProductVerdict.SUSPICIOUS, ProductVerdict.MANIPULATED, ProductVerdict.LIKELY_AI}:
        signal_reasons: list[str] = []
        if visual_ai_risk >= 0.35:
            signal_reasons.append("Visual AI artifacts detected.")
        if manipulation_visual_risk >= 0.5:
            signal_reasons.append("Manipulation signs detected.")
        if not has_strong_camera_origin_proof:
            if not strong_sensor_origin_proof:
                signal_reasons.append(
                    "Physics lacked direct camera-origin proof, leaving weak camera-origin evidence."
                )
            else:
                signal_reasons.append("Weak camera-origin evidence.")
        if not provenance.c2pa_verified:
            signal_reasons.append("No verified provenance.")
        reasons = signal_reasons + reasons

    if metadata.social_recompression_tags:
        reasons.append("Social-platform recompression markers reduce certainty but do not by themselves imply AI.")
    if provenance.c2pa_verified:
        reasons.append("Verified provenance increases confidence in the reported origin chain.")
    elif provenance.manifest_status == "not_present":
        reasons.append("No C2PA manifest was found, which is common and not direct AI evidence.")
    if warnings:
        reasons.append("Analysis warnings were produced, so confidence is reduced.")

    availability_ratio = (
        sum(
            [
                1 if metadata.available else 0,
                1 if visual.available else 0,
                1 if physics.available else 0,
                1 if provenance.available else 0,
                1 if (audio.available or audio.status == "not_applicable") else 0,
            ]
        )
        / 5.0
    )
    confidence = clamp(
        0.2
        + (availability_ratio * 0.36)
        + (0.12 if verdict in {ProductVerdict.LIKELY_REAL, ProductVerdict.LIKELY_AI, ProductVerdict.MANIPULATED, ProductVerdict.SCREEN_REPLAY} else 0.0)
        + (0.06 if verdict == ProductVerdict.SUSPICIOUS and meaningful_suspicious_signal else 0.0)
        + (0.1 if not blocking_contradictions else 0.0)
        - (len(blocking_contradictions) * 0.04)
        - (len(warnings) * 0.015)
        - (0.05 if metadata.social_recompression_tags else 0.0),
        0.1,
        0.96,
    )
    if (
        metadata.generator_tags
        or (provenance.c2pa_verified and provenance.declared_ai_generation)
        or strong_ai_without_exif
        or strong_real_signal
        or screen_recapture_probability >= 0.78
    ):
        confidence = max(confidence, 0.76)
    if not visual.available and not physics.available:
        confidence = min(confidence, 0.45)
    if verdict == ProductVerdict.INCONCLUSIVE and weak_evidence_only:
        confidence = min(confidence, 0.48)
    if (
        not has_strong_camera_origin_proof
        and suspicious_visual_evidence
        and not strong_ai_without_exif
        and not metadata.generator_tags
        and not provenance.declared_ai_generation
    ):
        confidence = min(confidence, 0.72)

    confidence_label = _confidence_label(confidence)
    ai_likelihood = calculate_ai_likelihood(
        layer_results=layer_results,
        synthetic_ai_probability=synthetic_ai_probability,
        camera_origin_probability=camera_origin_probability,
        manipulation_probability=manipulation_probability,
        verdict=verdict,
    )
    top_reasons = _unique(reasons)[:4]
    binary_result = apply_high_confidence_gate(
        layer_results=layer_results,
        synthetic_ai_probability=synthetic_ai_probability,
        camera_origin_probability=camera_origin_probability,
        final_trust_score=trust_score,
        confidence=confidence,
        contradictions=contradictions,
    )

    return StructuredForensicResult(
        camera_origin_probability=camera_origin_probability,
        synthetic_ai_probability=synthetic_ai_probability,
        manipulation_probability=manipulation_probability,
        screen_recapture_probability=screen_recapture_probability,
        provenance_confidence=provenance_confidence,
        ai_likelihood_score=ai_likelihood.ai_likelihood_score,
        human_score=ai_likelihood.human_score,
        result_label=ai_likelihood.result_label,
        ai_likelihood_label=ai_likelihood.ai_likelihood_label,
        ai_likelihood_reason=ai_likelihood.ai_likelihood_reason,
        final_trust_score=trust_score,
        verdict=verdict,
        internal_verdict=_internal_verdict(verdict),
        confidence=confidence,
        confidence_label=confidence_label,
        binary_decision=binary_result.binary_decision,
        binary_confidence=binary_result.binary_confidence,
        binary_reason=binary_result.binary_reason,
        top_reasons=top_reasons,
        warnings=warnings,
        contradictions=contradictions,
        layer_results={
            "metadata": asdict(metadata),
            "visual_artifacts": asdict(visual),
            "camera_physics": asdict(physics),
            "provenance": asdict(provenance),
            "audio_timeline": asdict(audio),
        },
    )
