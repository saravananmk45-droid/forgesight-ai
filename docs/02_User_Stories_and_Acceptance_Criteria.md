# ForgeSight AI — User Stories and Acceptance Criteria

| Document Control | Value |
|---|---|
| Document ID | FS-DOC-02 |
| Version | 2.0 (Local End-to-End Target; Baseline v1.0 Explicit) |
| Status | Exhaustive User Stories & Acceptance Criteria (Cloud Deployment Out of Scope) |
| Date | 2026-12-15 |
| Keycloak Realm | `forgesight-prod` (7 Canonical Roles) |
| Companion Specs | `FS-DOC-01` (BRD), `FS-DOC-03` (Frontend), `FS-DOC-04` (Backend), `FS-DOC-05` (Tech Stack & Local Architecture) |

---

## 1. Epics Overview & 7-Role Traceability Matrix

This document defines **10 Epics (`EP-01`–`EP-10`)** and **28 Implementation-Ready User Stories (`US-001`–`US-028`)** executing **100% end-to-end on a local developer machine** via local Keycloak, PostgreSQL/SQLite, Redis, Mailpit SMTP, FFmpeg/OpenCV, and Google Gemini (`GEMINI_API_KEY`).

| Epic | Domain | User Stories | Primary Keycloak Roles |
|---|---|---|---|
| **EP-01** | Local Keycloak SSO, 7-Role RBAC & Multi-Tenancy | `US-001` – `US-003` | `platform_super_admin`, `plant_admin`, All Roles |
| **EP-02** | Plant Hierarchy, RTSP/Webcam/MP4 Streams & Zone PA Terminals | `US-004` – `US-006` | `plant_admin`, `quality_engineer` |
| **EP-03** | Track 1: Continuous Live Stream Ingestion & Imaging Resilience | `US-007` – `US-009` | `machine_operator`, `plant_admin`, `quality_engineer` |
| **EP-04** | Track 2: Manual Image & Video Upload Analysis | `US-010` – `US-011` | `machine_operator`, `quality_engineer` |
| **EP-05** | Two-Stage Vision + Google Gemini Multimodal Reasoning | `US-012` – `US-013` | `quality_engineer`, `machine_operator`, `ml_engineer` |
| **EP-06** | Sub-2s Mailpit/SMTP Email, Zone HMI & TTS Voice Stop Alerts | `US-014` – `US-016` | `machine_operator`, `quality_engineer`, `maintenance_engineer` |
| **EP-07** | Human Disposition, Telemetry Correlation & Root-Cause Investigation | `US-017` – `US-020` | `quality_engineer`, `maintenance_engineer`, `machine_operator` |
| **EP-08** | Quality Memory, Dataset Provenance & Model SoD Governance | `US-021` – `US-023` | `ml_engineer`, `quality_engineer` |
| **EP-09** | Fingerprints, Degradation Forecasts, Adaptive Plans & What-If Simulator | `US-024` – `US-026` | `quality_engineer`, `maintenance_engineer` |
| **EP-10** | Compliance Audit Chain, SLA Exports & Local Backup/Restore | `US-027` – `US-028` | `compliance_auditor`, `platform_super_admin` |

---

## 2. Epic EP-01: Local Keycloak SSO, 7-Role RBAC & Multi-Tenancy

