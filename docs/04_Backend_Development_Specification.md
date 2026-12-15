# ForgeSight AI — Backend Development and Technical Specification

| Document Control | Value |
|---|---|
| Document ID | FS-DOC-04 |
| Version | 2.0 (Local End-to-End Target; Baseline v1.0 Explicit) |
| Status | Exhaustive Backend Specification (FastAPI + SQLAlchemy 2.0 + Redis + Gemini + Keycloak; Cloud Out of Scope) |
| Date | 2026-12-15 |
| Companion Specs | `FS-DOC-01` (BRD), `FS-DOC-02` (User Stories), `FS-DOC-03` (Frontend), `FS-DOC-05` (Tech Stack & Local Architecture) |

---

## 1. Backend Architecture Overview & Baseline Audit Resolution

The ForgeSight AI backend is a **Python 3.11+ FastAPI REST, WebSocket, and async worker platform** designed to execute **100% end-to-end on a local developer machine** using SQLAlchemy 2.0 + Alembic, PostgreSQL 16 (or SQLite dev parity), local `./storage` SHA-256 media vault, Redis 7+, Celery/Dramatiq workers, local Mailpit/SMTP, local Keycloak 26+ (`forgesight-prod`), FFmpeg/OpenCV/ONNX Runtime, and **Google Gemini (`google-genai` + `GEMINI_API_KEY`)**.

### 1.1 Baseline v1.0 Code Audit & Required Refactoring
- **Verified Baseline v1.0 Files:** `api.py` (430 lines), `config.py`, `db.py`, `models.py` (33 ORM classes, 9 Alembic migrations up to `f3b1d8c4a2e0`), `schemas.py`, `security.py`, `oidc.py`, `otp.py`, `rbac.py`, `intelligence.py` (518 lines), `backup.py`, `cli.py`, `ml/{baseline,dataset,evaluation}.py`, and 7 routers (`auth`, `assets`, `measurements`, `inspections`, `governance`, `workflows`, `intelligence`).
- **Mandatory Baseline Defects & Architectural Gaps Resolved in v2.0:**
  1. **Hardcoded `actor="local-operator"` (`routers/auth.py:138`):** `POST /auth/login` with `APP_API_KEY` assigns `actor="local-operator"` and `BOOTSTRAP_ROLES`. Must be removed for `AUTH_MODE=keycloak`; local test logins must resolve explicit `UserAccount` / Keycloak identities.
  2. **Legacy 8-Role `rbac.py`:** Replace `factory_admin`, `plant_manager`, `operator`, `ai_ml_engineer`, `auditor` with the canonical **7-role `forgesight-prod` catalog** (`platform_super_admin`, `plant_admin`, `quality_engineer`, `machine_operator`, `maintenance_engineer`, `ml_engineer`, `compliance_auditor`) plus `plant_id` and `zone_ids` scoping.
  3. **Missing v2.0 Subsystems:** Add `CameraStream`, `ZoneTerminal`, `MediaArtifact`, `GeminiAnalysis`, `AlertEvent`, `NotificationDelivery`, SHA-256 hash-chained `AuditEvent`, WebSocket `/api/v1/ws/zones/{zone_id}/alerts`, Redis `60s` cooldown engine, Celery async workers (FFmpeg video extraction + Mailpit SMTP), and `google-genai` Gemini service.

---

## 2. Target Modular Backend Package Layout

