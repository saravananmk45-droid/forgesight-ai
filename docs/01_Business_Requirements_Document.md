# ForgeSight AI — Business Requirements Document (BRD)

| Document Control | Value |
|---|---|
| Document ID | FS-DOC-01 |
| Version | 2.0 (Local End-to-End Target; Baseline v1.0 Explicit) |
| Status | Exhaustive Engineering Requirement Baseline (Cloud Deployment Out of Scope) |
| Date | 2026-12-15 |
| Keycloak Realm | `forgesight-prod` (7 Canonical Roles, Local Docker / Native Keycloak 26+) |
| Companion Specs | `FS-DOC-02` (User Stories), `FS-DOC-03` (Frontend), `FS-DOC-04` (Backend), `FS-DOC-05` (Tech Stack & Local Architecture) |

---

## 1. Executive Summary, Scope Boundary & Industry Importance

**ForgeSight AI** is an **Industrial Visual & Process Quality Intelligence and Predictive Breakdown Prevention Platform** engineered to run **100% end-to-end on a local developer workstation or local Docker Compose host**. Unlike passive post-mortem quality dashboards that report scrap after a shift ends, ForgeSight AI monitors active production machinery in real time, correlates visual frames and uploaded inspection videos with PLC/SCADA telemetry, performs structured multimodal reasoning via **Google Gemini (`GEMINI_API_KEY` via `google-genai`)**, preserves SHA-256 cryptographic evidence locally, and executes sub-2-second emergency containment alerts via local SMTP/Mailpit email and WebSocket Zone HMI + Web Speech TTS voice stop announcements.

### 1.1 Explicit Environment Scope Policy
- **In Scope (100% Local End-to-End Working Execution):** Every platform capability—Keycloak 26+ 7-role OIDC SSO (`forgesight-prod`), PostgreSQL 16 (and SQLite dev parity), local `./storage` SHA-256 media vault, Redis cooldown & worker queue, Mailpit/SMTP email dispatch, FFmpeg/OpenCV RTSP/USB-webcam/looped-MP4 stream ingestion, manual image/video uploads, ONNX/CPU Stage 1 vision screening, Stage 2 Google Gemini Multimodal API reasoning (`GEMINI_API_KEY`), WebSocket `/api/v1/ws/zones/{zone_id}/alerts`, and React 19 + Web Speech API TTS Zone HMI—must execute end-to-end on a local developer machine without external cloud dependencies (other than the configured `GEMINI_API_KEY` call, which also provides an offline deterministic mock adapter for air-gapped tests).
- **Explicitly Out of Scope:** Cloud infrastructure provisioning (AWS/GCP/Azure, Kubernetes, AWS SES, S3 cloud buckets, Microsoft Graph API, external CI/CD deployment pipelines), autonomous PLC hard-stop relay writes without human confirmation or certified hardware interlocks, and silent auto-retraining of production AI models.

### 1.2 Why ForgeSight AI Is Critical Across Manufacturing Stages
In high-throughput discrete and continuous manufacturing, surface micro-cracks, tool chipping, thermal discoloration, weld porosity, and seal misalignment precede catastrophic machine seizures, die fractures, or full-lot recalls by seconds or minutes:

| Manufacturing Stage | Primary Failure & Defect Mechanisms | Correlated Process Telemetry | Preventable Operational Loss |
|---|---|---|---|
| **Stamping & Forming** | Die hairline cracks, slug pulls, sheet necking/tearing, burr formation | Press tonnage (`kN`), cushion pressure (`bar`), ram stroke speed (`mm/s`) | Catastrophic die fracture, multi-day press outage, whole-coil scrap |
| **Body-in-White (BiW) Welding** | Weld porosity, burn-through, abnormal spatter/spark plumes, electrode tip wear | Weld current (`kA`), voltage (`V`), squeeze force (`N`), cycle time (`ms`) | Structural chassis non-conformity, robotic cell unplanned stop |
| **CNC Machining & Milling** | Carbide insert micro-chipping, chatter marks, spindle thermal discoloration | Spindle current (`A`), vibration RMS (`mm/s`), coolant flow (`L/min`), bearing temp (`°C`) | Spindle bearing seizure, broken tool embedded in casting |
| **Paint & Surface Coating** | Orange peel, runs/sags, pinholes, particulate inclusions | Booth humidity (`%RH`), air temp (`°C`), atomizer pressure (`bar`) | Rework stripping cost, downstream assembly bottlenecks |
| **Assembly & Fastening** | Missing/cross-threaded fasteners, pinched O-rings/seals, unseated connectors | Nutrunner torque (`N·m`), angle (`deg`), press-fit displacement (`mm`) | Field warranty leakage, safety-critical fluid/electrical failure |
| **End-of-Line (EOL) Inspection** | Final surface scratches, dimensional proxy gaps, missing labels/clips | Test bench leak rate (`sccm`), electrical continuity (`mOhm`) | Customer line-stoppage penalties and recalls |

