# ForgeSight AI — Backend Development and Technical Specification

| Document Control | Value |
|---|---|
| Document ID | FS-DOC-04 |
| Version | 2.0 (Production Requirement Baseline; Baseline v1.0 Explicit) |
| Status | Production Target Specification (FastAPI + PostgreSQL/TimescaleDB + Redis/Celery + Gemini) |
| Date | 2026-12-15 |
| Companion Specs | `FS-DOC-01` (BRD), `FS-DOC-02` (User Stories), `FS-DOC-03` (Frontend), `FS-DOC-05` (Tech Stack & Architecture) |

---

## 1. Backend Architecture Overview & Baseline Audit Resolution

The ForgeSight AI backend is a **Python 3.11+ FastAPI REST, WebSocket, and async worker platform** backed by **SQLAlchemy 2.0**, **Alembic**, **PostgreSQL 16 + TimescaleDB** (SQLite in Local Developer Mode), **MinIO/S3** (local filesystem in dev mode), **Redis + Celery/Dramatiq**, **Keycloak 26+ OIDC (`forgesight-prod`)**, and the **Google Gemini Multimodal API (`google-genai` + `GEMINI_API_KEY`)**.

### 1.1 Baseline v1.0 Code Inventory & Required Refactoring
Inspecting `backend/src/forgesight/` confirms the current Baseline v1.0 implementation and the exact gaps to resolve in Production v2.0:
- **Existing Baseline Modules:** `api.py` (430 lines), `config.py`, `db.py`, `models.py` (33 ORM classes across 9 Alembic migrations up to `f3b1d8c4a2e0`), `schemas.py`, `security.py`, `oidc.py`, `otp.py`, `rbac.py`, `intelligence.py`, `backup.py`, `cli.py`, `ml/{baseline,dataset,evaluation}.py`, and 7 routers (`auth`, `assets`, `measurements`, `inspections`, `governance`, `workflows`, `intelligence`).
- **Critical Bugs & Mismatches to Resolve:**
  1. **Hardcoded `actor="local-operator"` (`routers/auth.py:138`):** `POST /auth/login` with `APP_API_KEY` assigns `actor="local-operator"` and `BOOTSTRAP_ROLES`, breaking individual accountability and RBAC. Must be eliminated in production (`AUTH_MODE=keycloak`) and replaced in local dev mode with explicit scoped dev test accounts.
  2. **Legacy 8-Role `rbac.py`:** Currently defines `factory_admin`, `plant_manager`, `operator`, `ai_ml_engineer`, `auditor` instead of the canonical **7-Role Keycloak `forgesight-prod` model** (`platform_super_admin`, `plant_admin`, `quality_engineer`, `machine_operator`, `maintenance_engineer`, `ml_engineer`, `compliance_auditor`).
  3. **Missing Production Services:** No `CameraStream` / `ZoneTerminal` / `MediaArtifact` / `GeminiAnalysis` / `AlertEvent` / `NotificationDelivery` models, no WebSocket zone alert gateway, no Redis deduplication/cooldown, no Celery async workers, no FFmpeg/OpenCV/ONNX video pipeline, and no `google-genai` Gemini service.

---

## 2. Target Modular Backend Structure

