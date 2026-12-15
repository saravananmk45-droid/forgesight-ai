# ForgeSight AI — User Stories and Acceptance Criteria

| Document Control | Value |
|---|---|
| Document ID | FS-DOC-02 |
| Version | 2.0 (Production Requirement Baseline; Baseline v1.0 Explicit) |
| Status | Production Target Specification (7-Role `forgesight-prod` RBAC Aligned) |
| Date | 2026-12-15 |
| Companion Specs | `FS-DOC-01` (BRD), `FS-DOC-03` (Frontend), `FS-DOC-04` (Backend), `FS-DOC-05` (Tech Stack & Architecture) |

---

## 1. Epics Overview & Role Coverage

This specification defines **10 Epics (`EP-01`–`EP-10`)** and **28 Production User Stories (`US-001`–`US-028`)** mapped strictly to the **7-Role Keycloak `forgesight-prod` RBAC architecture** (`platform_super_admin`, `plant_admin`, `quality_engineer`, `machine_operator`, `maintenance_engineer`, `ml_engineer`, `compliance_auditor`). Every story declares whether it is **Verified in Baseline v1.0**, **Partially Implemented (Upgrade Required)**, or **Production Target v2.0 (New)**.

| Epic | Domain | User Stories | Primary Roles |
|---|---|---|---|
| **EP-01** | Enterprise Identity, Keycloak SSO & Tenancy | `US-001` – `US-003` | `platform_super_admin`, `plant_admin`, All Roles |
| **EP-02** | Plant Topology, Camera Streams & Zone PA Terminals | `US-004` – `US-006` | `plant_admin`, `quality_engineer` |
| **EP-03** | Track A: Continuous Live RTSP/ONVIF Stream Monitoring | `US-007` – `US-009` | `machine_operator`, `plant_admin`, `quality_engineer` |
| **EP-04** | Track B: Manual Image & Video Upload Analysis | `US-010` – `US-011` | `machine_operator`, `quality_engineer` |
| **EP-05** | Two-Stage Vision + Google Gemini Multimodal Reasoning | `US-012` – `US-013` | `quality_engineer`, `machine_operator`, `ml_engineer` |
| **EP-06** | Sub-2s Email Dispatch, Zone HMI & TTS Voice Stop Alerts | `US-014` – `US-016` | `machine_operator`, `quality_engineer`, `maintenance_engineer` |
| **EP-07** | Human Disposition, Telemetry & Root-Cause Investigation | `US-017` – `US-020` | `quality_engineer`, `maintenance_engineer`, `machine_operator` |
| **EP-08** | Quality Memory, Dataset Provenance & Model SoD Governance | `US-021` – `US-023` | `ml_engineer`, `quality_engineer` |
| **EP-09** | Process Fingerprints, Forecasts, Adaptive Plans & Simulation | `US-024` – `US-026` | `quality_engineer`, `maintenance_engineer` |
| **EP-10** | Compliance Audit Ledger, Evidence Chain & Recovery | `US-027` – `US-028` | `compliance_auditor`, `platform_super_admin` |

---

## 2. Epic EP-01: Enterprise Identity, Keycloak SSO & Tenancy

### US-001 — Keycloak OIDC PKCE Sign-In & 7-Role Scope Enforcement
- **Actor:** All 7 Personas | **Priority:** Critical | **Status:** Partial in Baseline v1.0 (legacy 8-role `rbac.py` + `local-operator` bug must be replaced with 7-role `forgesight-prod` OIDC PKCE)
- **User Story:** As an industrial user, I want to authenticate via Keycloak (`forgesight-prod`) using Authorization Code + PKCE so that my session is bound to my verified identity, tenant, plant, zone scope, and exact role permissions.
- **BRD / Security:** `SEC-01`, `SEC-02`, `NFR-02`
- **Acceptance Criteria:**
  - **Given** an unauthenticated browser session, **When** a user accesses ForgeSight AI, **Then** `keycloak-js` initiates OIDC Authorization Code + PKCE against realm `forgesight-prod` without storing long-lived credentials in `localStorage`.
  - **Given** a valid Keycloak JWT, **When** the backend validates the token via cached JWKS (`RS256`/`ES256`), **Then** it extracts `sub`, `preferred_username`, `tenant_id`, `plant_id`, `zone_ids`, and `realm_access.roles`, rejects unmapped or multi-tenant-mismatched tokens with `403`, and never falls back to `actor="local-operator"`.
  - **Given** a user logs out or has their session revoked, **When** any subsequent API or WebSocket request uses that `jti`, **Then** the backend rejects it immediately with `401` and logs `auth.logout`.