> **Core Industrial Safety Principle (ADR-0002 / ISO 13849-1 / IEC 61508):** Probabilistic vision and multimodal LLM models are non-deterministic and cannot be certified as Safety-Related Parts of Control Systems (SRP/CS, PL d/e or SIL 2/3). ForgeSight AI delivers advisory alerts, incident emails, and Zone HMI/TTS voice stop instructions, while **physical machine emergency stops remain strictly gated by authorized human operators following shop-floor SOP or independently certified hardware safety interlocks**.

---

## 2. Authoritative Repository Status Matrix (Baseline v1.0 vs. Target v2.0)

This matrix resolves all prior repository contradictions (such as legacy reports claiming *"Stages 0–8 / 32 tables 100% completed"* alongside docs stating *"not implemented"* and `FS-DOC-04` listing 8 models / 15 routes).

| Capability Domain | Verified Baseline v1.0 (Checked-In Code) | Target 100% Local End-to-End Architecture (v2.0) |
|---|---|---|
| **Runtime & Scope** | FastAPI + SQLite/local Postgres Compose; legacy docs claimed "8GB RAM / zero external AI API / deployment out of scope". | Local Docker Compose + native execution: FastAPI, Celery/Dramatiq + Redis, PostgreSQL 16 (or SQLite dev), local `./storage`, local Keycloak 26+, Mailpit SMTP, live `GEMINI_API_KEY`. Cloud deployment remains out of scope. |
| **Backend Modules & Schema** | `api.py` (430 lines) + 7 routers (`auth`, `assets`, `measurements`, `inspections`, `governance`, `workflows`, `intelligence`); `models.py` (33 ORM classes, 9 Alembic revisions up to `f3b1d8c4a2e0`). | Adds `CameraStream`, `ZoneTerminal`, `MediaArtifact`, `GeminiAnalysis`, `AlertEvent`, `NotificationDelivery`, `Zone` asset type, SHA-256 chained `AuditEvent`, and removes `actor="local-operator"` bug (`routers/auth.py:138`). |
| **IAM & RBAC** | `rbac.py` defines **8 legacy roles** (`factory_admin`, `plant_manager`, `operator`, `ai_ml_engineer`, `auditor`, etc.); `realm-forgesight-local.json` uses realm `forgesight` + Email OTP SPI. | **Keycloak 26+ OIDC/OAuth2 (`forgesight-prod`)** Authorization Code + PKCE with exact **7-role RBAC model**, `tenant_id` / `plant_id` / `zone_ids` JWT claims, zero `local-operator` bypass, and strict SoD gates. |
| **Ingestion & AI/VLM** | Single-image upload (`<=10 MiB`), CPU Pillow/NumPy (`fixed-view-mad-v1`, `patch-stat-cpu-v2`). Zero RTSP, zero video uploads, zero Gemini SDK. | **Track 1 Live Streams** (RTSP/ONVIF, USB webcam, looped MP4 simulator) + **Track 2 Manual Uploads** (Images `<=20 MiB`, Videos `<=250 MiB`) -> Stage 1 ONNX/OpenCV screening -> Stage 2 **Google Gemini** (`google-genai`, `GEMINI_API_KEY`). |
| **Alerting & Containment** | DB `Notification` polling table only; zero WebSocket push, zero Redis cooldown, zero SMTP incident email, zero TTS voice announcement. | **Sub-2-Second Loop:** Redis `60s` cooldown + transactional outbox -> Mailpit/SMTP HTML email to Quality & Maintenance Engineers + WebSocket `/api/v1/ws/zones/{zone_id}/alerts` red overlay + Web Speech TTS stop announcement. |
| **Frontend SPA** | Monolithic `App.tsx` (1,218 lines) with manual `window.location.pathname` routing and custom `fetch` wrapper. | Modular React 19 + TypeScript + React Router v7 + TanStack Query v5 + `keycloak-js`: Live Camera Wall, Video Timeline Scrubber, Gemini Drawer, Full-Screen Zone Containment + TTS Modal, Role Consoles. |

---

## 3. Enterprise Personas & 7-Role Keycloak RBAC Model (`forgesight-prod`)

All legacy 8-role definitions and shared `APP_API_KEY` (`actor="local-operator"`) bypasses are retired in favor of the canonical **7-Role Keycloak OIDC/OAuth2 Realm (`forgesight-prod`)**:

| Keycloak Role | Industry Persona | Operational Responsibilities | Enforced RBAC Permissions | Explicit Segregation / Deny Rules |
|---|---|---|---|---|
| `platform_super_admin` | Enterprise IT / OT Architect | Multi-tenant provisioning, Keycloak realm sync, global cluster health, data retention policies. | `tenant:*`, `system:config`, `audit:read_all` | Barred from `inspection:review`, `alert:resolve`, and `model:approve`. |
| `plant_admin` | Factory / Plant Manager | Registers Plants, Lines, Zones, Machines, RTSP/webcam/simulator Camera Streams, and Zone PA Terminals; configures shift alert email routing. | `asset:write`, `stream:manage`, `terminal:manage`, `user:assign_plant`, `report:read` | Scoped to assigned `plant_id`; cannot approve AI models or alter audit logs. |
| `quality_engineer` | Quality Engineer / Manager | Configures inspection policies & Visual Process Fingerprints, receives instant defect emails, leads root-cause investigations, records final human dispositions, approves model promotions. | `inspection:review`, `alert:resolve`, `investigation:write`, `model:approve`, `adaptive_plan:approve` | Cannot train/submit own model promotions; cannot overwrite immutable reviews. |
| `machine_operator` | Shop-Floor Machine Operator | Monitors live workstation HMI, receives real-time zone visual/voice stop announcements, executes machine stop SOP, acknowledges alerts, uploads manual photos/videos, links local telemetry context. | `stream:view_zone`, `alert:acknowledge`, `inspection:create`, `measurement:associate` | Scoped to authorized `zone_ids`; cannot close quality dispositions or approve models. |
| `maintenance_engineer` | Reliability / Maintenance Engineer | Receives pre-breakdown equipment alerts, analyzes PLC/sensor drift, logs machine maintenance & calibration events, runs What-If parameter simulations. | `telemetry:read`, `maintenance:write`, `simulator:run`, `alert:acknowledge` | Cannot record quality disposition or approve AI model promotion. |
| `ml_engineer` | Industrial AI / CV Engineer | Curates rights-cleared datasets from confirmed evidence, trains/validates vision + Gemini prompt pipelines, monitors data/score drift, submits models for SoD approval. | `dataset:write`, `model:train`, `model:submit_approval` | Strictly blocked from self-approving production models (`approver_id != submitter_id`). |
| `compliance_auditor` | Internal / ISO / IATF Auditor | Read-only verification of append-only audit logs, SHA-256 evidence chains, alert-to-stop SLAs, and model lineage exports. | `audit:read`, `report:export`, `lineage:verify` | Strictly read-only across all `POST`/`PUT`/`PATCH`/`DELETE` endpoints (`403`). |

---

## 4. Dual Multimodal Ingestion & Google Gemini Pipeline (`GEMINI_API_KEY`)

![Figure 1: Local End-to-End System Context and ISO 13849 / IEC 61508 Safety Boundary](diagrams/fig1_system_context.svg)

![Figure 2: Dual Multimodal Ingestion and Two-Stage Gemini Reasoning Pipeline](diagrams/fig2_multimodal_pipeline.svg)

### 4.1 Track 1 — Continuous Live Camera Stream Engine
- **Supported Local & Industrial Inputs:**
  1. **RTSP / ONVIF IP Cameras:** `rtsp://user:pass@host:554/stream1` (credentials encrypted at rest, redacted from API responses).
  2. **Local USB / OS Webcam:** `/dev/video0` or Windows DirectShow index (`webcam://0`) for instant local workstation testing.
  3. **Local Looped MP4 Stream Simulator:** `sim://./storage/samples/stamping_crack_loop.mp4` served via FFmpeg/OpenCV ring-buffer playback so every developer can verify continuous defect detection locally without physical factory cameras.
- **Frame Extraction & Ring-Buffer Mechanics:**
  - Configurable steady-state sampling rate (`target_fps`, default `2.0 FPS`, range `0.5–10.0 FPS`) plus motion/frame-difference delta trigger (`mean_abs_diff > motion_threshold`).
  - Maintains an in-memory/local-temp rolling ring buffer of the trailing `10 seconds` of frames so any Stage 1 trigger automatically exports a `5s pre + 5s post` H.264 `.mp4` event clip alongside the raw keyframe.
  - **Edge Imaging Quality Gates (Pre-Inference):**
    - *Specular Glare Gate:* Rejects frames where `> 25%` of pixels exceed luminance `250/255`.
    - *Motion Blur Gate:* Computes Laplacian variance (`var(Laplacian(gray))`); frames below machine-calibrated threshold (default `< 45.0`) are tagged `degraded_imaging`.
    - *Frame Drop & Reconnection:* Exponential backoff on stream disconnect (`1s -> 2s -> 4s -> 8s -> max 60s`), updating `CameraStream.status = "offline"` after 3 consecutive failures and surfacing a visible offline banner on the Zone HMI (`SAFE-03`).