```text
backend/src/forgesight/
  api.py                 # FastAPI app factory, lifespan, CORS, WebSocket mount, OpenAPI hooks
  config.py              # Pydantic Settings (GEMINI_API_KEY, KEYCLOAK_*, REDIS_URL, SMTP_*, STORAGE_PATH)
  db.py                  # SQLAlchemy 2.0 engine + session factory (PostgreSQL 16 / SQLite PRAGMA FK)
  rbac.py                # Canonical 7-role RBAC permission map + SoD invariants
  security.py            # Keycloak JWKS JWT validation, tenant/plant/zone scope guards, RevokedSession
  models.py              # Complete SQLAlchemy 2.0 ORM definitions (Baseline + v2.0 tables)
  schemas.py             # Pydantic v2 REST/WS payloads + GeminiDiagnosticReport JSON schema
  intelligence.py        # Pure domain math for all 6 Innovation Pillars (EWMA/CUSUM, IQR/MAD, OOD)
  routers/
    auth.py              # /health, /auth/session, /auth/oidc/config, /auth/logout, /tenants, /users
    assets.py            # /assets (plant/line/zone/machine), /streams, /terminals, /products, /batches, /maintenance
    inspections.py       # /inspections (images), /inspections/videos, /inspections/{id}/artifacts, /reviews
    measurements.py      # /assets/{id}/measurements, /measurement-associations
    alerts.py            # /alerts, /alerts/{id}/acknowledge, /alerts/{id}/resolve, WS /ws/zones/{zone_id}/alerts
    governance.py        # /datasets, /models, /approvals (strict SoD)
    workflows.py         # /workflows, /workflow-executions, /audit-events, /audit-events/verify-chain, /reports/*
    intelligence.py      # /intelligence/{fingerprints,forecasts,investigations,adaptive-plans,quality-memory,simulations}
  services/
    storage.py           # LocalVaultStorage (./storage/tenants/{tenant_id}/..., SHA-256 verify on read/write)
    stream_ingest.py     # FFmpeg/OpenCV RTSP/Webcam/MP4-simulator loop, glare/blur gate, 10s ring buffer
    video_processor.py   # ffprobe codec check, 1 FPS keyframe extractor (<=16 frames), H.264 event clip export
    vision_screen.py     # Stage 1 ONNX Runtime (PatchCore/YOLOv8) + patch-stat-cpu-v2 fallback (<100ms)
    gemini_service.py    # Stage 2 google-genai Client(GEMINI_API_KEY) + deterministic MockGeminiAdapter
    alert_engine.py      # Redis 60s cooldown + SQL fallback + transactional outbox AlertEvent writer
    email_dispatcher.py  # Local SMTP / Mailpit HTML builder with CID snapshot & retry tracking
  workers/
    celery_app.py        # Celery app bound to REDIS_URL (with eager/in-process mode for unit tests)
    tasks.py             # process_video_inspection, run_gemini_analysis, dispatch_alert_email, escalate_unacked_alerts
```

---

## 3. Complete Database Schema (SQLAlchemy 2.0 + Alembic)

All domain tables enforce UUID primary keys (`CHAR(36)` / `UUID`), `tenant_id` partitioning, composite unique constraints, and `TIMESTAMP WITH TIME ZONE` UTC timestamps.

### 3.1 Identity, Tenancy & 7-Role RBAC Tables

| Table | Columns (Key Types & Constraints) |
|---|---|
| `tenants` | `id` (PK `varchar(100)`), `name` (unique `varchar(200)`), `status` (`active`\|`suspended`), `retention_days` (`int`, default `365`), `created_at` |
| `user_accounts` | `id` (UUID PK), `tenant_id` (FK `tenants.id`), `username` (`varchar(120)`), `email` (`varchar(254)`), `display_name`, `status` (`active`\|`disabled`\|`locked`), `created_at`; `UQ(tenant_id, username)`, `UQ(tenant_id, email)` |
| `external_identities` | `id` (UUID PK), `user_id` (FK `user_accounts.id`), `issuer` (`varchar(255)`), `subject` (`varchar(255)`), `plant_id` (`varchar(100)` nullable), `zone_ids_json` (`JSONB`/`TEXT`), `last_synced_at`; `UQ(issuer, subject)` |
| `roles` | `id` (UUID PK), `name` (unique: exact 7 Keycloak roles), `description` |
| `permissions` | `id` (UUID PK), `code` (unique, e.g. `alert:resolve`), `description` |
| `role_permissions` | `role_id` (FK), `permission_id` (FK), composite PK `(role_id, permission_id)` |
| `user_role_assignments` | `id` (UUID PK), `user_id` (FK), `role_id` (FK), `plant_asset_id` (nullable FK), `zone_asset_id` (nullable FK), `created_at` |
| `revoked_sessions` | `jti` (PK `varchar(128)`), `tenant_id`, `expires_at` (indexed), `revoked_at` |

### 3.2 Plant Topology, Streams, Terminals & Production Tables