### US-001 — Keycloak OIDC PKCE Sign-In & Elimination of `local-operator`
- **Actor:** All 7 Personas | **Priority:** Critical | **Status:** Partial in Baseline v1.0 (legacy 8-role `rbac.py` + `actor="local-operator"` in `routers/auth.py:138` must be retired)
- **User Story:** As an industrial user, I want to sign in via local Keycloak (`forgesight-prod`) using OIDC Authorization Code + PKCE so every API request and audit entry is cryptographically attributed to my verified identity, tenant, plant, and zone scope.
- **BRD / Security:** `SEC-01`, `SEC-02`, `NFR-02`
- **Preconditions:** Local Keycloak (`http://127.0.0.1:8180/realms/forgesight-prod`) is running with realm roles and client `forgesight-frontend` (PKCE S256).
- **Main Workflow:** Browser opens ForgeSight -> `keycloak-js` redirects to Keycloak PKCE login -> user enters credentials -> FastAPI validates JWT via cached JWKS (`RS256`), extracts `sub`, `preferred_username`, `tenant_id`, `plant_id`, `zone_ids`, and `realm_access.roles` -> returns verified session profile.
- **Exception Flows:** Missing `tenant_id` or unmapped role returns `403`; revoked `jti` returns `401`; Keycloak JWKS unreachable fails closed with `503`.
- **Acceptance Criteria:**
  - **Given** a valid Keycloak JWT for user `qe.demo`, **When** calling `POST /api/v1/assets` or `POST /api/v1/inspections`, **Then** `AuditEvent.actor_username` records `qe.demo` and `actor_sub` records the Keycloak `sub`—never `"local-operator"`.
  - **Given** a user logs out via `POST /api/v1/auth/logout`, **When** reusing that JWT `jti`, **Then** all protected REST and WebSocket endpoints return `401` immediately.

### US-002 — Multi-Tenant Provisioning & Super Admin Separation
- **Actor:** `platform_super_admin` | **Priority:** High | **Status:** Partial in Baseline v1.0
- **User Story:** As an Enterprise IT/OT Architect, I want to create tenant workspaces, configure local retention policies, and inspect Keycloak/service diagnostics without accessing plant quality dispositions.
- **BRD / Security:** `FR-01`, `SEC-03`
- **Acceptance Criteria:**
  - **Given** a `platform_super_admin` JWT, **When** creating tenant `plant-north` with `retention_days=365`, **Then** an isolated `Tenant` record and `./storage/tenants/plant-north/` directory are initialized and audited.
  - **Given** a `platform_super_admin` JWT, **When** attempting `POST /api/v1/inspections/{id}/reviews` or `POST /api/v1/models/{id}/versions/{v}/approve`, **Then** the backend returns `403 Forbidden`.

### US-003 — Plant User Role & Zone Scope Assignment
- **Actor:** `plant_admin` | **Priority:** High | **Status:** Partial in Baseline v1.0 (needs `plant_id`/`zone_ids` enforcement)
- **User Story:** As a Plant Manager, I want to assign operators, quality engineers, and maintenance engineers to specific Plants and Zones so alerts and streams route strictly to authorized shift personnel.
- **BRD / Security:** `FR-01`, `SEC-02`, `NFR-02`
- **Acceptance Criteria:**
  - **Given** `plant_admin` assigns `op.weld01` to `plant_id="P1"`, `zone_ids=["ZONE-WELD-02"]`, **When** `op.weld01` connects to `/api/v1/ws/zones/ZONE-WELD-02/alerts`, **Then** the WebSocket connects; **When** attempting `/api/v1/ws/zones/ZONE-PAINT-01/alerts`, **Then** the server closes the socket with `4403`.

---

## 3. Epic EP-02: Plant Topology, Local Streams & Zone PA Terminals

### US-004 — Hierarchical Plant-to-Machine Asset Registration
- **Actor:** `plant_admin` | **Priority:** Critical | **Status:** Partial in Baseline v1.0 (`Asset` exists; `zone` type & `manufacturing_stage` added in v2.0)
- **User Story:** As a Plant Manager, I want to register the four-level hierarchy (`Plant -> Line -> Zone -> Machine`) with manufacturing stage metadata (`stamping`, `welding`, `cnc`, `paint`, `assembly`, `eol`).
- **BRD:** `FR-01`, `BR-01`
- **Acceptance Criteria:**
  - **Given** registered `Plant -> Line -> Zone`, **When** registering `Machine` `PRESS-04` (`manufacturing_stage="stamping"`), **Then** `POST /api/v1/assets` returns `201`, enforces `uq_asset_tenant_external` (`409` on duplicate), and blocks parent deletion (`409`) while children exist.