### US-002 — Multi-Tenant Provisioning & Cluster Governance
- **Actor:** `platform_super_admin` | **Priority:** High | **Status:** Partial in Baseline v1.0
- **User Story:** As an Enterprise IT/OT Architect, I want to provision tenants, configure retention policies, and monitor cluster/realm sync health without accessing plant quality disposition controls.
- **BRD / Security:** `FR-01`, `SEC-03`, `NFR-07`
- **Acceptance Criteria:**
  - **Given** a `platform_super_admin` session, **When** creating a new tenant with retention settings, **Then** an isolated `Tenant` record and S3 prefix boundary are provisioned and an `AuditEvent` is written.
  - **Given** a `platform_super_admin` user, **When** attempting `POST /inspections/{id}/reviews` or `POST /approvals/{id}/decide` for a model promotion, **Then** the API returns `403 Forbidden` enforcing role boundary (`SEC-03`).

### US-003 — Plant User Role & Zone Assignment
- **Actor:** `plant_admin` | **Priority:** High | **Status:** Partial in Baseline v1.0 (needs `plant_id`/`zone_ids` scoping)
- **User Story:** As a Plant Manager, I want to assign operators, quality engineers, and maintenance engineers to specific Plants and Zones so that alerts and camera feeds are routed strictly to responsible shift personnel.
- **BRD / Security:** `FR-01`, `SEC-02`
- **Acceptance Criteria:**
  - **Given** a `plant_admin` managing Plant A, **When** assigning a `machine_operator` to `zone-weld-02`, **Then** the operator receives `stream:view_zone` and WebSocket alert subscriptions exclusively for `zone-weld-02` and is denied access (`403`) to other plants.

---

## 3. Epic EP-02: Plant Topology, Camera Streams & Zone PA Terminals

### US-004 — Hierarchical Plant-to-Machine Asset Registration
- **Actor:** `plant_admin` | **Priority:** Critical | **Status:** Partial in Baseline v1.0 (`Asset` exists; explicit `Zone` hierarchy & cascade guards upgraded in v2.0)
- **User Story:** As a Plant Manager, I want to register the full physical hierarchy (`Plant -> Line -> Zone -> Machine`) along with manufacturing stage metadata (`stamping`, `welding`, `cnc`, `paint`, `assembly`, `eol`).
- **BRD:** `FR-01`, `BR-01`
- **Acceptance Criteria:**
  - **Given** a valid `Plant` and `Line`, **When** registering a `Zone` and child `Machine`, **Then** scoped uniqueness (`tenant_id, external_id`) is enforced (`409` on duplicate) and deletion of a parent with active children is blocked (`409`).

### US-005 — RTSP / ONVIF / WebRTC Camera Stream Onboarding
- **Actor:** `plant_admin` | **Priority:** Critical | **Status:** Target v2.0 (New)
- **User Story:** As a Plant Manager, I want to register and health-test industrial camera streams bound to specific machines so continuous visual monitoring starts safely without exposing camera credentials in UI responses.
- **BRD:** `FR-01`, `FR-02`, `SEC-04`
- **Acceptance Criteria:**
  - **Given** a `Machine` asset, **When** `plant_admin` submits `POST /api/v1/streams` with `rtsp_url`, `protocol`, `target_fps`, and credential reference, **Then** credentials are encrypted/referenced securely, never returned in plaintext on `GET /streams`, and a connection probe verifies stream reachability before activating sampling.

### US-006 — Zone HMI & PA Audio Terminal Registration & Shift Routing
- **Actor:** `plant_admin` | **Priority:** Critical | **Status:** Target v2.0 (New)
- **User Story:** As a Plant Manager, I want to register `ZoneTerminal` devices (kiosk display + PA speaker/TTS endpoint) per `Zone` and configure on-shift `quality_engineer` and `maintenance_engineer` email distribution lists.
- **BRD:** `FR-01`, `FR-07`, `FR-08`, `SAFE-04`
- **Acceptance Criteria:**
  - **Given** a registered `Zone`, **When** configuring a `ZoneTerminal` and alert routing policy, **Then** a non-destructive PA test announcement confirms audio/WebSocket connectivity and logs `terminal.configured` in `AuditEvent`.