| Table | Columns (Key Types & Constraints) |
|---|---|
| `assets` | `id` (UUID PK), `tenant_id` (FK), `parent_id` (nullable self-FK `assets.id`), `external_id` (`varchar(100)`), `name`, `asset_type` (`plant`\|`line`\|`zone`\|`machine`), `manufacturing_stage` (`stamping`\|`welding`\|`cnc`\|`paint`\|`assembly`\|`eol` nullable), `created_at`; `UQ(tenant_id, external_id)` |
| `camera_streams` *(v2.0)* | `id` (UUID PK), `tenant_id`, `machine_asset_id` (FK `assets.id`), `name`, `protocol` (`rtsp`\|`onvif`\|`webcam`\|`mp4_simulator`), `stream_uri_encrypted` (`text`), `target_fps` (`float`, `0.5..10.0`), `screening_threshold` (`float`, default `0.35`), `status` (`live`\|`degraded`\|`offline`\|`paused`), `last_frame_at`, `consecutive_failures` (`int`), `created_at` |
| `zone_terminals` *(v2.0)* | `id` (UUID PK), `tenant_id`, `zone_asset_id` (FK `assets.id`), `terminal_code` (`varchar(100)`), `tts_voice` (`varchar(80)`), `tts_rate` (`float`, default `0.95`), `qe_email_list_json` (`JSONB`/`TEXT`), `maint_email_list_json` (`JSONB`/`TEXT`), `ws_connected` (`bool`), `last_heartbeat_at`; `UQ(tenant_id, terminal_code)` |
| `products`, `components` | `id` (UUID PK), `tenant_id`, `product_code` / `component_code`, `variant_code`, `revision`, `name`, `effective_from`, `effective_to` |
| `production_batches` | `id` (UUID PK), `tenant_id`, `asset_id` (FK), `product_id` (nullable FK), `batch_code`, `status` (`planned`\|`active`\|`completed`\|`quarantined`), `started_at`, `ended_at` |
| `maintenance_records` | `id` (UUID PK), `tenant_id`, `asset_id` (FK), `source_system`, `source_id`, `category`, `summary`, `occurred_at`; `UQ(tenant_id, asset_id, source_system, source_id)` |

### 3.3 Multimodal Evidence, Telemetry, Gemini & Alerting Tables

