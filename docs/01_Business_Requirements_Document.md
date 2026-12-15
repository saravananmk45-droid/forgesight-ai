# ForgeSight AI — Business Requirements Document (BRD)

| Document Control | Value |
|---|---|
| Document ID | FS-DOC-01 |
| Version | 2.0 (Production Requirement Baseline; Baseline v1.0 Explicit) |
| Status | Production Target Specification (Audited & Reconciled Against Repository) |
| Date | 2026-12-15 |
| Keycloak Realm | `forgesight-prod` (7 Canonical Roles) |
| Companion Specs | `FS-DOC-02` (User Stories), `FS-DOC-03` (Frontend), `FS-DOC-04` (Backend), `FS-DOC-05` (Tech Stack & Architecture) |

---

## 1. Executive Summary & Manufacturing Domain Vision

**ForgeSight AI** is an **Enterprise Industrial Visual & Process Quality Intelligence and Predictive Breakdown Prevention Platform**. Unlike passive, post-mortem defect dashboards that only surface scrap counts after a shift ends, ForgeSight AI actively monitors running production equipment across discrete and continuous manufacturing stages and analyzes both live camera streams and manually uploaded media to prevent catastrophic machine breakdowns and batch defects before they escalate.

### 1.1 Target Industrial Manufacturing Stages
ForgeSight AI is engineered for high-value, failure-sensitive manufacturing operations where micro-defects or process drift precede costly downtime or recalls:
- **Stamping & Forming:** Die hairline cracks, sheet tearing, burrs, slug pulls, abnormal press tonnage spikes, and cushion pressure decay.
- **Body-in-White (BiW) Welding:** Weld porosity, burn-through, spatter bursts, abnormal arc/spark signatures, and electrode tip wear or misalignment.
- **CNC Machining & Milling:** Tool chipping, spindle thermal discoloration, chatter marks, coolant starvation, and vibration/current drift.
- **Paint & Surface Coating:** Orange peel, runs/sags, pinholes, contamination inclusions, and booth humidity/temperature drift.
- **Mechanical Assembly & Fastening:** Missing fasteners, cross-threaded bolts, gasket/seal pinch, connector unseatedness, and torque/angle envelope violations.
- **End-of-Line (EOL) Inspection:** Final cosmetic, dimensional-proxy, and functional surface verification prior to pack-out.

> **Core Safety Principle (ADR-0002 / ISO 13849-1 / IEC 61508):** Detecting a visual or statistical anomaly does not prove root cause or replace certified safety hardware. ForgeSight AI delivers sub-2-second advisory alerts, automated engineer emails, and Zone HMI/TTS voice stop instructions, while **physical machine hard-stop relay trips remain strictly gated by authorized human operator execution or independently certified safety interlocks**.

---

## 2. Authoritative Repository Status Matrix (Baseline v1.0 vs. Target v2.0)

This matrix resolves all prior contradictory documentation claims (such as legacy claims that "Stages 0–8 / 32 tables are 100% completed" or that ForgeSight is "local-laptop-only with zero external AI APIs"). **Baseline v1.0** reflects verified checked-in code in `backend/` and `frontend/`; **Target v2.0** defines the complete production requirement baseline specified across `FS-DOC-01` through `FS-DOC-05`.