### US-005 — Camera Stream Onboarding (RTSP, USB Webcam & Looped MP4 Simulator)
- **Actor:** `plant_admin` | **Priority:** Critical | **Status:** Target v2.0 (New)
- **User Story:** As a Plant Manager, I want to register camera streams bound to a `Machine`—supporting RTSP/ONVIF URLs, local USB webcams (`webcam://0`), or local looped MP4 stream simulators (`sim://...`)—and verify connectivity before starting live monitoring.
- **BRD:** `FR-01`, `FR-02`, `SEC-04`
- **Acceptance Criteria:**
  - **Given** `Machine` `PRESS-04`, **When** `plant_admin` calls `POST /api/v1/streams` with `protocol="mp4_simulator"`, `stream_uri="./storage/samples/die_crack.mp4"`, and `target_fps=2.0`, **Then** embedded RTSP credentials (if any) are encrypted at rest, redacted from `GET /api/v1/streams`, and `POST /api/v1/streams/{id}/probe` verifies frame readability (`width`, `height`, `fps`) before activation.

### US-006 — Zone HMI / PA Terminal Binding & Shift Email Routing
- **Actor:** `plant_admin` | **Priority:** Critical | **Status:** Target v2.0 (New)
- **User Story:** As a Plant Manager, I want to bind a `ZoneTerminal` (kiosk display + TTS/PA endpoint) and configure shift-assigned `quality_engineer` and `maintenance_engineer` email recipients per `Zone`.
- **BRD:** `FR-01`, `FR-07`, `FR-08`, `SAFE-04`
- **Acceptance Criteria:**
  - **Given** `Zone` `ZONE-STAMP-01`, **When** registering `ZoneTerminal` `HMI-STAMP-01` with shift email recipients and calling `POST /api/v1/terminals/{id}/test-pa`, **Then** a non-critical test chime/speech event fires over WebSocket and logs `terminal.tested` in `AuditEvent`.

---

## 4. Epic EP-03: Track 1 — Continuous Live Stream Ingestion

### US-007 — Live Camera Wall with Real-Time Bounding-Box Overlays
- **Actor:** `machine_operator`, `quality_engineer`, `plant_admin` | **Priority:** Critical | **Status:** Target v2.0 (New)
- **User Story:** As a Machine Operator or Quality Engineer, I want to watch live camera feeds for my authorized zones with real-time Stage 1 bounding boxes and stream health badges so I can observe developing anomalies immediately.
- **BRD:** `FR-02`, `NFR-04`
- **Acceptance Criteria:**
  - **Given** active `CameraStream` feeds in `zone-1` (including local MP4 simulator or webcam), **When** opening `/live-wall`, **Then** live MJPEG/WebRTC frames render with synchronized bounding-box overlays, FPS counter, and `LIVE` status badge.
  - **Given** a `machine_operator` restricted to `zone-1`, **When** requesting frames from `zone-2`, **Then** the API returns `403 Forbidden`.

### US-008 — Industrial Glare, Blur & Frame-Drop Quality Gating
- **Actor:** Stream Ingestion Worker (monitored by `plant_admin` / `ml_engineer`) | **Priority:** Critical | **Status:** Target v2.0 (New)
- **User Story:** As a Vision/Reliability team, I want live frames exhibiting extreme glare (`> 25%` pixels `> 250`), motion blur (`Laplacian variance < 45`), or dropped packets to be gated before AI inference so lighting artifacts never trigger false `CRITICAL_STOP` alarms.
- **BRD:** `FR-02`, `SAFE-03`
- **Acceptance Criteria:**
  - **Given** a synthetic blurred or over-exposed frame from a stream, **When** `stream_ingest.py` evaluates pre-inference quality, **Then** the frame is tagged `quality_gate_status="degraded_imaging"`, Stage 2 Gemini is skipped, and the tile displays `DEGRADED IMAGING`.