---

## 4. Epic EP-03: Track A — Continuous Live Stream Monitoring

### US-007 — Live Camera Wall & Zone Stream Monitoring
- **Actor:** `machine_operator`, `quality_engineer`, `plant_admin` | **Priority:** Critical | **Status:** Target v2.0 (New)
- **User Story:** As a Machine Operator or Quality Engineer, I want to view live camera feeds for my authorized zones with real-time Stage 1 bounding-box overlays and stream health badges so I can spot developing anomalies immediately.
- **BRD:** `FR-02`, `NFR-04`
- **Acceptance Criteria:**
  - **Given** active `CameraStream` feeds in the operator's authorized `zone_ids`, **When** opening the Live Camera Wall, **Then** the UI renders live video tiles (`WebRTC`/`HLS`), FPS/latency status, and bounding boxes for flagged frames.
  - **Given** an operator authorized only for `zone-1`, **When** requesting stream metadata or preview for `zone-9`, **Then** the API returns `403 Forbidden`.

### US-008 — Continuous Frame Sampling & Industrial Imaging Edge-Case Gating
- **Actor:** Edge Ingestion Worker (observed by `plant_admin` / `ml_engineer`) | **Priority:** Critical | **Status:** Target v2.0 (New)
- **User Story:** As a Reliability/Vision team, I want the stream sampler to detect glare, motion blur, frame drops, and camera occlusion before running AI inference so corrupted frames do not generate false `CRITICAL_STOP` alarms.
- **BRD:** `FR-02`, `AI-01`, `SAFE-03`
- **Acceptance Criteria:**
  - **Given** a sampled frame exhibiting extreme specular glare or blur above configured threshold, **When** quality gating runs, **Then** the frame is tagged `quality_status="degraded_imaging"`, excluded from defect escalation, and increments a camera health metric; persistent degradation raises a maintenance warning.

### US-009 — Automatic RTSP Reconnection Backoff & Stream Outage Visibility
- **Actor:** `plant_admin`, `machine_operator` | **Priority:** High | **Status:** Target v2.0 (New)
- **User Story:** As a Plant Manager, I want camera workers to reconnect automatically with exponential backoff during transient network jitter while alerting operators if a camera goes offline.
- **BRD:** `FR-02`, `SAFE-03`
- **Acceptance Criteria:**
  - **Given** an RTSP camera stream drops mid-shift, **When** reconnection attempts fail, **Then** the worker retries with exponential backoff (`1s..60s`), updates `CameraStream.status="offline"`, displays an explicit offline banner on the Zone HMI, and emits a `stream.offline` audit event.

---

## 5. Epic EP-04: Track B — Manual Image & Video Upload Analysis

### US-010 — Multi-Format High-Resolution Image Upload
- **Actor:** `machine_operator`, `quality_engineer` | **Priority:** Critical | **Status:** Implemented in Baseline v1.0 (upgrade limit to `20 MiB` + Gemini Stage 2)
- **User Story:** As a Machine Operator, I want to upload high-resolution inspection photos (`JPEG`, `PNG`, `WebP`, `BMP` up to `20 MiB`) linked to a machine, batch, and source ID so suspected defects receive instant AI + Gemini evaluation.
- **BRD:** `FR-03`, `FR-06`
- **Acceptance Criteria:**
  - **Given** a valid image `<= 20 MiB` and registered `Machine`, **When** submitted to `POST /api/v1/inspections`, **Then** the backend verifies magic bytes and Pillow integrity, stores the artifact by `SHA-256` in MinIO/S3 (or local storage), returns `201` (or `200` on exact idempotent replay; `409` on conflict), and triggers Stage 1 + Stage 2 analysis.

### US-011 — Recorded Inspection Video Upload & Keyframe Extraction
- **Actor:** `machine_operator`, `quality_engineer` | **Priority:** Critical | **Status:** Target v2.0 (New)
- **User Story:** As a Machine Operator or Quality Engineer, I want to upload recorded videos (`MP4`, `MOV`, `AVI`, `WebM` up to `250 MiB`) of abnormal machine vibration, sparks, or weld runs so the system extracts keyframes and evaluates temporal defect progression.
- **BRD:** `FR-03`, `FR-05`
- **Acceptance Criteria:**
  - **Given** a valid video `<= 250 MiB`, **When** uploaded via `POST /api/v1/inspections/videos`, **Then** `ffprobe` validates container/codec safety, `ffmpeg` extracts keyframes + metadata (`duration_ms`, `fps`), stores the raw video `MediaArtifact` with `SHA-256`, and dispatches an async worker returning `202 Accepted` with a trackable `inspection_id`.
  - **Given** a corrupt file, unsupported codec, or payload `> 250 MiB`, **When** uploaded, **Then** the API rejects it (`413` or `415`/`422`) without writing orphan objects to storage.