| Capability Domain | Verified Baseline v1.0 (Checked-In Code) | Production Target v2.0 (Required Specification) |
|---|---|---|
| **Scope & Runtime** | Local SQLite/filesystem + reference Docker Compose (`postgres:16-alpine`); legacy docs claimed "local-laptop-only / deployment out of scope". | **Dual-Environment Parity:** Local Developer Mode (SQLite + local storage + mock/local adapters) AND Enterprise Production Mode (PostgreSQL 16 + TimescaleDB, MinIO/S3, Redis, Celery/Dramatiq). |
| **API & Persistence** | FastAPI `/api/v1` modularized across 7 routers (`auth`, `assets`, `measurements`, `inspections`, `governance`, `workflows`, `intelligence`); 33 ORM classes in `models.py`; 9 Alembic migrations (`f3b1d8c4a2e0` head). | Expanded schema adding `Plant`, `ProductionLine`, `Zone`, `CameraStream`, `ZoneTerminal`, `MediaArtifact`, `GeminiAnalysis`, `AlertEvent`, `NotificationDelivery`, plus TimescaleDB hypertables and SHA-256 audit hash chaining. |
| **Identity & RBAC** | Mixed auth modes (`local`, `hybrid`, `keycloak` with custom Email OTP SPI); `rbac.py` defines **8 legacy roles**; `routers/auth.py:138` hardcodes `actor="local-operator"` on `APP_API_KEY` login. | **Keycloak 26+ OIDC/OAuth2 (`forgesight-prod`)** Authorization Code + PKCE with exact **7-role RBAC model**, `tenant_id` / `plant_id` / `zone_ids` JWT claims, zero `local-operator` fallback, and strict SoD gates. |
| **Multimodal Ingestion** | Manual single-image upload (`POST /inspections`, <=10 MiB); fixed-view CPU Pillow/NumPy models (`fixed-view-mad-v1`, `patch-stat-cpu-v2`). Zero video, zero RTSP, zero Gemini API. | **Dual Multimodal Pipeline:** Track A continuous RTSP/ONVIF/WebRTC live camera sampling + Track B multi-format Image (`<=20 MiB`) & Video (`<=250 MiB`) uploads feeding Stage 1 ONNX Vision + Stage 2 **Google Gemini Multimodal API** (`google-genai`, `GEMINI_API_KEY`). |
| **Alerting & Containment** | Basic DB `Notification` polling table; zero WebSocket push, zero Redis cooldown, zero automated Zone PA/TTS stop broadcast, zero automated `CRITICAL_STOP` incident emails. | **Sub-2-Second Multi-Channel Dispatch:** Redis cooldown/deduplication + Celery outbox workers -> automated incident email (SMTP/SES/Graph) + WebSocket/MQTT Zone HMI red containment overlay + automated TTS/PA voice stop announcement. |
| **Frontend SPA** | Monolithic `frontend/src/App.tsx` (1,218 lines) with manual `window.location.pathname` routing and custom `fetch` wrapper; no live camera wall, video scrubber, Gemini drawer, or TTS overlay. | Modular React 19 + TypeScript + React Router v7 + TanStack Query v5 + `keycloak-js`, featuring Live Camera Wall, Image/Video Timeline Scrubber, Gemini Diagnostic Drawer, Full-Screen Zone Stop Overlay + Web Speech/PA TTS, and Role Consoles. |

---

## 3. Dual Multimodal Intelligence Pipeline & Google Gemini Integration

![Figure 1: Enterprise System Context and ISO 13849 / IEC 61508 Safety Boundary](diagrams/fig1_system_context.svg)

### 3.1 Dual Ingestion Tracks
1. **Track A — Continuous Live Camera Streams:**
   - Connects directly to industrial IP cameras (`RTSP`, `ONVIF`, `WebRTC`) mounted on production machines (`Asset` type `machine`).
   - Edge/worker ingestion samplers built on **FFmpeg + OpenCV** extract bounded keyframes (configurable FPS, e.g., 1–5 fps steady-state or PLC-cycle-triggered burst) and maintain rolling pre/post-event ring buffers (e.g., 5 seconds before/after trigger) for clip creation.
   - **Edge Imaging Resilience:** Handles real-world shop-floor hazards including specular glare, motion blur, frame drops, camera occlusion, network jitter, and exponential-backoff RTSP reconnection (`1s -> 2s -> 4s -> max 60s`) with explicit `stream_degraded` / `stream_offline` health alerts.