### US-009 — Exponential-Backoff RTSP Reconnection & Outage Visibility
- **Actor:** `plant_admin`, `machine_operator` | **Priority:** High | **Status:** Target v2.0 (New)
- **User Story:** As a Machine Operator, I want the platform to reconnect automatically with exponential backoff (`1s..60s`) on transient camera jitter while clearly showing an offline warning when a camera stays down.
- **BRD:** `FR-02`, `SAFE-03`
- **Acceptance Criteria:**
  - **Given** a camera stream stops emitting frames for `> 5s`, **When** 3 reconnect attempts fail, **Then** `CameraStream.status` updates to `"offline"`, the HMI tile displays an accessible `STREAM OFFLINE` banner, and `AuditEvent("stream.offline")` is recorded.

---

## 5. Epic EP-04: Track 2 — Manual Image & Video Upload Analysis

### US-010 — Multi-Format High-Resolution Image Upload (`<= 20 MiB`)
- **Actor:** `machine_operator`, `quality_engineer` | **Priority:** Critical | **Status:** Implemented in Baseline v1.0 (limit expanded to `20 MiB` + Stage 2 Gemini trigger)
- **User Story:** As a Machine Operator, I want to upload high-resolution inspection images (`JPEG`, `PNG`, `WebP`, `BMP` up to `20 MiB`) bound to a `Machine`, `source_id`, `product_code`, and `batch_code` so suspected parts receive immediate Stage 1 + Gemini analysis.
- **BRD:** `FR-03`
- **Acceptance Criteria:**
  - **Given** a valid `PNG`/`JPEG` `<= 20 MiB`, **When** submitted to `POST /api/v1/inspections`, **Then** the server verifies magic bytes and `<= 20 MP` bounds, stores it under `./storage/tenants/{tenant_id}/inspections/`, returns `201` (`200` on identical SHA-256 replay, `409` on conflicting hash), and triggers Stage 1 + Stage 2 analysis.

### US-011 — Recorded Inspection Video Upload & Keyframe Extraction (`<= 250 MiB`)
- **Actor:** `machine_operator`, `quality_engineer` | **Priority:** Critical | **Status:** Target v2.0 (New)
- **User Story:** As a Machine Operator or Quality Engineer, I want to upload recorded inspection videos (`MP4`, `MOV`, `AVI`, `WebM` up to `250 MiB`, `<= 300s`) of abnormal equipment behavior or welds so the platform extracts keyframes and analyzes temporal progression.
- **BRD:** `FR-03`, `FR-05`
- **Acceptance Criteria:**
  - **Given** a valid `MP4` video `<= 250 MiB`, **When** uploaded via `POST /api/v1/inspections/videos`, **Then** `ffprobe` verifies container/codec safety, extracts `1 FPS` keyframes (capped at `16`) + metadata (`duration_ms`, `fps`), stores the raw video `MediaArtifact` with `SHA-256`, and returns `202 Accepted` with `inspection_id`.
  - **Given** a payload `> 250 MiB` or disguised non-video file, **When** uploaded, **Then** the API rejects with `413` or `415`/`422` and writes zero files to `./storage`.

---

## 6. Epic EP-05: Two-Stage Vision + Google Gemini Multimodal Reasoning

### US-012 — Structured Gemini Multimodal Reasoning (`GEMINI_API_KEY`)
- **Actor:** `quality_engineer`, `machine_operator` | **Priority:** Critical | **Status:** Target v2.0 (New)
- **User Story:** As a Quality Engineer, I want flagged live clips and manual uploads—combined with correlated `ProcessMeasurement` telemetry—to be analyzed by Google Gemini (`google-genai` + `GEMINI_API_KEY`) returning strict JSON diagnostics and advisory hypotheses.
- **BRD:** `FR-05`, `AI-02`, `AI-03`, `AI-04`
- **Acceptance Criteria:**
  - **Given** `GEMINI_MODE=live` with a valid `GEMINI_API_KEY` (or `GEMINI_MODE=mock` in offline CI), **When** Stage 2 runs on keyframes/clip + telemetry, **Then** `GeminiAnalysis` persists `defect_category`, `severity` (`INFO`|`WARNING`|`CRITICAL_STOP`), `confidence_score`, `bounding_boxes`/`video_timestamps`, `visual_evidence_summary`, `root_cause_hypotheses` (`advisory_unconfirmed=true`), and `recommended_containment_action`.
  - **Given** Gemini times out (`> 15s`) or returns malformed JSON, **When** Pydantic validation fails, **Then** `GeminiAnalysis.status` is set to `"fallback_human_review"`, Stage 1 prediction is preserved, and safety alerting is not suppressed.