```text
backend/src/forgesight/
  api.py                 # FastAPI lifespan, CORS, security headers, router + WS registration
  config.py              # Pydantic Settings (GEMINI_API_KEY, KEYCLOAK_*, REDIS_URL, S3_*, SMTP_*)
  db.py                  # SQLAlchemy 2.0 engine (PostgreSQL+TimescaleDB / SQLite dev)
  rbac.py                # Canonical 7-role RBAC permission catalog & SoD invariants
  security.py            # Keycloak JWKS JWT validation, scope claims, RevokedSession check
  models.py              # SQLAlchemy 2.0 ORM models + Alembic migrations (auto_create_schema=False)
  schemas.py             # Pydantic v2 REST, WebSocket, and Gemini structured output schemas
  routers/
    auth.py              # /health, /auth/session, /auth/oidc/config, /auth/logout, /tenants, /users
    assets.py            # /assets (Plant/Line/Zone/Machine), /streams, /terminals, /products, /batches, /maintenance
    inspections.py       # /inspections (images), /inspections/videos, /inspections/{id}/media, /reviews
    measurements.py      # /assets/{id}/measurements (TimescaleDB), /measurement-associations
    alerts.py            # /alerts, /alerts/{id}/acknowledge, /alerts/{id}/resolve, /ws/zones/{zone_id}/alerts
    governance.py        # /datasets, /models, /approvals (SoD)
    workflows.py         # /workflows, /workflow-executions, /audit-events, /reports/*
    intelligence.py      # 6 Innovation Pillars endpoints
  services/
    storage.py           # StorageAdapter protocol -> MinIO/S3 (prod) | LocalFsAdapter (dev)
    stream_ingest.py     # FFmpeg/OpenCV RTSP/ONVIF sampler, glare/blur gating, backoff reconnect
    video_processor.py   # ffprobe validation, keyframe extraction, ring-buffer clip export
    vision_screen.py     # Stage 1 ONNX Runtime (PatchCore/YOLOv8-seg) + patch-stat-cpu-v2 fallback
    gemini_service.py    # Stage 2 google-genai client (GEMINI_API_KEY) + MockGeminiAdapter (tests)
    alert_engine.py      # Redis cooldown/deduplication + transactional outbox persistence
    notifier.py          # Email (SMTP/SES/Graph) + Zone WebSocket/MQTT + PA/TTS dispatcher
  workers/
    celery_app.py        # Celery/Dramatiq app bound to REDIS_URL
    tasks.py             # async video analysis, Gemini inference, email dispatch, SLA escalation
```

---

## 3. Complete Database Schema (SQLAlchemy 2.0 + Alembic)

All tables carry `tenant_id` (except `Role`, `Permission`, `RolePermission` global catalogs), UUID primary keys, composite unique constraints, and `TIMESTAMP WITH TIME ZONE` columns. In production, `process_measurements` is converted via Alembic migration into a **TimescaleDB hypertable** partitioned by `observed_at`.

### 3.1 Core & New Production v2.0 Entities