---

## 6. Epic EP-05: Two-Stage Vision + Google Gemini Multimodal Reasoning

### US-012 — Structured Gemini Multimodal Diagnostic Analysis (`GEMINI_API_KEY`)
- **Actor:** `quality_engineer`, `machine_operator` | **Priority:** Critical | **Status:** Target v2.0 (New)
- **User Story:** As a Quality Engineer, I want flagged live clips and uploaded images/videos—together with correlated PLC telemetry—to be reasoned over by Google Gemini (`google-genai`) so I receive structured defect categories, severity, bounding boxes/timestamps, and advisory root-cause hypotheses.
- **BRD:** `FR-05`, `AI-02`, `AI-03`, `AI-04`
- **Acceptance Criteria:**
  - **Given** a Stage 1 anomaly trigger or Track B manual upload, **When** the Gemini service invokes `gemini-2.5-flash` via `GEMINI_API_KEY` with `response_schema`, **Then** it persists a `GeminiAnalysis` row containing `category`, `severity` (`INFO`|`WARNING`|`CRITICAL_STOP`), `confidence_bounds`, bounding boxes / video timestamps, `advisory_unconfirmed=true` root-cause hypotheses, and containment steps.
  - **Given** Gemini times out, refuses, or returns malformed JSON, **When** schema validation fails, **Then** the system fails closed to `status="needs_human_review"`, preserves Stage 1 CV results, and logs the failure without suppressing emergency safety visibility.

### US-013 — Cryptographic SHA-256 Evidence Vault Persistence
- **Actor:** `quality_engineer`, `compliance_auditor` | **Priority:** Critical | **Status:** Partial in Baseline v1.0 (image SHA-256 exists; full video/clip/Gemini payload vault in v2.0)
- **User Story:** As a Quality Engineer, I want every captured frame, video clip, annotated overlay, Gemini diagnostic JSON, and sensor snapshot to be hashed and stored immutably so evidence is tamper-evident during ISO/IATF audits.
- **BRD:** `FR-06`, `SEC-06`
- **Acceptance Criteria:**
  - **Given** a completed inspection, **When** persisted in PostgreSQL + MinIO/S3, **Then** each `MediaArtifact` and `GeminiAnalysis` stores its `SHA-256` digest, prompt/schema version, and `AuditEvent` hash-chain link; any storage tampering fails verification on read.

---

## 7. Epic EP-06: Sub-2s Email Dispatch, Zone HMI & TTS Voice Stop Alerts

### US-014 — Alert Deduplication & Cooldown Engine (Anti-Alert-Fatigue)
- **Actor:** Alerting Worker (configured by `plant_admin`) | **Priority:** Critical | **Status:** Target v2.0 (New)
- **User Story:** As a Plant Manager, I want repeated detections of the same defect on the same machine within a cooldown window to be deduplicated for notifications while still recording every inspection event in the database.
- **BRD:** `FR-07`, `NFR-03`
- **Acceptance Criteria:**
  - **Given** a `CRITICAL_STOP` alert was dispatched for `(Machine_ID, hairline_crack)` within `ALERT_COOLDOWN_SECONDS`, **When** a subsequent frame triggers the same category on the same machine within the cooldown window, **Then** the `AlertEvent` is persisted and linked to the active incident, while duplicate email and PA audio bursts are suppressed and logged as `deduplicated`.