### US-013 — Cryptographic SHA-256 Local Evidence Vault Integrity
- **Actor:** `quality_engineer`, `compliance_auditor` | **Priority:** Critical | **Status:** Partial in Baseline v1.0 (expanded to video clips + Gemini JSON in v2.0)
- **User Story:** As a Quality Engineer, I want every raw frame, video clip, annotated image, Gemini JSON payload, and telemetry snapshot stored with its `SHA-256` digest in `./storage` and PostgreSQL/SQLite so tampering is immediately detectable.
- **BRD:** `FR-06`, `SEC-06`
- **Acceptance Criteria:**
  - **Given** a persisted `MediaArtifact` and `GeminiAnalysis`, **When** retrieving the artifact or running evidence verification, **Then** the server recomputes `SHA-256` against the stored file; any mismatch returns `500`/`409` integrity alert and logs `evidence.tamper_detected`.

---

## 7. Epic EP-06: Sub-2s Mailpit Email, Zone HMI & TTS Voice Stop Alerts

### US-014 — Redis 60-Second Cooldown & Deduplication Engine
- **Actor:** Alert Worker (`plant_admin` configured) | **Priority:** Critical | **Status:** Target v2.0 (New)
- **User Story:** As a Plant Manager, I want repeated detections of the same defect category on the same machine within `60 seconds` deduplicated for email/PA notifications while every frame still attaches to the active incident record.
- **BRD:** `FR-06`, `NFR-03`
- **Acceptance Criteria:**
  - **Given** a `CRITICAL_STOP` `hairline_crack` alert fired on `PRESS-04` at `t=0s`, **When** 5 additional frames trigger `hairline_crack` on `PRESS-04` between `t=1s` and `t=45s`, **Then** Redis `SET NX EX 60` suppresses duplicate emails and TTS announcements (`NotificationDelivery.status="deduplicated"`), while all 5 inspections link to the active `AlertEvent`.
  - **Given** Redis is stopped locally, **When** a `CRITICAL_STOP` event occurs, **Then** `alert_engine.py` falls back to SQL recent-alert lookup and still dispatches the alert without silent loss.

### US-015 — Sub-2-Second Automated HTML Incident Email via Local SMTP / Mailpit
- **Actor:** `quality_engineer`, `maintenance_engineer` | **Priority:** Critical | **Status:** Target v2.0 (New)
- **User Story:** As a Quality or Maintenance Engineer, I want an instant HTML email in my local Mailpit/SMTP inbox when a `CRITICAL_STOP` event occurs so I can inspect the annotated snapshot and Gemini hypotheses immediately.
- **BRD:** `FR-07`, `NFR-01`
- **Acceptance Criteria:**
  - **Given** a fresh `CRITICAL_STOP` `AlertEvent`, **When** Celery/worker processes the outbox task, **Then** an HTML email containing `Machine_ID`, `Plant/Line/Zone` path, embedded annotated PNG snapshot, Gemini summary, sensor snapshot, and deep-link URL is delivered to Mailpit (`localhost:8025`) in `< 2.0s` p95 with `NotificationDelivery.status="sent"`.
  - **Given** local SMTP rejects connection, **When** delivery fails, **Then** worker logs `status="failed"`, retries up to `3` times (`status="retried"`), and does not block Zone WebSocket push.