2. **Track B — On-Demand Manual Image & Video Uploads:**
   - Enables `machine_operator` and `quality_engineer` users to upload high-resolution images (`JPEG`, `PNG`, `WebP`, `BMP`, up to `20 MiB`) and recorded inspection videos (`MP4`, `MOV`, `AVI`, `WebM`, up to `250 MiB`) of parts, welds, or abnormal machine sound/motion behavior.
   - Videos undergo FFmpeg server-side validation, duration/codec probing, keyframe extraction, and SHA-256 content digesting prior to AI analysis.

### 3.2 Two-Stage Unified Vision + Multimodal LLM Engine
Both Track A anomaly triggers and Track B manual uploads flow through a single deterministic + multimodal reasoning pipeline:
- **Stage 1 — High-Speed Computer Vision Screening (Edge / Worker):**
  - Runs calibrated ONNX Runtime / OpenCV models (e.g., `PatchCore` anomaly localization, `YOLOv8-seg` crack/weld segmentation, or local `patch-stat-cpu-v2` fallback) in `< 100 ms` per frame.
  - Filters steady-state normal frames to prevent unnecessary LLM token cost while escalating candidate anomalies (or all Track B manual uploads) to Stage 2.
- **Stage 2 — Google Gemini Multimodal Reasoning (`google-genai` + `GEMINI_API_KEY`):**
  - Configured via `GEMINI_API_KEY` and `GEMINI_MODEL` (default `gemini-2.5-flash`) using the official `google-genai` Python SDK (`client = genai.Client()`), with a deterministic mock/local adapter for offline CI and air-gapped developer tests.
  - Receives the extracted keyframes or video clip (`client.files.upload` / `types.Part.from_bytes`), bounding-box regions from Stage 1, asset/product metadata, and correlated PLC/SCADA telemetry (`ProcessMeasurement` rows within the configured temporal window).
  - Enforces **Structured JSON Schema Output** (`response_mime_type="application/json"`, `response_schema=GeminiDiagnosticReport`) capturing:
    - `category`: `hairline_crack` | `pre_breakdown_wear` | `weld_porosity` | `thermal_anomaly` | `component_misalignment` | `normal`
    - `severity`: `INFO` | `WARNING` | `CRITICAL_STOP`
    - `confidence_bounds`: calibrated numeric score `[0.0, 1.0]` plus uncertainty band and abstention flag
    - `visual_citations`: normalized bounding boxes `[ymin, xmin, ymax, xmax]` and video timestamps (`MM:SS.mmm`)
    - `advisory_root_cause_hypotheses`: ranked plain-language hypotheses strictly tagged `advisory_unconfirmed=true`
    - `recommended_containment_actions`: ordered shop-floor verification and containment steps for human execution.

---

## 4. Closed-Loop Evidence Vault & Sub-2-Second Multi-Channel Dispatch

When a `CRITICAL_STOP` pre-breakdown crack or severe defect is detected, ForgeSight AI executes a synchronized, auditable intervention loop targeting **< 2.0 seconds** from edge/worker event creation to dispatch acceptance:

1. **Immutable Cryptographic Evidence Vault:**
   - Persists original frames/video clips, annotated overlay frames, Stage 1 prediction metadata, Stage 2 `GeminiAnalysis` JSON (with prompt/schema version), correlated `ProcessMeasurement` snapshots, and `SHA-256` content hashes across PostgreSQL 16 and MinIO/S3 object storage.
2. **Redis Deduplication & Cooldown Gate (Alert Fatigue Prevention):**
   - Applies configurable per-`(machine_id, defect_category)` sliding cooldown windows in Redis (default `ALERT_COOLDOWN_SECONDS=120`) so continuous 30 fps camera chatter never floods emails or repeats PA announcements, while **every** underlying `Inspection` and `AlertEvent` remains durably persisted in PostgreSQL via a transactional outbox.