| Domain | ORM Model (`Table`) | Baseline vs. v2.0 | Key Columns & Integrity Constraints |
|---|---|---|---|
| **IAM & Tenancy** | `Tenant` (`tenants`) | Baseline + retention | `id`, `name`, `status`, `retention_days`, `created_at` |
| **IAM & Tenancy** | `UserAccount`, `ExternalIdentity` | Baseline + `forgesight-prod` | `keycloak_sub`, `email`, `plant_id`, `zone_ids` (JSONB), `status` |
| **IAM & Tenancy** | `Role`, `Permission`, `RolePermission`, `UserRoleAssignment` | **Upgraded (7 Roles)** | Exact 7 Keycloak roles; `plant_id`/`zone_id` scoped role assignments |
| **IAM & Tenancy** | `RevokedSession` | Baseline | `jti` PK, `tenant_id`, `expires_at`, `revoked_at` (fail-closed `503`) |
| **Topology & Edge** | `Asset` (`assets`) | Baseline + `Zone` | `id`, `tenant_id`, `parent_id`, `external_id`, `asset_type` (`plant`\|`line`\|`zone`\|`machine`), `manufacturing_stage`, `uq_asset_tenant_external` |
| **Topology & Edge** | `CameraStream` (`camera_streams`) | **New v2.0** | `id`, `tenant_id`, `machine_asset_id` FK, `protocol` (`rtsp`\|`onvif`\|`webrtc`), `stream_uri_encrypted`, `target_fps`, `status` (`live`\|`degraded`\|`offline`), `last_frame_at` |
| **Topology & Edge** | `ZoneTerminal` (`zone_terminals`) | **New v2.0** | `id`, `tenant_id`, `zone_asset_id` FK, `terminal_code`, `pa_audio_endpoint`, `tts_voice`, `status`, `last_heartbeat_at` |
| **Production** | `Product`, `Component`, `ProductionBatch`, `MaintenanceRecord` | Baseline | Product revisions, effective dates, batch states, idempotent maintenance |
| **Telemetry** | `ProcessMeasurement`, `ProcessMeasurementAssociation` | Baseline + **TimescaleDB** | `value_raw`, `unit`, `observed_at`, `quality_flag`, `arrival_status`, `unit_status`, `clock_status`; hypertable on `observed_at` |
| **Evidence Vault** | `Inspection` (`inspections`) | Baseline + `source_track` | `id`, `tenant_id`, `asset_id`, `batch_id`, `source_track` (`live_stream`\|`manual_upload`), `source_id`, `status`, `created_by_user_id` |
| **Evidence Vault** | `MediaArtifact` (`media_artifacts`) | **New v2.0** | `id`, `inspection_id` FK, `artifact_type` (`raw_image`\|`raw_video`\|`keyframe`\|`annotated_frame`\|`event_clip`), `storage_key` (MinIO/S3), `mime_type`, `byte_size`, `sha256`, `duration_ms`, `fps`, `frame_timestamp_ms` |
| **AI Inference** | `Prediction` (`predictions`) | Baseline + bboxes | Stage 1 CV output: `model_version_id`, `anomaly_score`, `threshold`, `bounding_boxes` (JSONB), `inference_ms`, `quality_gate_status` |
| **AI Inference** | `GeminiAnalysis` (`gemini_analyses`) | **New v2.0** | `id`, `inspection_id` FK, `gemini_model`, `prompt_version`, `schema_version`, `category`, `severity` (`INFO`\|`WARNING`\|`CRITICAL_STOP`), `confidence`, `uncertainty_bound`, `visual_citations` (JSONB), `advisory_hypotheses` (JSONB), `containment_steps` (JSONB), `raw_payload_sha256`, `status` (`completed`\|`fallback_human_review`) |
| **Alerting & SLA** | `AlertEvent` (`alert_events`) | **New v2.0** | `id`, `tenant_id`, `zone_asset_id`, `machine_asset_id`, `inspection_id`, `gemini_analysis_id`, `severity`, `category`, `dedup_key`, `deduplicated_parent_id`, `status` (`open`\|`acknowledged`\|`resolved`\|`escalated`), `detected_at`, `acknowledged_by`, `acknowledged_at`, `machine_stopped_at`, `resolved_by`, `resolved_at` |
| **Alerting & SLA** | `NotificationDelivery` (`notification_deliveries`) | **New v2.0** | `id`, `alert_event_id` FK, `channel` (`email`\|`ws_hmi`\|`pa_tts`\|`mqtt`), `recipient`, `provider_message_id`, `status` (`queued`\|`sent`\|`delivered`\|`failed`\|`deduplicated`), `latency_ms`, `error_detail`, `dispatched_at` |
| **Governance & Pillars** | `Review`, `Dataset`, `DatasetVersion`, `AIModel`, `ModelVersion`, `ApprovalRequest`, `Workflow`, `WorkflowExecution` | Baseline + SoD | 4 review dispositions, rights gate, dual-party SoD (`approver_id != requester_id`) |
| **Governance & Pillars** | `ProcessFingerprint`, `QualityForecast`, `InvestigationPacket`, `AdaptiveInspectionPlan`, `QualityMemoryEntry`, `SimulationRun` | Baseline + v2.0 Video/Gemini | All 6 pillars upgraded to reference `MediaArtifact` & `GeminiAnalysis` |
| **Audit Chain** | `AuditEvent` (`audit_events`) | Baseline + **Hash Chain** | Append-only ledger: `id`, `tenant_id`, `actor_sub`, `actor_username`, `action`, `target_id`, `payload_json`, `prev_hash`, `event_hash`, `created_at` |

---

## 4. OpenAPI v1 Endpoint Contracts (`/api/v1`)

All protected endpoints enforce `Authorization: Bearer <Keycloak JWT>` (validated via cached JWKS) or local-dev `HttpOnly` session + `X-ForgeSight-CSRF`, plus `tenant_id` / `plant_id` / `zone_ids` scoping and exact 7-role RBAC permissions.

