"""Google Gemini Multimodal VLM service (google-genai SDK + deterministic offline fallback)."""

from __future__ import annotations

import base64
import hashlib
import importlib
import json
import logging
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, Field

from forgesight.config import Settings

logger = logging.getLogger(__name__)


class BoundingBoxCitation(BaseModel):
    label: str
    ymin: int = Field(ge=0, le=1000)
    xmin: int = Field(ge=0, le=1000)
    ymax: int = Field(ge=0, le=1000)
    xmax: int = Field(ge=0, le=1000)
    frame_index: int = Field(default=0, ge=0)


class VideoTimestampCitation(BaseModel):
    start_ms: int = Field(ge=0)
    end_ms: int = Field(ge=0)
    observation: str


class AdvisoryHypothesis(BaseModel):
    hypothesis: str
    supporting_signals: list[str] = Field(default_factory=list)
    advisory_unconfirmed: Literal[True] = True


class GeminiDiagnosticReport(BaseModel):
    defect_category: Literal[
        "hairline_crack",
        "pre_breakdown_wear",
        "weld_porosity",
        "thermal_anomaly",
        "component_misalignment",
        "normal",
    ]
    severity: Literal["INFO", "WARNING", "CRITICAL_STOP"]
    confidence_score: float = Field(ge=0.0, le=1.0)
    bounding_boxes: list[BoundingBoxCitation] = Field(default_factory=list)
    video_timestamps: list[VideoTimestampCitation] = Field(default_factory=list)
    visual_evidence_summary: str
    root_cause_hypotheses: list[AdvisoryHypothesis] = Field(default_factory=list)
    recommended_containment_action: list[str] = Field(default_factory=list)


def _mock_diagnostic(
    *,
    asset_external_id: str,
    source_id: str,
    stage1_score: float | None,
    telemetry_summary: list[dict[str, Any]],
    filename_hint: str = "",
) -> GeminiDiagnosticReport:
    lowered = f"{source_id} {filename_hint}".lower()
    score = stage1_score if stage1_score is not None else 0.15
    if "crack" in lowered or "critical" in lowered or score >= 0.72:
        category: Literal[
            "hairline_crack",
            "pre_breakdown_wear",
            "weld_porosity",
            "thermal_anomaly",
            "component_misalignment",
            "normal",
        ] = "hairline_crack"
        severity: Literal["INFO", "WARNING", "CRITICAL_STOP"] = "CRITICAL_STOP"
        conf = round(max(0.84, min(0.98, score if score >= 0.72 else 0.91)), 4)
        summary = (
            f"Advisory inspection on {asset_external_id} ({source_id}) indicates a high-contrast "
            "linear surface discontinuity consistent with a developing hairline crack."
        )
        hypotheses = [
            AdvisoryHypothesis(
                hypothesis=(
                    "Cyclic thermal or mechanical fatigue near high-stress die/weld boundary "
                    "(unconfirmed)."
                ),
                supporting_signals=[
                    f"stage1_score={score:.3f}",
                    f"correlated_readings={len(telemetry_summary)}",
                ],
                advisory_unconfirmed=True,
            )
        ]
        actions = [
            f"Stop Machine {asset_external_id} per shop-floor SOP and lock out cycle.",
            "Perform tactile/dye-penetrant verification with Quality Engineer before restart.",
        ]
        boxes = [
            BoundingBoxCitation(label="hairline_crack", ymin=240, xmin=300, ymax=560, xmax=680)
        ]
        ts = [VideoTimestampCitation(start_ms=0, end_ms=1500, observation="Linear crack signature")]
    elif "wear" in lowered or "weld" in lowered or "warn" in lowered or score >= 0.38:
        category = "pre_breakdown_wear" if "weld" not in lowered else "weld_porosity"
        severity = "WARNING"
        conf = round(max(0.62, min(0.83, score if score >= 0.38 else 0.71)), 4)
        summary = (
            f"Advisory inspection on {asset_external_id} ({source_id}) shows localized surface "
            "roughness and early tool/seam wear requiring scheduled verification."
        )
        hypotheses = [
            AdvisoryHypothesis(
                hypothesis="Gradual tooling edge wear or shielding gas variation (unconfirmed).",
                supporting_signals=[f"stage1_score={score:.3f}"],
                advisory_unconfirmed=True,
            )
        ]
        actions = [
            "Schedule maintenance inspection at next cycle pause.",
            "Compare against approved Visual Process Fingerprint baseline.",
        ]
        boxes = [BoundingBoxCitation(label=category, ymin=280, xmin=260, ymax=600, xmax=620)]
        ts = []
    else:
        category = "normal"
        severity = "INFO"
        conf = round(max(0.75, 1.0 - score), 4)
        summary = (
            f"No severe surface fracture or misalignment observed on {asset_external_id} "
            f"({source_id})."
        )
        hypotheses = []
        actions = ["Continue standard inspection cadence."]
        boxes = []
        ts = []

    return GeminiDiagnosticReport(
        defect_category=category,
        severity=severity,
        confidence_score=conf,
        bounding_boxes=boxes,
        video_timestamps=ts,
        visual_evidence_summary=summary,
        root_cause_hypotheses=hypotheses,
        recommended_containment_action=actions,
    )