### US-016 — Full-Screen Zone Red Overlay, Web Speech TTS Voice Stop & Operator Ack
- **Actor:** `machine_operator` | **Priority:** Critical | **Status:** Target v2.0 (New)
- **User Story:** As a Machine Operator, I want an unmistakable full-screen red containment overlay and automated TTS voice stop announcement naming my exact Zone and Machine ID so I can stop the machine safely per SOP.
- **BRD:** `FR-08`, `FR-09`, `NFR-04`, `SAFE-01`
- **Acceptance Criteria:**
  - **Given** an active WebSocket connection `/api/v1/ws/zones/{zone_id}/alerts`, **When** `CRITICAL_STOP_ALERT` arrives, **Then** the Zone HMI opens a full-screen red modal (`WCAG AA` contrast, visual caption banner) and calls `window.speechSynthesis.speak(...)` with exact text: *"Critical Alert in Zone [Zone_ID]: Pre-failure crack detected on Machine [Machine_ID]. Stop Machine [Machine_ID] immediately and await Quality inspection."*
  - **Given** the overlay is active, **When** the operator stops the machine and clicks `Acknowledge & Confirm Machine Stopped`, **Then** `POST /api/v1/alerts/{id}/acknowledge` records `operator_acknowledged_at`, `machine_stopped_at`, and `AuditEvent`.
  - **Given** no acknowledgement arrives within `30s`, **When** the SLA timer fires, **Then** `AlertEvent.status` updates to `"escalated"` and notifies `plant_admin`.

---

## 8. Epic EP-07: Human Disposition, Telemetry & Root-Cause Investigation

### US-017 — Source-Preserving Process Telemetry Ingestion
- **Actor:** `maintenance_engineer`, Local OT Collector | **Priority:** High | **Status:** Implemented in Baseline v1.0
- **Acceptance Criteria:** `POST /api/v1/assets/{external_id}/measurements` validates `<=38` digits, `<=18` scale, timezone-bearing RFC 3339 (`<=6` fractional digits), tags `in_order`/`late_arrival`, returns `200` on replay and `409` on conflict.

### US-018 — Operator Local Context Association & Retraction
- **Actor:** `machine_operator`, `quality_engineer` | **Priority:** Medium | **Status:** Implemented in Baseline v1.0
- **Acceptance Criteria:** Linking or retracting a same-asset measurement requires `rationale.strip()` `>= 5` chars, executes conditional atomic state transition, and writes `AuditEvent`.

### US-019 — Quality Engineer Human Disposition & Alert Resolution
- **Actor:** `quality_engineer` | **Priority:** Critical | **Status:** Partial in Baseline v1.0 (adds `alert:resolve` closure in v2.0)
- **Acceptance Criteria:** Only `quality_engineer` can record `confirmed_defect` | `false_positive` | `inconclusive` | `escalation_requested` via `POST /api/v1/inspections/{id}/reviews` and close `AlertEvent` (`engineer_resolved_at`); `machine_operator` and `platform_super_admin` receive `403`.

### US-020 — Explainable Root-Cause Investigation Packet & Maintenance Logging
- **Actor:** `quality_engineer`, `maintenance_engineer` | **Priority:** High | **Status:** Partial in Baseline v1.0 (adds Gemini hypothesis fusion in v2.0)
- **Acceptance Criteria:** `POST /api/v1/intelligence/investigations` aggregates active links, `+/-60m` telemetry (`z_dev >= 1.5`), `24h` `MaintenanceRecord`s, `ProcessFingerprint`, and `GeminiAnalysis` hypotheses strictly labeled `advisory_unconfirmed=true`; maintenance logs enforce `(asset_id, source_system, source_id)` idempotency.

---

## 9. Epic EP-08: Quality Memory, Datasets & Model SoD Governance

### US-021 — Quality Memory Curation & Dual-Reviewer Adjudication
- **Actor:** `ml_engineer`, `quality_engineer` | **Priority:** High | **Status:** Implemented in Baseline v1.0
- **Acceptance Criteria:** `POST /api/v1/intelligence/quality-memory` records immutable entries from human reviews; `quality_engineer` adjudication promotes entries to `DatasetVersion` without automatic model weight updates (`AI-005`).