| Table | Columns (Key Types & Constraints) |
|---|---|
| `process_measurements` | `id` (UUID PK), `tenant_id`, `asset_id` (FK), `source_system`, `source_id`, `parameter`, `value_raw` (`varchar(64)`), `unit` (`varchar(32)`), `observed_at_raw` (`varchar(64)`), `observed_at` (UTC indexed `(asset_id, observed_at)`), `received_at`, `quality_flag` (`good`\|`suspect`\|`invalid`), `arrival_status` (`in_order`\|`late_arrival`), `unit_status`, `clock_status`; `UQ(tenant_id, asset_id, source_system, source_id, parameter)` |
| `process_measurement_associations` | `id` (UUID PK), `tenant_id`, `inspection_id` (FK), `measurement_id` (FK), `basis` (`operator_asserted`\|`time_window`), `status` (`active`\|`retracted`), `rationale`, `created_by`, `retracted_by`, `retracted_at` |
| `inspections` | `id` (UUID PK), `tenant_id`, `asset_id` (FK), `batch_id` (nullable FK), `source_track` (`live_stream`\|`manual_upload`), `camera_stream_id` (nullable FK), `source_id`, `product_code`, `status` (`queued`\|`not_evaluated`\|`normal_pattern_review`\|`anomaly_review`\|`fallback_human_review`\|`inference_error`), `created_by_user_id` (FK), `created_at` |
| `media_artifacts` *(v2.0)* | `id` (UUID PK), `tenant_id`, `inspection_id` (FK), `artifact_type` (`raw_image`\|`raw_video`\|`keyframe`\|`annotated_frame`\|`event_clip`), `storage_rel_path` (`varchar(512)`), `mime_type`, `byte_size` (`bigint`), `sha256` (`char(64)` indexed), `width_px` (`int`), `height_px` (`int`), `duration_ms` (`int` nullable), `fps` (`float` nullable), `frame_timestamp_ms` (`int` nullable), `created_at` |
| `predictions` | `id` (UUID PK), `tenant_id`, `inspection_id` (FK), `model_version_id` (nullable FK), `model_name`, `score` (`float`), `threshold` (`float`), `status`, `bounding_boxes_json` (`JSONB`/`TEXT`), `quality_gate_status` (`passed`\|`degraded_imaging`), `inference_ms` (`float`), `created_at` |
| `gemini_analyses` *(v2.0)* | `id` (UUID PK), `tenant_id`, `inspection_id` (FK), `gemini_model` (`varchar(80)`), `prompt_version` (`varchar(40)`), `schema_version` (`varchar(40)`), `defect_category` (`hairline_crack`\|`pre_breakdown_wear`\|`weld_porosity`\|`thermal_anomaly`\|`component_misalignment`\|`normal`), `severity` (`INFO`\|`WARNING`\|`CRITICAL_STOP`), `confidence_score` (`float`), `visual_citations_json` (`JSONB`/`TEXT`), `advisory_hypotheses_json` (`JSONB`/`TEXT`), `containment_actions_json` (`JSONB`/`TEXT`), `raw_response_sha256` (`char(64)`), `status` (`completed`\|`fallback_human_review`), `latency_ms` (`float`), `created_at` |
| `alert_events` *(v2.0)* | `id` (UUID PK), `tenant_id`, `zone_asset_id` (FK), `machine_asset_id` (FK), `inspection_id` (FK), `gemini_analysis_id` (nullable FK), `severity` (`WARNING`\|`CRITICAL_STOP`), `defect_category`, `dedup_key` (`varchar(200)`), `deduplicated_parent_id` (nullable self-FK), `status` (`open`\|`acknowledged`\|`escalated`\|`resolved`), `detected_at`, `acknowledged_by` (nullable), `acknowledged_at`, `machine_stopped_at`, `resolved_by` (nullable), `resolved_at` |
| `notification_deliveries` *(v2.0)* | `id` (UUID PK), `tenant_id`, `alert_event_id` (FK), `channel` (`email`\|`ws_hmi`\|`tts_pa`), `recipient` (`varchar(254)`), `status` (`pending`\|`sent`\|`failed`\|`retried`\|`deduplicated`), `retry_count` (`int`), `latency_ms` (`float`), `error_detail` (`text` nullable), `dispatched_at` |

### 3.4 Governance, 6 Intelligence Pillars & Audit Chain Tables

- **Governance & ML:** `reviews` (`confirmed_defect`\|`false_positive`\|`inconclusive`\|`escalation_requested`), `datasets`, `dataset_versions` (`rights_reviewed`, `license`, `manifest_sha256`), `ai_models`, `model_versions` (`artifact_sha256`, `metrics_json`, `status`), `approvals` (`submitter_id != approver_id` check), `workflows`, `workflow_executions`.
- **Six Pillars:** `process_fingerprints` (`envelope_json`, `sha256`, `status`), `quality_forecasts` (`slope`, `projected_score`, `uncertainty_lower`, `uncertainty_upper`, `risk_band`), `investigation_packets` (`candidates_json`, `epistemic_notice`), `adaptive_inspection_plans` (`mandatory_floor`, `recommended_rate`, `status`), `quality_memory_entries` (`adjudicated_status`), `simulation_runs` (`inputs_json`, `outputs_json`).
- **Cryptographic Audit Ledger (`audit_events`):** `id` (UUID PK), `tenant_id`, `actor_sub`, `actor_username`, `action`, `target_id`, `payload_json`, `prev_hash` (`char(64)`), `event_hash` (`char(64)` = `SHA-256(prev_hash || tenant_id || actor_sub || action || target_id || payload_json || created_at)`), `created_at`.

---

## 4. OpenAPI v1 Endpoint Contracts (`/api/v1`)

All endpoints (except `GET /health` and `GET /auth/oidc/config`) require a valid Keycloak JWT `Authorization: Bearer <token>` (or local test session cookie + `X-ForgeSight-CSRF`). Standard error envelope: `{"detail": "<reason>"}`.