### US-015 — Sub-2-Second Automated Incident Email to Quality & Maintenance Engineers
- **Actor:** `quality_engineer`, `maintenance_engineer` | **Priority:** Critical | **Status:** Target v2.0 (New)
- **User Story:** As a Quality or Maintenance Engineer, I want an instant incident email whenever a `CRITICAL_STOP` event occurs on my assigned line so I can inspect visual evidence and sensor context immediately.
- **BRD:** `FR-07`, `NFR-01`
- **Acceptance Criteria:**
  - **Given** a non-deduplicated `CRITICAL_STOP` `AlertEvent`, **When** persisted via the transactional outbox, **Then** a Celery worker dispatches an email (SMTP/SES/Graph) containing `Machine_ID`, `Plant/Line/Zone` path, annotated thumbnail, Gemini advisory summary, and direct deep-link, recording `NotificationDelivery(channel="email", status="sent", latency_ms)` in `< 2.0s` p95.
  - **Given** the SMTP provider returns a transient error, **When** delivery fails, **Then** the worker retries with exponential backoff and updates `NotificationDelivery.status="failed"` with error details without blocking Zone HMI push.

### US-016 — Full-Screen Zone HMI Containment Overlay, TTS Voice Stop Announcement & Operator Ack
- **Actor:** `machine_operator` | **Priority:** Critical | **Status:** Target v2.0 (New)
- **User Story:** As a Machine Operator, I want an unmistakable full-screen red visual alert and loud PA/TTS voice stop announcement naming my exact Zone and Machine ID so I can safely execute the machine stop SOP within seconds.
- **BRD:** `FR-08`, `FR-09`, `SAFE-01`, `SAFE-04`, `NFR-04`
- **Acceptance Criteria:**
  - **Given** an active WebSocket connection `/api/v1/ws/zones/{zone_id}/alerts`, **When** a `CRITICAL_STOP` alert fires for `Machine_ID` in `Zone_ID`, **Then** the Zone HMI Terminal displays a full-screen red containment modal (WCAG AA compliant, visual captions + non-color alert icon) and speaks: *"Critical Alert in Zone [Zone_ID]: Pre-failure crack detected on Machine [Machine_ID]. Stop Machine [Machine_ID] immediately and await Quality inspection."*
  - **Given** the alert overlay is active, **When** the `machine_operator` executes the physical machine stop SOP and clicks `Acknowledge & Confirm Machine Stopped`, **Then** `POST /api/v1/alerts/{id}/acknowledge` records `operator_acknowledged_at`, `machine_stopped_at`, and `AuditEvent`, clearing the PA siren while awaiting `quality_engineer` disposition.
  - **Given** no acknowledgement arrives within `ALERT_ACK_TIMEOUT_SECONDS`, **When** the SLA timer expires, **Then** the alert escalates to the `plant_admin` and shift supervisor.

---

## 8. Epic EP-07: Human Disposition, Telemetry & Root-Cause Investigation

### US-017 — Source-Preserving PLC / SCADA Telemetry Ingestion & Correlation
- **Actor:** `maintenance_engineer`, OT Collector | **Priority:** High | **Status:** Implemented in Baseline v1.0 (TimescaleDB hypertable upgrade in v2.0)
- **User Story:** As a Maintenance Engineer, I want machine telemetry (force, temperature, vibration, weld current) ingested with exact decimal strings, units, and RFC 3339 timestamps so visual inspections correlate accurately without silent rounding or clock distortion.
- **BRD:** `FR-04`
- **Acceptance Criteria:**
  - **Given** a `POST /api/v1/assets/{external_id}/measurements` request, **When** valid decimal (`<=38` digits, `<=18` scale) and timezone-bearing timestamp are provided, **Then** raw strings and UTC timestamps are stored idempotently with `in_order` / `late_arrival` and `unit_status` / `clock_status` metadata.

### US-018 — Operator Local Context Association & Retraction
- **Actor:** `machine_operator`, `quality_engineer` | **Priority:** Medium | **Status:** Implemented in Baseline v1.0
- **User Story:** As a Machine Operator, I want to link or retract nearby process readings to an inspection with a documented rationale so engineers have full workstation context during triage.
- **BRD:** `FR-04`, `FR-10`
- **Acceptance Criteria:**
  - **Given** an inspection and same-asset measurement, **When** linking or retracting with a `>= 5`-character rationale, **Then** an immutable association/retraction audit record is persisted (`409` on conflicting reuse).