### US-022 — Rights-Cleared Dataset Versioning & Cross-Split Leakage Guard
- **Actor:** `ml_engineer` | **Priority:** High | **Status:** Implemented in Baseline v1.0 (video clip manifests added in v2.0)
- **Acceptance Criteria:** `forgesight dataset-validate` and `POST /api/v1/datasets/{id}/versions` reject missing `--rights-reviewed`, unknown licenses, corrupt images, and exact `SHA-256` or perceptual `dhash` duplicates across `train`/`test` splits (`422`).

### US-023 — Model Evaluation & Dual-Party SoD Promotion Gate
- **Actor:** `ml_engineer` (submitter), `quality_engineer` (approver) | **Priority:** Critical | **Status:** Implemented in Baseline v1.0 (align to 7 roles in v2.0)
- **Acceptance Criteria:** `ModelVersion` evaluation reports PR-AUC, ROC-AUC, F1, 95% Wilson CIs, and CPU latency; `ml_engineer` attempting self-approval on `POST /api/v1/approvals/{id}/decide` is rejected (`403`/`409`); separate `quality_engineer` approval promotes SHA-256-verified artifact.

---

## 10. Epic EP-09: Fingerprints, Forecasts, Adaptive Plans & Simulation

### US-024 — Visual Process Fingerprint Baseline & Approval
- **Actor:** `quality_engineer` | **Priority:** Medium | **Status:** Partial in Baseline v1.0 (adds joint visual embedding baseline in v2.0)
- **Acceptance Criteria:** `POST /api/v1/intelligence/fingerprints` computes parameter `median`/`IQR`/`MAD`/`p05`/`p95` + visual embedding stats, suppresses `mixed_units` or `< 3` readings, signs with `SHA-256`, and requires `quality_engineer` approval.

### US-025 — Quality Degradation Forecast & Floor-Bounded Adaptive Plan
- **Actor:** `quality_engineer`, `maintenance_engineer` | **Priority:** Medium | **Status:** Partial in Baseline v1.0 (adds EWMA/CUSUM in v2.0)
- **Acceptance Criteria:** `< 5` scored inspections returns `status="insufficient_data"`; adaptive plan `recommended_rate` is strictly clipped to `[max(0.10, mandatory_floor), 1.0]` and requires `quality_engineer` approval.

### US-026 — What-If Production Simulator with `422` OOD Guard
- **Actor:** `maintenance_engineer`, `quality_engineer` | **Priority:** Low | **Status:** Implemented in Baseline v1.0
- **Acceptance Criteria:** `POST /api/v1/intelligence/simulations` rejects mixed units, `< 3` historical readings, non-finite inputs, or values outside `[obs_min - 0.10*span, obs_max + 0.10*span]` with `422`.

---

## 11. Epic EP-10: Compliance Audit Chain & Local Recovery

### US-027 — Read-Only ISO/IATF Audit Verification & SLA Exports
- **Actor:** `compliance_auditor` | **Priority:** High | **Status:** Partial in Baseline v1.0 (adds hash-chain verify & alert SLA report in v2.0)
- **Acceptance Criteria:** `compliance_auditor` can query `/api/v1/audit-events`, verify SHA-256 chaining (`GET /api/v1/audit-events/verify-chain`), and export alert response SLAs (`GET /api/v1/alerts/sla-report`), while receiving `403` on all mutating endpoints.

### US-028 — Local Workspace Backup, Integrity Check & Non-Overwriting Restore
- **Actor:** `platform_super_admin` | **Priority:** Medium | **Status:** Implemented in Baseline v1.0 (`backup.py` + `cli.py`)
- **Acceptance Criteria:** `forgesight backup-local`, `verify-local-backup`, and `restore-local-backup` create atomic SQLite/DB + `./storage` ZIP archives with SHA-256 `manifest.json`, reject symlinks, pass `PRAGMA integrity_check`, and refuse overwriting non-empty targets.