| Method & Path | Required Permission | Status | Purpose & Contracts |
|---|---|---|---|
| `GET /api/v1/health` | Public | Baseline | Checks DB (`SELECT 1`), Redis (`PING`), and MinIO/S3 reachability; returns component health without secrets. |
| `GET /api/v1/auth/session` | Authenticated | Baseline + v2.0 | Returns verified Keycloak `sub`, `preferred_username`, `tenant_id`, `plant_id`, `zone_ids`, `roles[]`, `permissions[]`. |
| `POST /api/v1/auth/logout` | Authenticated | Baseline | Persists `jti` in `RevokedSession` + writes `auth.logout` `AuditEvent`. |
| `POST/GET/DELETE /api/v1/assets` | `asset:write` / `assets:read` | Baseline + `Zone` | Manage `plant -> line -> zone -> machine` hierarchy (`409` on duplicate or active children). |
| `POST/GET/PATCH /api/v1/streams` | `stream:manage` / `stream:view_zone` | **New v2.0** | Register, probe (`POST /streams/{id}/probe`), pause, or view RTSP/ONVIF/WebRTC `CameraStream` configs (credentials redacted). |
| `POST/GET /api/v1/terminals` | `terminal:manage` / `stream:view_zone` | **New v2.0** | Register `ZoneTerminal` PA/HMI endpoints and test TTS announcement (`POST /terminals/{id}/test-pa`). |
| `POST/GET /api/v1/inspections` | `inspection:create` / `inspections:read` | Baseline + v2.0 | Track B image upload (`<=20 MiB`), SHA-256 idempotency, Stage 1 CV + Stage 2 Gemini trigger. |
| `POST /api/v1/inspections/videos` | `inspection:create` | **New v2.0** | Track B video upload (`<=250 MiB` MP4/MOV/AVI/WebM); `ffprobe` validation; returns `202` with `inspection_id` & worker job status. |
| `GET /api/v1/inspections/{id}/artifacts/{artifact_id}` | `inspections:read` | **New v2.0** | Streams authenticated raw/annotated frames, clips, or signed MinIO/S3 pre-signed URLs with SHA-256 header. |
| `GET /api/v1/inspections/{id}/gemini-analysis` | `inspections:read` | **New v2.0** | Returns structured `GeminiAnalysis` JSON (category, severity, bboxes, timestamps, advisory hypotheses). |
| `POST /api/v1/inspections/{id}/reviews` | `inspection:review` (`quality_engineer`) | Baseline + v2.0 | Records human disposition (`confirmed_defect`, `false_positive`, `inconclusive`, `escalation_requested`). |
| `GET /api/v1/alerts` | `alert:acknowledge` / `audit:read` | **New v2.0** | Filterable alert queue (`severity`, `status`, `zone_id`, `machine_id`, SLA timer remaining). |
| `POST /api/v1/alerts/{id}/acknowledge` | `alert:acknowledge` | **New v2.0** | Operator/maintenance ack recording `operator_acknowledged_at`, `machine_stopped_at`, and `AuditEvent`. |
| `POST /api/v1/alerts/{id}/resolve` | `alert:resolve` (`quality_engineer`) | **New v2.0** | Quality Engineer closes `AlertEvent` linked to human `Review` disposition. |
| `WS /api/v1/ws/zones/{zone_id}/alerts` | `stream:view_zone` + zone scope | **New v2.0** | Real-time bi-directional Zone HMI WebSocket pushing `CRITICAL_STOP` / `WARNING` + TTS text & receiving acks. |
| `POST/GET /api/v1/assets/{id}/measurements` | `telemetry:read` / collector | Baseline + Timescale | Source-preserving PLC/SCADA telemetry ingestion & +/-60m correlation queries. |
| `POST /api/v1/inspections/{id}/measurement-associations` | `measurement:associate` | Baseline | Links or retracts (`.../retract`) operator-asserted telemetry context. |
| `GET/POST /api/v1/datasets`, `/models`, `/approvals` | `dataset:write`, `model:train`, `model:approve` | Baseline + SoD | Dataset rights gate, Model evaluation, and strict dual-party SoD approvals (`approver_id != submitter_id`). |
| `GET/POST /api/v1/intelligence/*` | Pillar-scoped RBAC | Baseline + v2.0 | Fingerprints, Forecasts, RCA Investigation Packets, Adaptive Plans, Quality Memory, What-If Simulations. |
| `GET /api/v1/audit-events`, `/audit-events/verify-chain`, `/alerts/sla-report` | `audit:read`, `report:export` | Baseline + v2.0 | Read-only immutable ledger, SHA-256 chain verifier, and SLA export for `compliance_auditor`. |

---

## 5. Sub-2-Second Alerting, Redis Cooldown & Gemini Integration Specs

![Figure 2: Sub-2-Second CRITICAL_STOP Alert, Zone Voice Stop and Audit Sequence](diagrams/fig4_alert_sequence.svg)