3. **Automated Email Dispatch (Async Worker):**
   - Celery/Dramatiq worker dispatches high-priority incident emails via `SMTP` / `AWS SES` / `Microsoft Graph API` to the shift-assigned `quality_engineer` and `maintenance_engineer`, embedding Machine ID, full `Plant -> Line -> Zone -> Machine` hierarchy path, annotated snapshot thumbnail, Gemini advisory root-cause summary, and deep-link URL to the Investigation Drawer.
4. **Automated Shop-Floor Zone Visual & Voice Stop Announcement:**
   - FastAPI WebSocket gateway pushes an immediate event to `/api/v1/ws/zones/{zone_id}/alerts` (and optional MQTT edge PA bridge) for the `ZoneTerminal` where the active `machine_operator` is stationed.
   - The Zone HMI Terminal renders a **full-screen accessible red containment overlay** (with non-color icons, flashing high-contrast border, and visual transcript) and triggers an automated **Text-to-Speech (TTS) / PA Audio Announcement** naming the exact zone and machine:
     > *"Critical Alert in Zone [Zone_ID]: Pre-failure crack detected on Machine [Machine_ID]. Stop Machine [Machine_ID] immediately and await Quality inspection."*
5. **Human-in-the-Loop Safety Gate & SLA Ledger:**
   - Physical PLC hard-stop relay actuation remains gated by authorized human operator SOP execution or certified **ISO 13849-1 (PL d/e) / IEC 61508 (SIL 2/3)** hardware safety interlocks.
   - Every milestone timestamp—`detected_at`, `email_sent_at`, `zone_announced_at`, `operator_acknowledged_at`, `machine_stopped_at`, and `engineer_dispositioned_at`—is recorded in the append-only, SHA-256 chained `AuditEvent` ledger.

---

## 5. Enterprise Personas & 7-Role Keycloak RBAC Model (`forgesight-prod`)

All legacy 8-role tables (`factory_admin`, `plant_manager`, `operator`, `ai_ml_engineer`, `auditor`, etc.) and shared `APP_API_KEY` (`actor="local-operator"`) bypasses are deprecated and replaced by the canonical **7-Role Keycloak OIDC/OAuth2 Realm (`forgesight-prod`)**:

| Keycloak Role | Industry Persona | Operational Responsibilities | Enforced RBAC Permissions |
|---|---|---|---|
| `platform_super_admin` | Enterprise IT / OT Architect | Multi-tenant provisioning, Keycloak realm sync, global cluster health, retention policies. | `tenant:*`, `system:config`, `audit:read_all` (No quality disposition or model approval rights) |
| `plant_admin` | Factory / Plant Manager | Registers Plants, Lines, Zones, Machines, RTSP Camera Streams, and Zone PA Terminals; configures shift alert routing. | `asset:write`, `stream:manage`, `terminal:manage`, `user:assign_plant`, `report:read` |
| `quality_engineer` | Quality Engineer / Manager | Configures inspection policies & Visual Process Fingerprints, receives instant defect email alerts, leads root-cause investigations, records final human dispositions, approves model promotions. | `inspection:review`, `alert:resolve`, `investigation:write`, `model:approve`, `adaptive_plan:approve` |
| `machine_operator` | Shop-Floor Machine Operator | Monitors live workstation HMI, receives real-time zone visual/voice stop announcements, executes immediate machine stop SOP, acknowledges alerts, uploads manual photos/videos, links local context. | `stream:view_zone`, `alert:acknowledge`, `inspection:create`, `measurement:associate` |
| `maintenance_engineer` | Reliability / Maintenance Engineer | Receives pre-breakdown equipment alerts, analyzes PLC/sensor drift, logs maintenance & calibration events, runs What-If parameter simulations. | `telemetry:read`, `maintenance:write`, `simulator:run`, `alert:acknowledge` |
| `ml_engineer` | Industrial AI / CV Engineer | Curates rights-cleared datasets from confirmed evidence, trains/validates vision + Gemini prompt pipelines, monitors drift, submits models for SoD approval. | `dataset:write`, `model:train`, `model:submit_approval` (Blocked from self-approving production models) |
| `compliance_auditor` | Internal / ISO / IATF Auditor | Read-only verification of append-only audit logs, SHA-256 evidence chains, alert response SLAs, and model lineage exports. | `audit:read`, `report:export`, `lineage:verify` (Strictly read-only across all modules) |