### US-019 — Quality Engineer Disposition & Alert Closure
- **Actor:** `quality_engineer` | **Priority:** Critical | **Status:** Partial in Baseline v1.0 (4 review dispositions exist; alert resolution & machine restart release gate added in v2.0)
- **User Story:** As a Quality Engineer, I want to inspect annotated video/frames, Gemini citations, and telemetry, record a final human disposition (`confirmed_defect`, `false_positive`, `inconclusive`, `escalation_requested`), and resolve open `CRITICAL_STOP` alerts.
- **BRD:** `FR-10`, `BR-04`
- **Acceptance Criteria:**
  - **Given** an open `CRITICAL_STOP` alert, **When** a `quality_engineer` submits `POST /api/v1/alerts/{id}/resolve` with disposition and rationale, **Then** `AlertEvent` transitions to `resolved`, `Review` is appended, and an `AuditEvent` records SLA duration.
  - **Given** a `machine_operator` or `platform_super_admin`, **When** attempting to resolve a quality alert or disposition an inspection, **Then** the API returns `403 Forbidden`.

### US-020 — Explainable Root-Cause Investigation Packet & Maintenance Logging
- **Actor:** `quality_engineer`, `maintenance_engineer` | **Priority:** High | **Status:** Partial in Baseline v1.0 (`InvestigationPacket` + `MaintenanceRecord` exist; Gemini & video citations added in v2.0)
- **User Story:** As a Quality or Maintenance Engineer, I want to generate a consolidated Root-Cause Investigation Packet combining Stage 1 heatmaps, Gemini visual/temporal citations, +/-60-minute sensor drift, and 24-hour maintenance history, and log corrective maintenance events.
- **BRD:** `FR-11`, `AI-03`
- **Acceptance Criteria:**
  - **Given** an inspection ID, **When** generating an `InvestigationPacket`, **Then** every candidate factor carries its source ID, timestamp, and `advisory_unconfirmed=true` badge, and maintenance actions (`calibration`, `tool_change`, `repair`) record idempotently against the `Machine`.

---

## 9. Epic EP-08: Quality Memory, Dataset Provenance & Model SoD Governance

### US-021 — Quality Memory Curation & Dual-Reviewer Adjudication
- **Actor:** `quality_engineer`, `ml_engineer` | **Priority:** High | **Status:** Implemented in Baseline v1.0 (upgraded for video clips & Gemini prompt feedback in v2.0)
- **User Story:** As an ML or Quality Engineer, I want confirmed defect and false-positive frames/clips to enter an immutable Quality Memory ledger requiring adjudication before dataset promotion.
- **BRD:** `FR-11`, `AI-05`
- **Acceptance Criteria:**
  - **Given** a human `Review`, **When** curated into `QualityMemoryEntry` and adjudicated by a `quality_engineer`, **Then** approved entries link to a `DatasetVersion` without ever modifying active model weights automatically.

### US-022 — Rights-Cleared Dataset Versioning & Cross-Split Leakage Guard
- **Actor:** `ml_engineer` | **Priority:** High | **Status:** Implemented in Baseline v1.0 (CLI + DB `DatasetVersion`; video clip manifests added in v2.0)
- **User Story:** As an ML Engineer, I want to register dataset versions with source license, rights clearance, and `SHA-256` / perceptual `dhash` duplicate checks across train/test splits so evaluation benchmarks remain legally cleared and leakage-free.
- **BRD:** `FR-11`, `AI-01`, `ADR-0003`
- **Acceptance Criteria:**
  - **Given** a dataset containing an unreviewed license or duplicate frame across `train` and `test` splits, **When** validated, **Then** registration fails with an explicit provenance or leakage error (`422`).

### US-023 — Model Evaluation & Segregation-of-Duties (SoD) Promotion Gate
- **Actor:** `ml_engineer` (submitter), `quality_engineer` (approver) | **Priority:** Critical | **Status:** Implemented in Baseline v1.0 (align roles to `ml_engineer` & `quality_engineer` in v2.0)
- **User Story:** As an ML Engineer, I want to evaluate candidate vision models and Gemini prompt versions on held-out datasets and submit an approval request that only a separate `quality_engineer` can approve for production.
- **BRD:** `FR-11`, `SEC-03`, `AI-01`
- **Acceptance Criteria:**
  - **Given** a `ModelVersion` submitted by `ml_engineer` User A, **When** User A attempts to call `POST /api/v1/approvals/{id}/decide`, **Then** the backend rejects self-approval with `403`/`409`.
  - **Given** a `quality_engineer` User B reviews the evaluation metrics and approves the SHA-256-bound `ApprovalRequest`, **Then** the `ModelVersion` promotes to `production` and emits an `AuditEvent`.

---