### 4.2 Track 2 — Manual Image & Video Upload Engine
- **Supported Formats & Bounds:**
  - **Images:** `JPEG`, `PNG`, `WebP`, `BMP`, max `20 MiB` (`MAX_IMAGE_BYTES=20971520`), max `20 MP` pixel-bomb limit (`Pillow` decompression check + `ImageOps.exif_transpose()`).
  - **Videos:** `MP4`, `MOV`, `AVI`, `WebM`, max `250 MiB` (`MAX_VIDEO_BYTES=262144000`), max duration `300 seconds`.
- **Server-Side Video Processing Workflow:**
  1. Magic-byte MIME verification + `ffprobe` codec/stream safety check (rejects malformed containers or non-video payloads with `415`/`422`).
  2. Computes `SHA-256` content digest before moving bytes into local `./storage/tenants/{tenant_id}/inspections/{inspection_id}/`.
  3. Dispatches background extraction worker (`POST /api/v1/inspections/videos` returns `202 Accepted`): extracts evenly spaced keyframes (`1 FPS` up to `16` keyframes) plus Stage 1 high-deviation peak frames for Gemini reasoning.

### 4.3 Two-Stage Vision + Google Gemini Multimodal Reasoning (`google-genai`)
1. **Stage 1 — Fast Local CPU Vision Screening (`< 100 ms / frame`):**
   - Executes ONNX Runtime (`PatchCore` / `YOLOv8-seg`) or baseline `patch-stat-cpu-v2` (from `backend/src/forgesight/ml/baseline.py`) computing normalized anomaly score `[0.0, 1.0]` and candidate bounding boxes `[ymin, xmin, ymax, xmax]`.
   - Steady-state live frames scoring below `screening_threshold` (e.g., `< 0.35`) update periodic fingerprint telemetry without incurring Gemini API calls.
   - Any live frame scoring `>= screening_threshold` OR any Track 2 manual upload escalates immediately to Stage 2.
2. **Stage 2 — Google Gemini Multimodal API (`google-genai` + `GEMINI_API_KEY`):**
   - Reads `GEMINI_API_KEY` and `GEMINI_MODEL` (default `gemini-2.5-flash`) from `.env` via Pydantic `SecretStr` (`GEMINI_MODE=live` calls Google AI Studio; `GEMINI_MODE=mock` uses a deterministic local adapter for offline unit/CI tests).
   - Sends: (a) selected keyframes / extracted video clip (`types.Part.from_bytes` or `client.files.upload`), (b) Stage 1 ROI bounding boxes, (c) `Asset` hierarchy & manufacturing stage metadata, and (d) correlated `ProcessMeasurement` readings (`+/- 60 minutes` window).
   - Enforces **Strict Structured JSON Output** (`response_mime_type="application/json"`, `response_schema=GeminiDiagnosticReport`, `temperature=0.1`):
     - `defect_category`: enum `hairline_crack` | `pre_breakdown_wear` | `weld_porosity` | `thermal_anomaly` | `component_misalignment` | `normal`
     - `severity`: enum `INFO` | `WARNING` | `CRITICAL_STOP`
     - `confidence_score`: float `[0.0, 1.0]` + `uncertainty_note`
     - `bounding_boxes`: list of `{label, ymin, xmin, ymax, xmax, frame_index}` (normalized `0..1000`)
     - `video_timestamps`: list of `{start_ms, end_ms, observation}`
     - `visual_evidence_summary`: concise factual description of observed visual features
     - `root_cause_hypotheses`: list of `{hypothesis, supporting_signals, advisory_unconfirmed: true}` (never claiming verified root cause)
     - `recommended_containment_action`: ordered human inspection/stop checklist.
   - **Fail-Closed Error Handling:** API timeout (`> 15s`), rate limit (`429`), safety refusal, or Pydantic validation error catches cleanly, persists `GeminiAnalysis(status="fallback_human_review")`, retains Stage 1 score/bboxes, and flags the inspection for mandatory human review.

---

## 5. Sub-2-Second Emergency Alerting State Machine (Email + Zone TTS Voice)

When `GeminiAnalysis.severity == "CRITICAL_STOP"` (or Stage 1 failsafe triggers when Gemini is unavailable on a high-severity crack), the platform executes the following closed-loop state machine targeting **`p95 <= 2.0 seconds`** from detection commit to local dispatch acceptance:

```text
  [Anomaly Detected]
          |
          v
  Persist Media + GeminiAnalysis + AlertEvent (status="open") + Outbox Row in 1 SQL Transaction
          |
          v
  Redis Cooldown Check: SET forgesight:cooldown:{tenant_id}:{machine_id}:{category} NX EX 60
     |                                                              |
     +-- Hit (Active Cooldown) --> Mark NotificationDelivery="deduplicated"; attach frame to active AlertEvent
     |
     +-- Miss (Fresh Incident) --> Parallel Fan-Out (< 2.0s p95):
            |---> [1] Worker -> Local SMTP / Mailpit HTML Email to Shift QE & Maintenance Eng (status="sent")
            |---> [2] FastAPI WS -> /api/v1/ws/zones/{zone_id}/alerts -> Zone HMI Red Modal + Web Speech TTS
            |
            v
  Operator Executes Physical Stop SOP -> Clicks Ack (records operator_acknowledged_at & machine_stopped_at)
     | (If unacknowledged > ALERT_ACK_TIMEOUT_SECONDS [30s] -> status="escalated", notify plant_admin)
     v
  Quality Engineer Investigates Evidence -> Records Human Disposition -> AlertEvent status="resolved"
```

1. **Automated HTML Email (`SMTP` / Local Mailpit):**
   - Delivered to the shift-assigned `quality_engineer` and `maintenance_engineer` configured on the `Zone`.
   - Embeds `Machine_ID`, `Plant -> Line -> Zone -> Machine` path, inline annotated PNG snapshot (CID attachment), Gemini advisory summary, correlated sensor snapshot, and direct deep-link (`http://localhost:5173/inspections?highlight={inspection_id}`).
   - Tracks `NotificationDelivery.status` (`pending` -> `sent` | `failed` | `retried` with up to 3 exponential retries).
2. **Automated Zone HMI Red Containment Modal & TTS Voice Announcement:**
   - WebSocket server pushes `CRITICAL_STOP_ALERT` to `/api/v1/ws/zones/{zone_id}/alerts`.
   - Active Zone HMI displays a non-dismissible full-screen red overlay (`WCAG AA` contrast, non-color icons, visual text transcript for noisy bays) and invokes `window.speechSynthesis` (Web Speech API TTS) speaking verbatim:
     > *"Critical Alert in Zone [Zone_ID]: Pre-failure crack detected on Machine [Machine_ID]. Stop Machine [Machine_ID] immediately and await Quality inspection."*
3. **Audit SLA Timestamps:** Every milestone (`detected_at`, `email_sent_at`, `zone_announced_at`, `operator_acknowledged_at`, `machine_stopped_at`, `engineer_resolved_at`) is written to the SHA-256 hash-chained `AuditEvent` ledger.

---

## 6. Deep Technical Specification of the Six Upgraded Innovation Pillars

All six pillars preserve strict epistemic boundaries (`backend/src/forgesight/intelligence.py`): correlation never asserts causality, sparse series suppress extrapolation, adaptive plans never violate mandatory floors, and out-of-domain simulations fail cleanly (`422`).

### Pillar 1 — Visual Process Fingerprint (Joint Visual + Sensor Envelope)
- **Purpose:** Establish a versioned baseline of normal machine appearance and process telemetry so subtle joint shifts trigger early warnings before scrap spikes.
- **Inputs & Preconditions:** Minimum `N >= 3` valid `ProcessMeasurement` readings per parameter (homogeneous unit check; mixed units trigger `status="mixed_units"` suppression) + `N >= 10` normal visual embeddings/patch stats from aligned live or uploaded frames.
- **Mathematical Formulation:**
  - *Telemetry Envelope:* Per parameter `p`, compute `median`, `IQR = Q75 - Q25`, `MAD_scaled = 1.4826 * median(|x_i - median|)`, `p05`, `p95`, `min`, `max`. Normalized deviation at runtime: `z_mad(x) = |x - median| / max(MAD_scaled, 1e-6)` and `z_iqr(x) = |x - median| / max(IQR, 1e-3)`.
  - *Visual Baseline:* Mean & covariance / patch-level median & MAD of Stage 1 ONNX embedding vectors (`e in R^d`) across normal baseline frames.
- **Outputs & Governance:** Canonical sorted JSON serialized and signed with `SHA-256` (`fingerprint_digest`); requires `quality_engineer` approval (`status="approved"`) before monitoring live runs.
- **Edge Cases & Acceptance:** `< 3` readings -> `sparse_insufficient_data`; mismatched units -> `mixed_units`; mismatched product/machine scope -> `not_evaluated`.

### Pillar 2 — Quality Degradation Forecast (EWMA / CUSUM & OLS Trend)
- **Purpose:** Surface rising equipment wear or defect trajectories across trailing inspections before a `CRITICAL_STOP` breakdown occurs.
- **Inputs & Preconditions:** Trailing `W <= 100` scored inspections (`normal_pattern_review` or `anomaly_review`) for `(tenant_id, asset_id, product_code)`. Strict **sparse-data gate:** if `N < 5`, return `status="insufficient_data"`, `risk_band="unknown"`, and suppress numerical forecast.
- **Mathematical Formulation:**
  - *OLS Drift & 95% Interval:* Fit `y_hat(x) = slope * x + intercept` via least squares; residual std `s_res = std(y - y_hat, ddof=1)`; projected score at `x_target = N - 1 + horizon`: `clip(slope * x_target + intercept, 0, 1)` with interval `projected +/- 1.96 * max(s_res, 0.02)`.
  - *EWMA & Tabular CUSUM (v2.0 Live Stream Upgrade):* Exponentially Weighted Moving Average `S_t = lambda * y_t + (1 - lambda) * S_{t-1}` (`lambda = 0.2`) and upper one-sided CUSUM `C_t^+ = max(0, C_{t-1}^+ + (y_t - mu_0 - 0.5 * sigma_0))` to detect small persistent shifts (`< 1.5 sigma`) in live camera anomaly scores; defect-rate binomial uncertainty computed via 95% Wilson score interval.