**Segregation of Duties (SoD) Invariants:**
- `ml_engineer` can never approve their own `ModelVersion` or `ApprovalRequest` (`approver_id != submitter_id`).
- `platform_super_admin` cannot record inspection dispositions or approve AI models.
- `compliance_auditor` has zero mutating endpoints across the entire platform.
- JWT scope claims enforce `tenant_id` (mandatory), `plant_id`, and `zone_ids` filtering on every REST query, WebSocket subscription, and S3 object key.

---

## 6. Six Upgraded ForgeSight Innovation Pillars

| Pillar | Baseline v1.0 State | Production v2.0 Upgrade (Live Video + Gemini Multimodal) |
|---|---|---|
| **1. Visual Process Fingerprint** | Static telemetry envelope + pixel median/MAD (`ProcessFingerprint`). | Continuous joint baseline combining live RTSP visual embeddings + correlated TimescaleDB sensor envelopes per Machine/Product revision. |
| **2. Quality Degradation Forecast** | OLS drift trend with `< 5` sparse guard (`QualityForecast`). | Multi-horizon pre-breakdown trend forecasting fusing Stage 1 anomaly rates, tool-wear progression in video frames, and sensor drift with Wilson/bootstrap bounds. |
| **3. Explainable Root-Cause Investigator** | `InvestigationPacket` pulling +/-60m telemetry & 24h maintenance. | Multimodal `InvestigationPacket` embedding Gemini frame/timestamp citations, Stage 1 heatmaps, telemetry anomalies, and prior maintenance—all hypotheses tagged `advisory_unconfirmed`. |
| **4. Adaptive Inspection Intelligence** | Static sampling plan recommendations (`>= 0.10` floor). | Dynamic camera frame-sampling rate and manual spot-check escalation bounded strictly above mandatory control-plan floors with `quality_engineer` SoD approval. |
| **5. Quality Memory & Learning Loop** | Immutable `Review` + `QualityMemoryEntry` manual curation. | Confirmed video clips, Gemini diagnoses, and human dispositions feed rights-cleared `DatasetVersion` promotion pipelines and Gemini prompt regression suites—zero silent auto-retraining. |
| **6. What-If Production Simulator** | Historical telemetry envelope bounds check (`422` OOD guard). | Interactive parameter sensitivity simulation across correlated PLC envelopes and historical defect rates, rejecting out-of-distribution extrapolations (`422`). |

---

## 7. Complete Production Requirements Catalog

### 7.1 Business Requirements (`BR-*`)
- **BR-01 (Unified Evidence & Context):** Unify live/uploaded visual evidence, PLC/SCADA telemetry, plant asset hierarchy, human dispositions, and immutable audit history under strict tenant isolation.
- **BR-02 (Dual Multimodal Ingestion):** Support both continuous RTSP/ONVIF/WebRTC camera monitoring (Track A) and on-demand image/video uploads (Track B) through a shared Vision + Gemini pipeline.
- **BR-03 (Pre-Breakdown Intervention):** Detect early-stage cracks, wear, thermal/spark anomalies, and misalignment, routing `CRITICAL_STOP` alerts to assigned engineers and exact shop-floor zones in `< 2s`.
- **BR-04 (Human-in-the-Loop Authority):** Preserve accountable human authority over physical machine stops, quality dispositions, and AI model releases.
- **BR-05 (Dual-Environment Parity):** Support both zero-friction Local Developer Mode and enterprise-grade Production Mode via clean adapter interfaces.
- **BR-06 (Compliance & Traceability):** Maintain ISO 9001 / IATF 16949 auditability with cryptographic SHA-256 evidence chains and full SLA response timelines.