## 10. Epic EP-09: Fingerprints, Forecasts, Adaptive Plans & What-If Simulation

### US-024 — Visual + Process Fingerprint Management
- **Actor:** `quality_engineer` | **Priority:** Medium | **Status:** Partial in Baseline v1.0 (telemetry envelope exists; joint live visual embedding baseline added in v2.0)
- **User Story:** As a Quality Engineer, I want versioned Visual Process Fingerprints per machine and product revision so subtle joint visual/sensor shifts trigger early `WARNING` alerts.
- **BRD:** `FR-11`
- **Acceptance Criteria:**
  - **Given** baseline frames and telemetry for a `Machine`, **When** a `ProcessFingerprint` is computed and approved, **Then** it stores an immutable `SHA-256` digest and evaluates new runs against its operating envelope.

### US-025 — Quality Degradation Forecast & Adaptive Inspection Plans
- **Actor:** `quality_engineer`, `maintenance_engineer` | **Priority:** Medium | **Status:** Implemented in Baseline v1.0 (enhanced with live video wear trends in v2.0)
- **User Story:** As a Quality or Maintenance Engineer, I want rolling batch degradation forecasts (with sparse-data suppression `< 5` samples) and adaptive sampling rate proposals that never drop below the mandatory control-plan floor (`>= 0.10`).
- **BRD:** `FR-11`, `SAFE-01`
- **Acceptance Criteria:**
  - **Given** `< 5` recent observations, **When** requesting a `QualityForecast`, **Then** the API explicitly returns `insufficient_data` rather than fabricating a trend.
  - **Given** an `AdaptiveInspectionPlan` proposal, **When** evaluated or approved by a `quality_engineer`, **Then** recommended sampling frequency is strictly `>= mandatory_floor` (`422` if violated).

### US-026 — What-If Production Parameter Simulator
- **Actor:** `maintenance_engineer`, `quality_engineer` | **Priority:** Low | **Status:** Implemented in Baseline v1.0
- **User Story:** As a Maintenance Engineer, I want to simulate hypothetical machine parameter changes (e.g., spindle speed or weld current) against observed historical envelopes before touching physical PLC setpoints.
- **BRD:** `FR-11`
- **Acceptance Criteria:**
  - **Given** candidate parameters outside observed historical bounds, **When** submitting `POST /api/v1/intelligence/simulations`, **Then** the API returns `422 Unprocessable Entity` rejecting out-of-distribution extrapolation.

---

## 11. Epic EP-10: Compliance Audit Ledger, Evidence Chain & Recovery

### US-027 — Read-Only ISO / IATF Audit Verification & SLA Exports
- **Actor:** `compliance_auditor` | **Priority:** High | **Status:** Partial in Baseline v1.0 (`audit-events` & `reports/inspections` exist; SHA-256 chain verification & alert SLA export added in v2.0)
- **User Story:** As an ISO/IATF Compliance Auditor, I want read-only access to the append-only `AuditEvent` chain, SHA-256 evidence integrity reports, alert acknowledgement SLAs, and model lineage exports.
- **BRD:** `FR-12`, `SEC-03`, `SEC-06`
- **Acceptance Criteria:**
  - **Given** a `compliance_auditor` JWT, **When** querying `/api/v1/audit-events`, `/api/v1/alerts/sla-report`, or `/api/v1/audit-events/verify-chain`, **Then** full tenant-scoped compliance data exports cleanly; **When** attempting any `POST`/`PUT`/`DELETE` mutation, **Then** the API returns `403 Forbidden`.

### US-028 — Production Disaster Recovery & Local Backup Verification
- **Actor:** `platform_super_admin` | **Priority:** Medium | **Status:** Partial in Baseline v1.0 (SQLite `backup.py` CLI exists; PostgreSQL PITR + MinIO/S3 replication added in v2.0)
- **User Story:** As an Enterprise IT/OT Architect, I want verified backup/restore procedures for both Local Developer Mode (`backup-local` CLI) and Enterprise Production Mode (PostgreSQL PITR + MinIO/S3 object versioning).
- **BRD:** `NFR-08`
- **Acceptance Criteria:**
  - **Given** a local SQLite workspace, **When** running `forgesight backup-local` and `verify-local-backup`, **Then** an atomic snapshot and SHA-256 manifest pass `PRAGMA integrity_check`; in Production Mode, PITR restore drills restore consistent DB and S3 evidence digests.