- **Risk Classification Thresholds:** `high` if `projected >= 0.45` or `(slope > 0.01 and upper >= 0.55)` or `C_t^+ > 4.0 * sigma_0`; `elevated` if `projected >= 0.25` or `slope > 0.005`; else `low`.

### Pillar 3 — Explainable Root-Cause Investigator (Multimodal RCA Packet)
- **Purpose:** Assemble a single auditable investigation packet linking visual evidence, Gemini hypotheses, telemetry drift, and maintenance history without asserting unverified causality.
- **Automated Retrieval Window:**
  - Active `ProcessMeasurementAssociation` records (`operator_asserted`),
  - Nearby `ProcessMeasurement` rows within `[insp_time - 60 min, insp_time + 60 min]` (limit `50`),
  - `MaintenanceRecord` rows within `[insp_time - 24 hours, insp_time]`,
  - Latest approved `ProcessFingerprint` envelope, and `GeminiAnalysis` visual/temporal citations.
- **Candidate Factor Ranking:**
  - Telemetry outside nominal IQR (`z_dev = |val - med| / max(iqr, 1e-3) >= 1.5`) yields `strength = min(1.0, z_dev / 4.0)` (`confidence="medium"` if `z_dev >= 2.5`, else `"low"`).
  - Recent maintenance event (`<= 24h`) yields `strength = 0.70`; `suspect`/`invalid`/`late_arrival` telemetry flags yield `strength = 0.40`.
  - Gemini multimodal hypotheses are merged with `advisory_unconfirmed=true` and `epistemic_notice` stating correlation does not establish physical root cause.

### Pillar 4 — Adaptive Inspection Intelligence (Floor-Bounded Cadence)
- **Purpose:** Dynamically recommend increased camera sampling FPS or manual spot-check rates during elevated risk while **never** lowering inspection below mandatory plant control-plan floors.
- **Decision Rules (`effective_floor = max(0.10, mandatory_floor)`):**
  - If `recent_maintenance_24h` OR `anomaly_rate >= 0.15` OR `forecast_risk_band == "high"` OR `window_inspections < 5` -> `recommended_rate = 1.0` (`100%` check).
  - Else if `anomaly_rate > 0.05` -> `recommended_rate = min(1.0, max(effective_floor, 0.5 + anomaly_rate))`.
  - Else -> `recommended_rate = effective_floor`.
- **Governance & Safety:** Output clipped to `[effective_floor, 1.0]`, flagged `requires_human_approval=True`, and takes effect **only** after `quality_engineer` approval (`SAFE-01`).

### Pillar 5 — Quality Memory & Gated Learning Loop
- **Purpose:** Convert immutable human dispositions into curated, leakage-free training/evaluation datasets without silent online model drift.
- **Workflow & Invariants:**
  1. Human `Review` (`confirmed_defect`, `false_positive`, `inconclusive`, `escalation_requested`) appends immutably—never overwriting prior reviews.
  2. `ml_engineer` curates entries into `QualityMemoryEntry`, attaching defect taxonomy and `MediaArtifact` `SHA-256`.
  3. `quality_engineer` adjudicates entries (`adjudicated_status="approved"`) before promotion to a `DatasetVersion` (which enforces `--rights-reviewed` + `perceptual_dhash` cross-split duplicate check).
  4. Retrained candidate `ModelVersion` or updated Gemini prompt requires `quality_engineer` SoD approval (`approver_id != submitter_id`) before production activation (`AI-005`).

### Pillar 6 — What-If Production Simulator (Empirical Bounds Guard)
- **Purpose:** Allow reliability and quality engineers to simulate hypothetical parameter changes against observed historical behavior before touching physical PLC setpoints.
- **Algorithm & Out-of-Domain (OOD) Guard (`422`):**
  - For each proposed parameter `p -> v`: verify `np.isfinite(v)`, single consistent unit, and `N >= 3` valid historical observations.
  - Compute observed `[obs_min, obs_max]`, `obs_med`, `span = max(obs_max - obs_min, 1e-6)`, and `tol = 0.10 * span`.
  - **Strict OOD Rejection:** If `v < obs_min - tol` or `v > obs_max + tol`, reject immediately with `422 Unprocessable Entity` (extrapolation blocked).
  - Compute `normalized_shift = |v - obs_med| / span`, `estimated_score = clip(baseline_score + mean(normalized_shift * 0.25), 0.0, 1.0)`, and empirical interval `[score - spread, score + spread]`. Output is stamped `advisory_only=True` and never writes to PLCs.

