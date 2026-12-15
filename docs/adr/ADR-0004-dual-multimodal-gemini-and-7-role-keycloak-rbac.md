# ADR-0004: Dual Multimodal Ingestion, Google Gemini API & 7-Role Keycloak RBAC

- **Status:** Accepted (Production Target v2.0)
- **Date:** 2026-12-15

## Decision

1. **Unified Two-Stage Multimodal Pipeline:** Both continuous live camera streams (Track A: RTSP/ONVIF/WebRTC) and manual image/video uploads (Track B) share a two-stage inference pipeline: Stage 1 high-speed ONNX/OpenCV anomaly screening followed by Stage 2 **Google Gemini Multimodal API** (`google-genai` SDK configured via `GEMINI_API_KEY`) enforcing structured JSON schemas (`response_schema`), epistemic honesty (`advisory_unconfirmed=true`), and fail-closed human review fallback.
2. **Canonical 7-Role Keycloak Realm (`forgesight-prod`):** All legacy 8-role definitions and shared `APP_API_KEY` (`actor="local-operator"`) bypasses are retired in favor of Keycloak 26+ OIDC Authorization Code + PKCE with exact roles: `platform_super_admin`, `plant_admin`, `quality_engineer`, `machine_operator`, `maintenance_engineer`, `ml_engineer`, and `compliance_auditor`, scoped by `tenant_id`, `plant_id`, and `zone_ids`.