### 7.2 Functional Requirements (`FR-*`)
- **FR-01 (Asset, Stream & Terminal Registry):** Register `Tenant -> Plant -> Line -> Zone -> Machine`, `CameraStream` (RTSP/ONVIF/WebRTC URI, FPS, credentials ref), and `ZoneTerminal` (zone mapping, PA/TTS audio endpoint, language).
- **FR-02 (Live Stream Ingestion & Resilience):** Sample live frames via FFmpeg/OpenCV with automatic RTSP exponential-backoff reconnection, glare/blur/drop quality flags, and rolling event clip buffers.
- **FR-03 (Manual Image & Video Upload):** Accept `JPEG`/`PNG`/`WebP`/`BMP` (`<= 20 MiB`) and `MP4`/`MOV`/`AVI`/`WebM` (`<= 250 MiB`) with magic-byte verification, SHA-256 idempotency, and video keyframe extraction.
- **FR-04 (Telemetry Correlation):** Ingest immutable `ProcessMeasurement` rows preserving exact decimal string, unit, timezone-bearing RFC 3339 timestamp, and quality flag; correlate with inspections by asset and time window.
- **FR-05 (Two-Stage Vision + Gemini Reasoning):** Run Stage 1 ONNX/CV screening and Stage 2 Google Gemini Multimodal API (`google-genai` + `GEMINI_API_KEY`) producing schema-validated JSON findings, bounding boxes, timestamps, and advisory hypotheses.
- **FR-06 (Evidence Vault Persistence):** Store original media, annotated frames/clips, `GeminiAnalysis`, and `Prediction` records with SHA-256 digests in PostgreSQL + MinIO/S3.
- **FR-07 (Deduplicated Alerting & Email Dispatch):** Create `AlertEvent` rows, enforce Redis cooldown windows per `(machine_id, category)` without losing persisted alerts, and send async incident emails via SMTP/SES/Graph with `NotificationDelivery` tracking.
- **FR-08 (Zone HMI & TTS Stop Announcement):** Push `CRITICAL_STOP` payloads via WebSocket `/api/v1/ws/zones/{zone_id}/alerts` (and optional MQTT), triggering full-screen red containment UI + automated TTS/PA announcement naming `Zone_ID` and `Machine_ID`.
- **FR-09 (Operator Acknowledgement & Stop SOP):** Capture `operator_acknowledged_at`, `machine_stopped_at`, and shift notes on Zone HMI; escalate unacknowledged `CRITICAL_STOP` alerts after configurable SLA timeout (`ALERT_ACK_TIMEOUT_SECONDS`).
- **FR-10 (Engineer Investigation & Disposition):** Enable `quality_engineer` to review Gemini evidence + telemetry, record human disposition (`confirmed_defect`, `false_positive`, `inconclusive`, `escalation_requested`), and close alerts.
- **FR-11 (Maintenance, Governance & 6 Pillars):** Support `MaintenanceRecord` logging, rights-gated `DatasetVersion`, `ModelVersion` evaluation/SoD approval, `ProcessFingerprint`, `QualityForecast`, `InvestigationPacket`, `AdaptiveInspectionPlan`, `QualityMemoryEntry`, and `SimulationRun`.
- **FR-12 (Compliance Exports & SLA Reporting):** Provide `compliance_auditor` read-only filtered audit queries, SHA-256 verification checks, and CSV/JSON/PDF compliance exports.