---

## 7. Complete Requirements Catalog & Error-Handling Matrix

### 7.1 Functional (`BR-*`, `FR-*`), Non-Functional (`NFR-*`), AI (`AI-*`), Security (`SEC-*`), Safety (`SAFE-*`)

| ID | Category | Normative Requirement Specification | Verification / Acceptance Criterion |
|---|---|---|---|
| `BR-01` | Business | Unify live/uploaded visual evidence, PLC telemetry, plant hierarchy, human decisions, and SHA-256 audit logs locally end-to-end. | Local Docker/native stack executes full inspection-to-disposition loop with zero mock data. |
| `BR-02` | Business | Support continuous Track 1 streams and Track 2 manual uploads through one unified Stage 1 CV + Stage 2 Gemini pipeline. | Both tracks persist `MediaArtifact` + `GeminiAnalysis` under identical evidence schema. |
| `BR-03` | Business | Detect pre-breakdown cracks/wear and dispatch `<2s` email + Zone HMI/TTS stop alerts while preserving human control. | E2E stopwatch test confirms Mailpit + Zone WebSocket receipt `< 2.0s` p95. |
| `FR-01` | Functional | CRUD for `Tenant -> Plant -> Line -> Zone -> Machine`, `CameraStream` (`rtsp`/`webcam`/`mp4_sim`), and `ZoneTerminal`. | `409` on duplicate scoped IDs or deleting parents with active children; secrets redacted on GET. |
| `FR-02` | Functional | Continuous FFmpeg/OpenCV stream sampling (`0.5–10 FPS`), glare/blur quality gating, `10s` ring-buffer clip capture, exponential backoff reconnect. | Simulated disconnect triggers backoff (`1s..60s`) + visible `offline` HMI banner. |
| `FR-03` | Functional | Manual image (`<=20 MiB`) & video (`<=250 MiB`, `<=300s`) upload with magic-byte, pixel-bomb, `ffprobe`, and SHA-256 idempotency checks. | Exact replay returns `200`; conflicting content `409`; oversize `413`; corrupt `415`/`422`. |
| `FR-04` | Functional | Source-preserving `ProcessMeasurement` ingestion (`<=38` digits, `<=18` scale, RFC 3339 TZ) and operator link/retract (`rationale >= 5 chars`). | Exact decimal strings preserved; late arrivals tagged; invalid format returns `422`. |
| `FR-05` | Functional | Two-stage screening: ONNX/CPU Stage 1 + `google-genai` Gemini Stage 2 (`GEMINI_API_KEY`) returning strict JSON schema (or mock adapter in CI). | Schema-valid `GeminiAnalysis` stored; timeout/malformed response falls back to `fallback_human_review`. |
| `FR-06` | Functional | Redis `60s` cooldown per `(machine_id, category)` suppressing notification storms while appending frames to active `AlertEvent`. | 10 consecutive anomaly frames in 10s produce 1 email + 1 PA burst and 10 linked evidence frames. |
| `FR-07` | Functional | Async Celery/Dramatiq worker sends HTML incident email via local SMTP/Mailpit with `NotificationDelivery` tracking (`pending`->`sent`/`failed`). | Mailpit API confirms email delivery with snapshot + deep-link; SMTP failure retries 3x. |
| `FR-08` | Functional | WebSocket `/api/v1/ws/zones/{zone_id}/alerts` triggers full-screen red containment overlay + Web Speech TTS stop announcement naming `Zone_ID` & `Machine_ID`. | Playwright + mock `speechSynthesis` verifies exact spoken string & operator ack persistence. |
| `FR-09` | Functional | Closed-loop operator ack (`operator_acknowledged_at`, `machine_stopped_at`), `30s` unack escalation, and `quality_engineer` disposition closure. | Unacknowledged alert after `30s` transitions to `escalated`; QE resolve closes loop. |
| `FR-10` | Functional | Full support for all 6 upgraded Innovation Pillars, `DatasetVersion`, `ModelVersion`, `ApprovalRequest`, and `compliance_auditor` exports. | Automated unit/integration tests verify math formulas, `<5` suppression, `>=0.10` floor, `422` OOD, and SoD. |
| `NFR-01` | Performance | Target `p95 <= 2.0s` from anomaly commit to Mailpit SMTP acceptance + Zone WebSocket delivery; Stage 1 screening `< 100 ms / frame` on CPU. | Local benchmark suite logs p50/p95/p99 latencies without exceeding thresholds. |
| `NFR-02` | Isolation | Strict `tenant_id`, `plant_id`, and `zone_ids` isolation across SQL queries, WebSocket rooms, `./storage` paths, and exports. | Cross-tenant/cross-zone integration tests return `403`/`404` and zero data leakage. |
| `NFR-03` | Durability | Transactional outbox ensures Redis or SMTP outages never lose persisted `AlertEvent` rows; Redis outage falls back to SQL cooldown lookup. | Chaos test killing Redis still persists `AlertEvent` and delivers alert via SQL fallback. |
| `NFR-04` | Accessibility | WCAG 2.1 Level AA across desktop (`1440px`) and mobile (`390px`), keyboard traps, non-color indicators, and visual captions for TTS. | `axe-core` Playwright scan reports `0` critical/serious violations across all routes. |
| `AI-01`–`06` | AI Governance | Calibrated metrics + Wilson CIs; full `media_sha256` & `prompt_version` lineage; `advisory_unconfirmed=true`; fail-closed JSON; zero silent retraining; deterministic CI mock. | `pytest` AI test suite verifies schema validation, fallback, and SoD gates. |
| `SEC-01`–`06` | Security | Keycloak 26+ OIDC PKCE (`forgesight-prod`); JWKS `RS256` validation; 7-role RBAC; SoD enforcement; `GEMINI_API_KEY` never logged; SHA-256 chained `AuditEvent`. | Security tests verify `401` on revoked `jti`, `403` on self-approval & `local-operator` removal. |
| `SAFE-01`–`04` | Safety | Zero autonomous PLC writes; hardware safety interlocks preserved; fail-visible stream/Gemini/WS outages; commissioned Zone PA text. | Negative tests confirm no OT write paths exist; outage banners verified on disconnect. |