| Method & Route | RBAC Permission | Status Codes | Request / Response Contract Summary |
|---|---|---|---|
| `GET /api/v1/health` | Public | `200`, `503` | Probes SQL (`SELECT 1`), Redis (`PING`), and `./storage` writability; returns `{status, service, components}`. |
| `GET /api/v1/auth/session` | Authenticated | `200`, `401`, `403`, `503` | Returns verified `{sub, preferred_username, email, tenant_id, plant_id, zone_ids, roles, permissions}`. |
| `POST /api/v1/auth/logout` | Authenticated | `200`, `401`, `503` | Writes `RevokedSession(jti)` + `AuditEvent("auth.logout")`. |
| `POST/GET/DELETE /api/v1/assets` | `asset:write` / `assets:read` | `200`, `201`, `404`, `409`, `422` | Hierarchical `plant -> line -> zone -> machine` CRUD (`manufacturing_stage`). |
| `POST/GET/PATCH /api/v1/streams` | `stream:manage` / `stream:view_zone` | `200`, `201`, `403`, `404`, `409`, `422` | Register RTSP/webcam/MP4 simulator streams; `POST /streams/{id}/probe` tests live frame read; `POST /streams/{id}/simulator-trigger` injects crack test frame. |
| `POST/GET /api/v1/terminals` | `terminal:manage` / `stream:view_zone` | `200`, `201`, `403`, `404`, `409` | Bind `ZoneTerminal` + `qe_email_list` / `maint_email_list`; `POST /terminals/{id}/test-pa` emits test WS chime. |
| `POST /api/v1/inspections` | `inspection:create` | `200`, `201`, `409`, `413`, `415`, `422`, `503` | Track 2 image upload (`<=20 MiB`); computes SHA-256; runs Stage 1 CV + Stage 2 Gemini; triggers alert engine if `CRITICAL_STOP`. |
| `POST /api/v1/inspections/videos` | `inspection:create` | `202`, `409`, `413`, `415`, `422`, `503` | Track 2 video upload (`<=250 MiB`); `ffprobe` validation; queues Celery keyframe extraction + Gemini video reasoning. |
| `GET /api/v1/inspections/{id}/artifacts/{aid}` | `inspections:read` | `200`, `404`, `500` | Verifies `./storage` path containment + SHA-256 digest before streaming `FileResponse` (`Cache-Control: private, no-store`). |
| `GET /api/v1/inspections/{id}/gemini-analysis` | `inspections:read` | `200`, `404` | Returns full `GeminiAnalysis` JSON (category, severity, bboxes, timestamps, advisory hypotheses, containment steps). |
| `POST /api/v1/inspections/{id}/reviews` | `inspection:review` | `201`, `403`, `404`, `422` | `quality_engineer` appends immutable human disposition (`confirmed_defect`, `false_positive`, `inconclusive`, `escalation_requested`). |
| `GET /api/v1/alerts` | `alert:acknowledge` / `audit:read` | `200`, `403` | Filterable alert list with `NotificationDelivery` statuses and remaining SLA countdown. |
| `POST /api/v1/alerts/{id}/acknowledge` | `alert:acknowledge` | `200`, `403`, `404`, `409` | Operator confirms machine stop SOP (`{machine_stopped_confirmed: true, note?}`), stamping `operator_acknowledged_at` & `machine_stopped_at`. |
| `POST /api/v1/alerts/{id}/resolve` | `alert:resolve` | `200`, `403`, `404`, `409` | `quality_engineer` closes alert referencing human `Review`, stamping `resolved_at`. |
| `WS /api/v1/ws/zones/{zone_id}/alerts` | `stream:view_zone` + zone scope | `101`, `4401`, `4403` | Real-time JSON push of `CRITICAL_STOP_ALERT` + `tts_announcement` string; `15s` server ping / client pong. |
| `POST/GET /api/v1/assets/{id}/measurements` | `telemetry:read` / collector | `200`, `201`, `409`, `422` | Source-preserving telemetry ingestion (`<=38` digits, `<=18` scale, RFC 3339 TZ). |
| `POST /api/v1/inspections/{id}/measurement-associations` | `measurement:associate` | `200`, `201`, `409`, `422` | Links/retracts telemetry (`rationale >= 5 chars`). |
| `GET/POST /api/v1/datasets`, `/models`, `/approvals` | `dataset:write`, `model:train`, `model:approve` | `200`, `201`, `403`, `409`, `422` | Rights-gated dataset versions, model evaluation, and dual-party SoD approvals (`approver_id != submitter_id`). |
| `GET/POST /api/v1/intelligence/*` | Pillar-scoped RBAC | `200`, `201`, `404`, `409`, `422` | Fingerprints, Forecasts (`<5` suppression), RCA Packets, Adaptive Plans (`>=0.10` floor), Quality Memory, What-If (`422` OOD). |
| `GET /api/v1/audit-events/verify-chain`, `/alerts/sla-report` | `audit:read`, `report:export` | `200`, `403` | Recomputes SHA-256 `AuditEvent` chain integrity and exports SLA latency metrics for `compliance_auditor`. |