### 7.3 Non-Functional Requirements (`NFR-*`)
- **NFR-01 (Sub-2-Second Alert Latency):** Target `p95 <= 2.0 seconds` from edge anomaly trigger creation to email provider acceptance and Zone WebSocket delivery under pilot load (excluding external mail relay transit).
- **NFR-02 (Multi-Tenant & Zone Isolation):** Enforce `tenant_id` (and `plant_id`/`zone_ids` where scoped) on every SQL query, WebSocket room, MinIO/S3 prefix, and export.
- **NFR-03 (Reliability & Outbox Durability):** Use transactional outbox + Celery/Dramatiq idempotent retries with dead-letter queues so Redis or SMTP hiccups never drop critical alerts.
- **NFR-04 (Accessibility — WCAG 2.1 AA):** Operator and engineering UIs must pass automated `axe-core` WCAG 2.1 A/AA checks, keyboard navigation, and provide high-contrast visual captions matching all TTS audio announcements for noisy shop floors.
- **NFR-05 (Scalability & Storage Lifecycle):** TimescaleDB time-partitioned telemetry, configurable MinIO/S3 object retention/lifecycle policies, and horizontal stateless FastAPI + worker scaling.
- **NFR-06 (Observability):** Structured JSON logging (never logging secrets or `GEMINI_API_KEY`), OpenTelemetry traces, and Prometheus metrics for stream FPS, Gemini latency/error rate, Redis cooldown hits, and alert SLAs.
- **NFR-07 (Data Privacy & Retention):** Mask/blur non-machinery human bystanders at edge where configured; enforce tenant retention policies.
- **NFR-08 (Backup & Recovery):** Automated PostgreSQL point-in-time recovery (PITR) + S3 versioning in production; verified SQLite + storage archive backup/restore in local dev mode.

### 7.4 AI & Multimodal LLM Requirements (`AI-*`)
- **AI-01 (Calibrated Metrics & Provenance):** All Stage 1 CV models report per-class precision/recall, PR-AUC, F1, 95% Wilson confidence intervals, and runtime latency on held-out, duplicate-checked splits.
- **AI-02 (Full Inference Lineage):** Every `Prediction` and `GeminiAnalysis` records `media_sha256`, `model_version`, `gemini_model_id`, `prompt_version`, `schema_version`, and inference latency.
- **AI-03 (Epistemic Honesty):** Gemini outputs must never fabricate causality or certainty; hypotheses and containment actions are strictly flagged `advisory_unconfirmed` and distinguish visual observations from unverified telemetry correlations.
- **AI-04 (Fail-Closed Schema Enforcement):** Gemini responses are validated against a strict Pydantic JSON schema; API timeouts, rate limits, safety refusals, or malformed JSON automatically fall back to `status="needs_human_review"` without blocking Stage 1 alerts.
- **AI-05 (No Silent Auto-Retraining):** Human dispositions update `QualityMemoryEntry` only; model retraining and prompt updates require curated `DatasetVersion` + `ml_engineer` evaluation + `quality_engineer` SoD approval.
- **AI-06 (Test Determinism):** Offline unit/integration tests use a deterministic mock Gemini adapter verifying schema parsing, failure fallbacks, and evidence persistence without external API calls.

### 7.5 Security & Keycloak IAM Requirements (`SEC-*`)
- **SEC-01 (Keycloak OIDC/OAuth2 PKCE):** Production browser authentication uses Keycloak 26+ (`forgesight-prod` realm) Authorization Code + PKCE; backend validates JWT signature (cached/rotatable JWKS `RS256`/`ES256`), `iss`, `aud`, `exp`, `nbf`, and `RevokedSession`.
- **SEC-02 (7-Role Least Privilege):** Enforce exact 7 roles and granular permissions server-side on every endpoint and WebSocket handshake; remove legacy `actor="local-operator"` bypass.
- **SEC-03 (Segregation of Duties):** Enforce dual-party approval constraints (`ml_engineer` cannot self-approve; `platform_super_admin` cannot disposition; `compliance_auditor` is strictly read-only).
- **SEC-04 (Secrets Management):** `GEMINI_API_KEY`, `KEYCLOAK_CLIENT_SECRET`, `SMTP_PASSWORD`, `S3_SECRET_KEY`, and DB credentials must load from environment/secret managers, never committed to Git or logged.
- **SEC-05 (Upload & Path Safety):** Validate file size, MIME magic bytes, video codec safety (`ffprobe`), and use UUID-based S3 keys / contained filesystem paths.
- **SEC-06 (Append-Only Audit Chain):** Every auth, asset, stream, inference, alert, delivery, acknowledgement, disposition, and governance event writes an immutable `AuditEvent` linked by SHA-256 hash chaining.