### 7.2 Deterministic Error-Handling Matrix

| Failure Condition | System Detection | User / Operator Experience | Persistence & Recovery Behavior |
|---|---|---|---|
| **RTSP / Webcam Stream Drop** | OpenCV/FFmpeg read timeout (`> 5s`) | Zone HMI shows `STREAM OFFLINE` banner with last frame time | Exponential backoff reconnect (`1s..60s`); `AuditEvent("stream.offline")` |
| **Glare / Motion Blur Frame** | Luminance `>250` on `>25%` pixels or Laplacian `< 45` | Tile shows `DEGRADED IMAGING` amber badge | Frame tagged `degraded_imaging`; excluded from false `CRITICAL_STOP` alerts |
| **Gemini API Timeout / Malformed JSON** | `httpx`/SDK timeout (`15s`) or Pydantic `ValidationError` | Drawer shows Stage 1 CV heatmap + `"Gemini Unavailable — Manual Review Required"` | `GeminiAnalysis.status="fallback_human_review"`; Stage 1 critical anomalies still alert |
| **Redis Outage** | `redis.ConnectionError` | System health pill shows `Cache Degraded` | `alert_engine.py` falls back to SQL recent-alert cooldown check; zero alert loss |
| **Local SMTP / Mailpit Down** | `smtplib.SMTPException` | Alerts view marks email delivery `failed / retrying` | Celery retries 3x with backoff; Zone WebSocket HMI + TTS still fire immediately |
| **WebSocket Disconnect** | Missed `15s` heartbeat / socket close | Top banner warns `Live Alert Socket Reconnecting` | Exponential WS reconnect + automatic `3s` REST `/alerts?status=open` polling fallback |

---

## 8. KPIs & Audit Contradiction Resolution Summary

- **Key Performance Indicators:** Edge-to-dispatch latency (`p95 <= 2.0s`), Operator Ack SLA (`<= 30s` before escalation), Duplicate Alert Suppression Ratio (`%` storm reduction via 60s Redis cooldown), Evidence SHA-256 Chain Integrity (`100%`), Gemini Schema-Valid Response Rate (`>= 99.5%` with `100%` fail-closed fallback), and `0` WCAG 2.1 AA violations.
- **Audit Contradictions Resolved:**
  1. Reconciled false *"Stages 0–8 / 32 tables complete"* claims against actual Baseline v1.0 code (`33` models / `9` migrations / no streams/Gemini/alerts).
  2. Replaced inconsistent *"local-laptop-only / zero external AI API"* restrictions with **100% Local End-to-End Execution** integrating `google-genai` (`GEMINI_API_KEY`) + deterministic CI mock adapter, while keeping cloud deployment strictly out of scope.
  3. Replaced legacy 8-role tables and `actor="local-operator"` bypass (`routers/auth.py:138`) with the canonical **7-Role Keycloak `forgesight-prod`** RBAC model.
  4. Removed `docs` and `.env.example` exclusions from `.gitignore` and synchronized all 5 canonical documents + ADRs + `render_docs.py`.