### 5.1 WebSocket Zone Alert Protocol (`/api/v1/ws/zones/{zone_id}/alerts`)
1. **Handshake:** Client connects with `Authorization: Bearer <token>` (or `Sec-WebSocket-Protocol` token carrier). Backend validates JWKS signature, `tenant_id`, and `zone_id in principal.zone_ids` (unless plant/tenant wide role). Unauthorized zone subscriptions close immediately with code `4403`.
2. **Server Push Event (`CRITICAL_STOP`):**
   ```json
   {
     "event_type": "CRITICAL_STOP_ALERT",
     "alert_id": "uuid",
     "zone_id": "ZONE-WELD-02",
     "machine_id": "WELD-ROBOT-04",
     "category": "hairline_crack",
     "severity": "CRITICAL_STOP",
     "confidence": 0.94,
     "tts_announcement": "Critical Alert in Zone ZONE-WELD-02: Pre-failure crack detected on Machine WELD-ROBOT-04. Stop Machine WELD-ROBOT-04 immediately and await Quality inspection.",
     "snapshot_url": "/api/v1/inspections/.../artifacts/...",
     "advisory_summary": "Advisory only: linear thermal-stress crack signature near die weld seam.",
     "detected_at": "2026-12-15T14:22:01.412Z"
   }
   ```
3. **Heartbeat:** Server sends `{"type": "ping"}` every `15s`; missed pong for `45s` marks `ZoneTerminal.status = "offline"` and notifies shift `plant_admin`.

### 5.2 Redis Cooldown & Transactional Outbox Engine
- **Key Schema:** `forgesight:cooldown:{tenant_id}:{machine_id}:{category}` with `SET NX EX ${ALERT_COOLDOWN_SECONDS}` (default `120s`).
- **Behavior:**
  - Every `CRITICAL_STOP` detection ALWAYS writes an `AlertEvent` row to PostgreSQL inside the same transaction as `GeminiAnalysis` + outbox message—**zero silent alert loss**.
  - If `SET NX EX` returns `1` (fresh incident), Celery workers immediately fan out: (1) Zone WebSocket/MQTT + TTS/PA broadcast, and (2) high-priority Email to assigned `quality_engineer` and `maintenance_engineer`.
  - If `SET NX EX` returns `0` (active cooldown), notification fan-out is suppressed (`NotificationDelivery.status = "deduplicated"`) and `AlertEvent.deduplicated_parent_id` links to the active incident.
  - **Fail-Open Notification on Redis Outage:** If Redis is unreachable, `alert_engine.py` logs a degraded-cache warning and falls back to PostgreSQL recent-alert timestamp lookup (`SELECT ... WHERE detected_at > now() - interval`) so safety alerts never fail silently.

### 5.3 Google Gemini Multimodal Service (`gemini_service.py`)
- **Configuration:** Reads `GEMINI_API_KEY` (via `SecretStr` in `config.py`), `GEMINI_MODEL` (default `gemini-2.5-flash`), `GEMINI_TIMEOUT_SECONDS` (default `15`), and `GEMINI_MODE` (`live` | `mock`).
- **Execution (`google-genai` SDK):**
  - Uses `genai.Client(api_key=settings.gemini_api_key.get_secret_value())`.
  - Passes inline image/keyframe bytes (`types.Part.from_bytes`) or uploaded video URI (`client.files.upload`), Stage 1 CV bounding boxes, asset/manufacturing stage context, and correlated `ProcessMeasurement` JSON.
  - Enforces structured JSON output via `types.GenerateContentConfig(response_mime_type="application/json", response_schema=GeminiDiagnosticSchema, temperature=0.1)`.
- **Fail-Closed & Epistemic Honesty Guard:**
  - Prompt instructions and Pydantic validators enforce `advisory_unconfirmed=True` and prohibit claims of verified physical root cause.
  - Any timeout, HTTP `429`/`5xx`, safety block, or schema mismatch catches cleanly, sets `GeminiAnalysis.status="fallback_human_review"`, preserves Stage 1 predictions, and routes to human inspection.

### 5.4 Keycloak JWKS Middleware (`security.py` & `oidc.py`)
- Validates JWT signatures against `KEYCLOAK_JWKS_URL` (`forgesight-prod` realm) with `RS256`/`ES256`, TTL-cached keys (`300s`), and automatic `kid`-miss refresh on key rotation.
- Validates `iss == KEYCLOAK_ISSUER_URL`, `aud` includes `forgesight-backend`, `exp`, `nbf`, and checks `RevokedSession` on `jti`.
- Extracts `actor_sub = claims["sub"]` and `actor_username = claims["preferred_username"]` so every `AuditEvent` attributes actions to a real authenticated user—never `local-operator`.