### 7.6 Industrial Safety Requirements (`SAFE-*`)
- **SAFE-01 (Zero Autonomous PLC Writes):** ForgeSight AI must never write to PLC stop relays, safety buses, or machine-control parameters (`ADR-0002`).
- **SAFE-02 (Certified Hardware Interlocks):** Physical emergency stop circuits must remain governed by independently certified ISO 13849-1 / IEC 61508 safety PLCs/relays.
- **SAFE-03 (Fail-Visible Degradation):** Stream disconnection, Gemini outage, WebSocket drop, or email delivery failure must trigger visible operator/admin health warnings and never suppress existing plant safeguards.
- **SAFE-04 (Commissioning Gate):** Automated Zone PA/TTS stop announcements require site hazard review, verified `Zone_ID <-> Machine_ID` mapping, and documented fallback SOPs prior to live shop-floor enablement.

---

## 8. KPIs, SLAs & Audit Contradiction Resolution Summary

### 8.1 Production KPIs & Acceptance Gates
- **Alert Dispatch Latency:** `p95 <= 2.0s` (edge trigger to email enqueue + Zone WebSocket receipt).
- **Operator Acknowledgement SLA:** Measurable per-plant target (e.g., `<= 30s` for `CRITICAL_STOP` alerts before supervisory escalation).
- **Duplicate Alert Suppression Ratio:** Reduction in redundant operator notifications via Redis cooldown while retaining 100% persisted `AlertEvent` auditability.
- **Evidence Integrity:** 100% SHA-256 verification pass rate across PostgreSQL + MinIO/S3 artifacts.
- **Vision & Gemini Reliability:** Per-class recall/FNR, false-alert rate, and Gemini schema-valid response rate (`>= 99.5%` with 100% fail-closed fallback on error).

### 8.2 Repository Audit & Contradiction Resolution Summary
| Contradiction Identified in Audit | Authoritative Resolution in v2.0 Specification |
|---|---|
| Legacy docs claimed "Stages 0–8 / 32 tables 100% complete" while live streams, video, Gemini, Redis, and Zone alerts did not exist. | Section 2 Status Matrix explicitly separates verified Baseline v1.0 code from Production Target v2.0 requirements. |
| Legacy docs mandated "local-laptop-only / 8 GB RAM / zero external AI API / deployment out of scope". | Replaced with Dual-Environment Parity (Local Developer Mode + Enterprise Production Mode) integrating Google Gemini via `GEMINI_API_KEY`. |
| Codebase (`rbac.py`, `realm-forgesight-local.json`) used 8 inconsistent roles; `auth.py:138` hardcoded `actor="local-operator"`. | Standardized across all docs/contracts on the **7-Role Keycloak `forgesight-prod` RBAC model** and mandated elimination of `local-operator` attribution. |
| `ADR-0002` only covered manual batch uploads without real-time alerting. | Updated `ADR-0002` and `SAFE-01..04` to cover sub-2s email + Zone HMI/TTS stop announcements while maintaining zero autonomous PLC writes. |
| `.gitignore` blocked `docs` and `.env.example`; `render_docs.py` pointed to missing files and printed "Local Development Only" on PDF covers. | Removed `docs` and `.env.example` blocks from `.gitignore`; synchronized 5 canonical specs + `render_docs.py` + `.env.example`. |
