from __future__ import annotations

from dataclasses import asdict
from typing import Any

from app.models.domain import LayerExecutionResult, LayerKey, LayerStatus, MediaKind
from app.services.scoring.contradictions import detect_contradictions
from app.services.scoring.forensics_types import (
    AudioTimelineLayerResult,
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
                    details.get("synthetic_artifact_score", details.get("ai_artifact_risk", 0.0)) or 0.0
                ),
                manipulation_visual_risk=float(details.get("manipulation_visual_risk", 0.0) or 0.0),
                temporal_inconsistency_score=float(details.get("temporal_inconsistency_score", 0.0) or 0.0),
            )
        elif item.layer_key == LayerKey.L3_PHYSICS:
            frame_count = details.get("frame_count")
            results.camera_physics = CameraPhysicsLayerResult(
                available=item.status not in {LayerStatus.FAILED}
                and (frame_count is None or bool(frame_count)),
                status=item.status.value,
                warnings=list(item.warnings),
                natural_sensor_noise_score=float(details.get("natural_sensor_noise_score", 0.0) or 0.0),
                weak_sensor_noise_score=float(details.get("weak_sensor_noise_score", 0.0) or 0.0),
                jpeg_quantization_hint=float(details.get("jpeg_quantization_hint", 0.0) or 0.0),
                compression_pattern_score=float(details.get("compression_pattern_score", 0.0) or 0.0),
                demosaicing_hint_score=float(details.get("demosaicing_hint_score", 0.0) or 0.0),
                screen_grid_score=float(details.get("screen_grid_score", 0.0) or 0.0),
                moire_score=float(details.get("moire_score", 0.0) or 0.0),
                periodicity_score=float(details.get("periodicity_score", 0.0) or 0.0),
                refresh_banding_score=float(details.get("refresh_banding_score", 0.0) or 0.0),
                glare_recapture_score=float(details.get("glare_recapture_score", 0.0) or 0.0),
                screen_recapture_score=float(
                    details.get("screen_recapture_score", details.get("screen_recapture_risk", 0.0)) or 0.0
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
        "final_trust_score": result.final_trust_score,
        "verdict": result.verdict.value,
        "internal_verdict": result.internal_verdict.value,
        "confidence": round(result.confidence, 4),
        "confidence_label": result.confidence_label.value,
        "top_reasons": result.top_reasons,
        "warnings": result.warnings,
        "contradictions": result.contradictions,
        "layer_results": result.layer_results,
    }


def fuse_layer_results(layer_results: LayerResults) -> StructuredForensicResult:
    metadata = layer_results.metadata
    visual = layer_results.visual_artifacts
    physics = layer_results.camera_physics
    provenance = layer_results.provenance
    audio = layer_results.audio_timeline
    contradictions = detect_contradictions(layer_results)
    blocking_contradictions = [
        item for item in contradictions if "Social-platform recompression" not in item
    ]

    camera_origin_probability = clamp(
        max(
            metadata.metadata_authenticity_score,
            (physics.natural_sensor_noise_score * 0.62)
            + (0.22 if metadata.exif_present and (metadata.camera_make or metadata.camera_model) else 0.0),
            0.78 if provenance.c2pa_verified and provenance.declared_camera_origin else 0.0,
        )
        - (visual.synthetic_artifact_score * 0.18)
        - (physics.screen_recapture_score * 0.22)
        - (metadata.metadata_manipulation_risk * 0.1),
        0.0,
        1.0,
    )
    synthetic_ai_probability = clamp(
        max(
            0.98 if metadata.generator_tags else 0.0,
            0.9 if provenance.declared_ai_generation else 0.0,
            (visual.synthetic_artifact_score * 0.82)
            + (physics.weak_sensor_noise_score * 0.18)
            + (0.08 if not metadata.exif_present else 0.0),
        ),
        0.0,
        1.0,
    )
    manipulation_probability = clamp(
        max(
            0.82 if metadata.editor_tags else 0.0,
            0.72 if provenance.trusted_editor_chain else 0.0,
            (visual.manipulation_visual_risk * 0.86),
            (audio.splice_point_hint * 0.74) if audio.available else 0.0,
        ),
        0.0,
        1.0,
    )
    screen_recapture_probability = clamp(
        max(
            physics.screen_recapture_score,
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

    warnings = _unique(
        metadata.warnings
        + visual.warnings
        + physics.warnings
        + provenance.warnings
        + audio.warnings
    )
    if metadata.social_recompression_tags:
        warnings.append("Social-platform recompression markers reduce confidence but are not direct AI evidence.")
    warnings = _unique(warnings)

    reasons: list[str] = []
    verdict = ProductVerdict.INCONCLUSIVE
    trust_score = 50

    strong_real_signal = (
        metadata.exif_present
        and (metadata.camera_make or metadata.camera_model)
        and physics.natural_sensor_noise_score >= 0.55
        and visual.synthetic_artifact_score < 0.42
        and screen_recapture_probability < 0.45
    )
    strong_ai_without_exif = (
        not metadata.exif_present
        and visual.synthetic_artifact_score >= 0.72
        and physics.weak_sensor_noise_score >= 0.55
    )

    if metadata.exif_present and screen_recapture_probability >= 0.72:
        verdict = ProductVerdict.SCREEN_REPLAY
        trust_score = int(clamp(38 - (screen_recapture_probability * 18), 10, 39))
        reasons.append("Camera metadata is present, but screen-style grid or moire artifacts are strong.")
    elif metadata.generator_tags or (provenance.declared_ai_generation and synthetic_ai_probability >= 0.68):
        verdict = ProductVerdict.LIKELY_AI
        trust_score = int(clamp(34 - (synthetic_ai_probability * 20), 8, 39))
        reasons.append("Metadata or provenance explicitly references AI generation tooling.")
    elif strong_ai_without_exif:
        verdict = ProductVerdict.LIKELY_AI
        trust_score = int(
            clamp(
                36 - (visual.synthetic_artifact_score * 14) - (physics.weak_sensor_noise_score * 10),
                10,
                39,
            )
        )
        reasons.append("The file lacks camera EXIF and shows strong synthetic-texture with weak sensor-noise cues.")
    elif metadata.editor_tags or provenance.trusted_editor_chain:
        verdict = ProductVerdict.MANIPULATED
        trust_score = int(clamp(44 - (manipulation_probability * 18), 18, 49))
        reasons.append("Metadata shows an editor/export path rather than a clean direct-camera chain.")
    elif strong_real_signal and not blocking_contradictions:
        verdict = ProductVerdict.LIKELY_REAL
        trust_score = int(clamp(72 + (camera_origin_probability * 18), 71, 95))
        reasons.append("Camera metadata and natural sensor-noise cues align without major contradictions.")
    else:
        strongest_risk = max(synthetic_ai_probability, manipulation_probability, screen_recapture_probability)
        if strongest_risk >= 0.62:
            verdict = ProductVerdict.SUSPICIOUS
            trust_score = int(clamp(40 - (strongest_risk * 12), 18, 44))
            reasons.append("Multiple forensic layers raise concern, but the evidence does not cleanly agree on one cause.")
        else:
            verdict = ProductVerdict.INCONCLUSIVE
            trust_score = int(clamp(46 + ((camera_origin_probability - strongest_risk) * 12), 40, 62))
            reasons.append("The available signals are mixed or incomplete, so the result remains inconclusive.")

    if metadata.social_recompression_tags:
        reasons.append("Social-platform recompression markers reduce certainty but do not by themselves imply AI.")
    if provenance.c2pa_verified:
        reasons.append("Verified provenance increases confidence in the reported origin chain.")
    elif provenance.manifest_status == "not_present":
        reasons.append("No C2PA manifest was found, which is common and not direct AI evidence.")
    if warnings:
        reasons.append("Some analysis tools or decoders were unavailable, so confidence is reduced.")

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
        + (0.1 if not blocking_contradictions else 0.0)
        - (len(blocking_contradictions) * 0.04)
        - (len(warnings) * 0.015)
        - (0.05 if metadata.social_recompression_tags else 0.0),
        0.1,
        0.96,
    )
    if metadata.generator_tags or strong_real_signal or screen_recapture_probability >= 0.78:
        confidence = max(confidence, 0.76)
    if not visual.available and not physics.available:
        confidence = min(confidence, 0.45)

    confidence_label = _confidence_label(confidence)
    top_reasons = _unique(reasons)[:4]

    return StructuredForensicResult(
        camera_origin_probability=camera_origin_probability,
        synthetic_ai_probability=synthetic_ai_probability,
        manipulation_probability=manipulation_probability,
        screen_recapture_probability=screen_recapture_probability,
        provenance_confidence=provenance_confidence,
        final_trust_score=trust_score,
        verdict=verdict,
        internal_verdict=_internal_verdict(verdict),
        confidence=confidence,
        confidence_label=confidence_label,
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