---

## 5. Gemini Multimodal Service, Redis Cooldown & Keycloak Middleware Specs

### 5.1 Google Gemini Service (`services/gemini_service.py`)
```python
class GeminiDiagnosticReport(BaseModel):
    defect_category: Literal[
        "hairline_crack", "pre_breakdown_wear", "weld_porosity",
        "thermal_anomaly", "component_misalignment", "normal"
    ]
    severity: Literal["INFO", "WARNING", "CRITICAL_STOP"]
    confidence_score: float = Field(ge=0.0, le=1.0)
    bounding_boxes: list[BoundingBoxCitation]
    video_timestamps: list[VideoTimestampCitation]
    visual_evidence_summary: str
    root_cause_hypotheses: list[AdvisoryHypothesis]  # advisory_unconfirmed: Literal[True]
    recommended_containment_action: list[str]
```
- **Live Mode (`GEMINI_MODE=live`):** Initializes `genai.Client(api_key=settings.gemini_api_key.get_secret_value())`, passes keyframes (`types.Part.from_bytes`) or MP4 clip (`client.files.upload`) + telemetry JSON, and enforces `types.GenerateContentConfig(response_mime_type="application/json", response_schema=GeminiDiagnosticReport, temperature=0.1)`.
- **Offline CI/Test Mode (`GEMINI_MODE=mock`):** Deterministic adapter returning schema-valid fixtures (e.g., `CRITICAL_STOP` `hairline_crack` when filename/metadata or Stage 1 score `>= 0.70` indicates crack, `normal` otherwise) so full end-to-end tests pass without external network calls.
- **Fail-Closed Fallback:** Timeout (`> 15s`), HTTP `429`/`5xx`, or schema validation failure catches cleanly, sets `GeminiAnalysis.status="fallback_human_review"`, and preserves Stage 1 anomaly scores.

### 5.2 Redis Cooldown & Mailpit SMTP Worker (`alert_engine.py` & `workers/tasks.py`)
- **Redis Cooldown:** Executes atomic `redis.set(f"forgesight:cooldown:{tenant_id}:{machine_id}:{category}", alert_id, nx=True, ex=settings.alert_cooldown_seconds)`. On hit (`False`), logs `NotificationDelivery(status="deduplicated")`; on miss (`True`), dispatches parallel WebSocket push + Celery email task. On `RedisError`, falls back to SQL query checking recent non-deduplicated `AlertEvent` within `alert_cooldown_seconds`.
- **Mailpit / Local SMTP Dispatch:** Connects to `SMTP_HOST:SMTP_PORT` (default `127.0.0.1:1025` for Mailpit in local dev, TLS optional for local Mailpit and `STARTTLS` enforced when `SMTP_USE_TLS=true`), sends multipart HTML + inline PNG snapshot (`Content-ID`) to shift QE & Maintenance emails, and updates `NotificationDelivery` (`sent` vs `failed`/`retried`).

### 5.3 Keycloak JWKS JWT Validation (`security.py` & `oidc.py`)
- Fetches public keys from `KEYCLOAK_JWKS_URL` (`http://127.0.0.1:8180/realms/forgesight-prod/protocol/openid-connect/certs`), caches for `300s` with synchronous refresh on unknown `kid`.
- Verifies `RS256`/`ES256` signature, `iss`, `aud` (`forgesight-api`), `exp`, `nbf`, and `RevokedSession` absence.
- Extracts `actor_sub = claims["sub"]`, `actor_username = claims["preferred_username"]`, `tenant_id`, `plant_id`, `zone_ids`, and `realm_access.roles` mapped strictly against the 7 canonical roles. Rejects unmapped roles or missing `tenant_id` with `403`.