def _call_gemini_live(
    *,
    api_key: str,
    model_name: str,
    timeout_seconds: int,
    image_paths: list[Path],
    prompt_text: str,
) -> tuple[GeminiDiagnosticReport, str]:
    """Invoke Google Gemini via official google-genai SDK or REST fallback."""
    try:
        genai_mod = importlib.import_module("google.genai")
        types_mod = importlib.import_module("google.genai.types")
        client = genai_mod.Client(api_key=api_key)
        contents: list[Any] = [prompt_text]
        for img_path in image_paths[:4]:
            raw = img_path.read_bytes()
            mime = "image/jpeg" if img_path.suffix.lower() in {".jpg", ".jpeg"} else "image/png"
            contents.append(types_mod.Part.from_bytes(data=raw, mime_type=mime))
        config = types_mod.GenerateContentConfig(
            response_mime_type="application/json",
            response_schema=GeminiDiagnosticReport,
            temperature=0.1,
        )
        resp = client.models.generate_content(model=model_name, contents=contents, config=config)
        raw_text = str(getattr(resp, "text", "") or "")
        parsed = getattr(resp, "parsed", None)
        if isinstance(parsed, GeminiDiagnosticReport):
            return parsed, raw_text or parsed.model_dump_json()
        return GeminiDiagnosticReport.model_validate_json(raw_text), raw_text
    except ImportError:
        # Clean stdlib HTTP fallback when google-genai package is not yet installed in venv
        parts: list[dict[str, Any]] = [{"text": prompt_text}]
        for img_path in image_paths[:4]:
            mime = "image/jpeg" if img_path.suffix.lower() in {".jpg", ".jpeg"} else "image/png"
            parts.append(
                {
                    "inline_data": {
                        "mime_type": mime,
                        "data": base64.b64encode(img_path.read_bytes()).decode("ascii"),
                    }
                }
            )
        url = (
            f"https://generativelanguage.googleapis.com/v1beta/models/"
            f"{model_name}:generateContent?key={api_key}"
        )
        body = json.dumps(
            {
                "contents": [{"parts": parts}],
                "generationConfig": {
                    "temperature": 0.1,
                    "responseMimeType": "application/json",
                },
            }
        ).encode("utf-8")
        req = urllib.request.Request(
            url,
            data=body,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=timeout_seconds) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
        text_out = payload["candidates"][0]["content"]["parts"][0]["text"]
        return GeminiDiagnosticReport.model_validate_json(text_out), text_out


def analyze_multimodal_evidence(
    settings: Settings,
    *,
    asset_external_id: str,
    manufacturing_stage: str | None,
    source_id: str,
    stage1_score: float | None,
    telemetry_summary: list[dict[str, Any]],
    image_paths: list[Path],
    filename_hint: str = "",
) -> dict[str, Any]:
    """Run Stage 2 Gemini Multimodal VLM analysis with fail-closed fallback."""
    started = time.perf_counter()
    api_key = settings.gemini_api_key.get_secret_value() if settings.gemini_api_key else ""
    use_live = (
        settings.gemini_mode == "live"
        and bool(api_key)
        and "your_google_ai_studio" not in api_key
        and bool(image_paths)
    )

    prompt = (
        "You are an advisory industrial visual quality assistant. Analyze the provided machine "
        f"imagery for asset '{asset_external_id}' (stage={manufacturing_stage or 'general'}, "
        f"source_id='{source_id}', stage1_score={stage1_score}). Correlated sensor telemetry: "
        f"{json.dumps(telemetry_summary[:10])}. Classify defect_category, severity "
        "(INFO|WARNING|CRITICAL_STOP), bounding_boxes (0..1000), and advisory hypotheses. "
        "Never claim confirmed physical root cause; set advisory_unconfirmed=true."
    )

    if use_live:
        try:
            report, raw_json = _call_gemini_live(
                api_key=api_key,
                model_name=settings.gemini_model,
                timeout_seconds=settings.gemini_timeout_seconds,
                image_paths=image_paths,
                prompt_text=prompt,
            )
            status = "completed"
        except (urllib.error.URLError, TimeoutError, ValueError, KeyError, Exception) as exc:
            logger.warning("Gemini live call failed closed: %s", exc.__class__.__name__)
            report = _mock_diagnostic(
                asset_external_id=asset_external_id,
                source_id=source_id,
                stage1_score=stage1_score,
                telemetry_summary=telemetry_summary,
                filename_hint=filename_hint,
            )
            raw_json = json.dumps(
                {"fallback_reason": exc.__class__.__name__, "report": report.model_dump()}
            )
            status = "fallback_human_review"
    else:
        report = _mock_diagnostic(
            asset_external_id=asset_external_id,
            source_id=source_id,
            stage1_score=stage1_score,
            telemetry_summary=telemetry_summary,
            filename_hint=filename_hint,
        )
        raw_json = report.model_dump_json()
        status = "completed"

    latency_ms = round((time.perf_counter() - started) * 1000.0, 2)
    return {
        "gemini_model": (
            settings.gemini_model if use_live else f"{settings.gemini_model}-local-mock"
        ),
        "prompt_version": "v2.0",
        "schema_version": "2026-12",
        "report": report,
        "raw_response_sha256": hashlib.sha256(raw_json.encode("utf-8")).hexdigest(),
        "status": status,
        "latency_ms": latency_ms,
    }
