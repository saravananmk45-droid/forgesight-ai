# ForgeSight AI — Frontend Development and Technical Specification

| Document Control | Value |
|---|---|
| Document ID | FS-DOC-03 |
| Version | 2.0 (Production Requirement Baseline; Baseline v1.0 Explicit) |
| Status | Production Target Specification (Modular React 19 + Keycloak OIDC + Zone HMI) |
| Date | 2026-12-15 |
| Companion Specs | `FS-DOC-01` (BRD), `FS-DOC-02` (User Stories), `FS-DOC-04` (Backend), `FS-DOC-05` (Tech Stack & Architecture) |

---

## 1. Frontend Architecture Overview & Baseline Gap Resolution

In Baseline v1.0, `frontend/src/App.tsx` is a `1,218`-line state orchestrator using manual `window.location.pathname` switching, custom `fetchApi` calls (`frontend/src/api.ts`), and local Email-OTP/API-key login views without live video streaming, video timeline scrubbing, Gemini diagnostic drawers, or real-time Zone TTS/PA containment overlays.

Production Target v2.0 refactors the SPA into a **modular React 19.2 + TypeScript 5.9 + Vite 7.2 architecture** powered by **React Router v7**, **TanStack Query v5**, and **`keycloak-js` OIDC Authorization Code + PKCE** (`forgesight-prod` realm).

![Figure 1: Modular React 19 Frontend, Keycloak OIDC PKCE and Zone Alert Architecture](diagrams/fig5_frontend_architecture.svg)

### 1.1 Core Architectural Invariants
- **Zero Fabricated Metrics:** Every KPI, camera feed health badge, Gemini diagnostic field, telemetry reading, and audit row originates strictly from live FastAPI REST/WebSocket responses.
- **Fail-Honest Outage Behavior:** When `/api/v1/health`, WebSocket `/api/v1/ws/zones/{zone_id}/alerts`, or a query slice fails, cached slice data is cleared or flagged stale with explicit Retry and offline banners.
- **No Long-Lived Secrets in Browser Storage:** Production OIDC uses `keycloak-js` in-memory access tokens + silent PKCE refresh (or backend-issued `HttpOnly` `SameSite=Strict` session cookies in local compatibility mode); credentials are never persisted in `localStorage`.
- **UI Hiding Is Usability Only:** Role-based route guards (`RequireRole`, `RequirePermission`) tailor navigation per persona, while the FastAPI backend remains authoritative for every authorization check.

---

## 2. Target Modular Directory Structure

```text
frontend/src/
  app/
    AppRouter.tsx          # React Router v7 routes + RequireRole / RequirePermission guards
    QueryProvider.tsx      # TanStack Query v5 client, error normalization, retry policy
    AuthProvider.tsx       # keycloak-js (forgesight-prod) PKCE lifecycle + Local Dev adapter
    ZoneAlertProvider.tsx  # Persistent WebSocket /api/v1/ws/zones/{zone_id}/alerts + TTS engine
  api/
    client.ts              # Typed fetch/Bearer/CSRF client + 401 token refresh interceptor
    streams.ts             # CameraStream & Live Wall queries
    inspections.ts         # Image/Video upload, GeminiAnalysis, Review & Evidence Vault queries
    alerts.ts              # AlertEvent, NotificationDelivery, Acknowledge & Resolve mutations
    assets.ts              # Tenant/Plant/Line/Zone/Machine, Products, Batches, Maintenance
    governance.ts          # Datasets, Models, SoD Approvals, Audits, Intelligence Pillars
  components/
    layout/                # AppShell, RoleSidebar, HealthTopbar, OfflineBanner
    streams/               # CameraTile, BoundingBoxOverlay, StreamHealthBadge
    uploads/               # MediaDropzone (Image + Video), VideoTimelineScrubber
    diagnostics/           # GeminiReasoningDrawer, ConfidenceGauge, AdvisoryHypothesisCard, TelemetryPanel
    alerts/                # ZoneEmergencyContainmentModal, TtsVoiceAnnouncer, AlertSlaBadge
    common/                # AccessibleModal, DataTable, StatusBadge, ErrorState
  pages/
    LiveWallPage.tsx       # Track A continuous multi-camera monitoring wall
    InspectionsPage.tsx    # Track B image/video upload + searchable inspection ledger
    AlertsPage.tsx         # Active & historical AlertEvents + SLA response timers
    AssetsTopologyPage.tsx # Plant -> Line -> Zone -> Machine + CameraStream + ZoneTerminal admin
    IntelligencePage.tsx   # Fingerprints, Forecasts, RCA Packets, Adaptive Plans, Memory, Simulator
    GovernancePage.tsx     # Datasets, ModelVersions, Dual-Party SoD Approvals
    ComplianceAuditPage.tsx# Compliance Auditor read-only ledger, SHA-256 verification & exports
    SuperAdminPage.tsx     # Tenant provisioning, Keycloak realm sync health, global retention
```

---

## 3. Keycloak OIDC Auth & 7-Role Route Guards (`forgesight-prod`)

### 3.1 Authentication Lifecycle (`AuthProvider`)
- Reads `VITE_AUTH_MODE` (`keycloak` in production; `local` / `hybrid` allowed only in local developer parity), `VITE_KEYCLOAK_URL`, `VITE_KEYCLOAK_REALM=forgesight-prod`, and `VITE_KEYCLOAK_CLIENT_ID=forgesight-frontend`.
- Initializes `keycloak.init({ onLoad: 'login-required', pkceMethod: 'S256', checkLoginIframe: false })`.
- Parses normalized claims from the verified token/session endpoint (`GET /api/v1/auth/session`): `sub`, `preferred_username`, `email`, `tenant_id`, `plant_id`, `zone_ids[]`, and `roles[]` (mapped strictly to the 7 canonical roles).
- Automatically refreshes short-lived access tokens (`minValidity: 30s`) before API calls and redirects cleanly to Keycloak logout on `401` or explicit sign-out.

### 3.2 Role-Based Landing Routes & UI Permissions Matrix

| Route Path | Default Landing For | Authorized Roles (`RequireRole`) | Core UI Capabilities |
|---|---|---|---|
| `/live-wall` | `machine_operator`, `quality_engineer` | `machine_operator`, `quality_engineer`, `plant_admin`, `maintenance_engineer` | Live zone camera grid, bounding-box overlays, stream health, quick stop/flag |
| `/inspections` | `machine_operator` (fallback) | `machine_operator`, `quality_engineer`, `maintenance_engineer`, `ml_engineer`, `compliance_auditor` (RO) | Image/video upload dropzone, inspection table, Gemini Drawer, Review actions (QE only for final disposition) |
| `/alerts` | `quality_engineer` (on email deep-link) | `quality_engineer`, `maintenance_engineer`, `machine_operator`, `plant_admin`, `compliance_auditor` (RO) | Open `CRITICAL_STOP` / `WARNING` queue, delivery status (`email`, `ws_hmi`, `pa_tts`), Ack & QE Resolve |
| `/topology` | `plant_admin` | `plant_admin`, `quality_engineer` (RO), `maintenance_engineer` (RO) | `Plant -> Line -> Zone -> Machine`, RTSP `CameraStream` onboarding, `ZoneTerminal` & shift email routing |
| `/intelligence` | `maintenance_engineer` | `quality_engineer`, `maintenance_engineer`, `ml_engineer`, `compliance_auditor` (RO) | 6 Innovation Pillars: Fingerprints, Forecasts, RCA Packets, Adaptive Plans, Quality Memory, What-If Simulator |
| `/governance` | `ml_engineer` | `ml_engineer`, `quality_engineer`, `compliance_auditor` (RO) | Rights-gated `DatasetVersion`, `ModelVersion` evaluation metrics, Dual-Party SoD `ApprovalRequest` queue |
| `/audit` | `compliance_auditor` | `compliance_auditor`, `platform_super_admin`, `quality_engineer` (read) | Immutable `AuditEvent` explorer, SHA-256 chain verification trigger, SLA & lineage CSV/JSON/PDF exports |
| `/admin` | `platform_super_admin` | `platform_super_admin` | Multi-tenant workspaces, retention policies, cluster/Keycloak sync status (no quality disposition UI) |

---

## 4. Core Production UI Workflows & Component Specifications

### 4.1 Live Camera Monitoring Wall (`LiveWallPage` & `CameraTile`)
- Displays responsive camera grid filtered by user's authorized `plant_id` and `zone_ids` (`1x1`, `2x2`, `3x3`, `4x4` layout selector).
- Renders low-latency video previews (`WebRTC` primary, `HLS`/`MJPEG` fallback) paired with an HTML5 `<canvas>` / SVG overlay synchronized to Stage 1 detection bounding boxes (`[ymin, xmin, ymax, xmax]`, label, confidence).
- Displays explicit `StreamHealthBadge` states:
  - `LIVE`: green badge + live FPS + latency ms.
  - `DEGRADED_IMAGING`: amber badge when glare/blur/frame-drop gating pauses defect escalation.
  - `OFFLINE`: high-contrast red/gray offline card showing last heartbeat and exponential reconnection countdown (`SAFE-03`).

### 4.2 Multi-Format Image & Video Uploader (`MediaDropzone` & `VideoTimelineScrubber`)
- **Accepted Formats & Client Pre-Validation:**
  - Images: `JPEG`, `PNG`, `WebP`, `BMP` (`<= 20 MiB`).
  - Videos: `MP4`, `MOV`, `AVI`, `WebM` (`<= 250 MiB`).
  - Rejects unsupported extensions or oversized files client-side before upload while preserving server-authoritative magic-byte/`ffprobe` validation.
- **Metadata Binding:** Requires `Machine` selector, `source_id`, optional `Product` / `ProductionBatch`, and shift context notes.
- **Interactive Video Timeline Frame Scrubber:**
  - For video inspections (`MP4`/`MOV`/`AVI`/`WebM`), renders an HTML5 `<video>` player synchronized with a visual timeline bar.
  - Displays clickable **anomaly markers** at exact `MM:SS.mmm` timestamps returned by Stage 1 CV and Stage 2 Gemini.
  - Clicking a Gemini timestamp citation seeks the video to that exact frame and renders the corresponding bounding-box overlay and sensor snapshot at `t`.

### 4.3 Gemini Diagnostic Reasoning Drawer (`GeminiReasoningDrawer`)
- Focus-trapped slide-over drawer (`role="dialog"`, `aria-modal="true"`) accessible via keyboard (`Tab`, `Shift+Tab`, `Escape`).
- **Four Synchronized Panels:**
  1. **Visual & Temporal Evidence:** Annotated high-res frame or scrubbed video clip + `SHA-256` digest verification badge (`Verified` vs `Mismatch Warning`).
  2. **Structured Gemini Assessment:** Displays `category` (`hairline_crack`, `pre_breakdown_wear`, `weld_porosity`, `thermal_anomaly`, `component_misalignment`, `normal`), `severity` (`INFO`, `WARNING`, `CRITICAL_STOP`), calibrated `confidence` + uncertainty bound, `gemini_model_id`, and `prompt_version`.
  3. **Advisory Root-Cause & Containment Card:** Displays plain-language hypotheses and shop-floor containment actions under a mandatory high-contrast banner: **`ADVISORY / UNCONFIRMED — Human Engineering Verification Required (AI-03)`**.
  4. **Correlated Telemetry & Human Disposition:** Shows `ProcessMeasurement` readings (`+/-60m` window) with unit/clock quality badges, operator context link/retract controls, and the `quality_engineer` Disposition Form (`confirmed_defect`, `false_positive`, `inconclusive`, `escalation_requested` + rationale).

### 4.4 Full-Screen Zone Emergency Containment Modal & TTS Engine (`ZoneEmergencyContainmentModal`)
- **WebSocket Subscription (`ZoneAlertProvider`):** Maintains an authenticated WebSocket connection to `/api/v1/ws/zones/{zone_id}/alerts` with `15s` heartbeat pings and exponential reconnect backoff; falls back to `3s` REST polling if WebSocket disconnects while displaying a visible `Live Alert Channel Degraded` warning.
- **Trigger Behavior (`severity === "CRITICAL_STOP"`):**
  1. Immediately opens a non-dismissible (until acknowledged) **full-screen red containment overlay** (`z-index: 9999`) showing `Zone_ID`, `Machine_ID`, `category`, annotated thumbnail, and explicit instruction: **`STOP MACHINE [Machine_ID] IMMEDIATELY AND AWAIT QUALITY INSPECTION`**.
  2. **Automated TTS / PA Audio Announcement:** Invokes the browser Web Speech API (`window.speechSynthesis`, configuring `rate=0.95`, `pitch=1.0`, high-priority queue) AND/OR plays server-generated PA audio chime/stream on registered Zone PA terminals speaking verbatim:
     > *"Critical Alert in Zone [Zone_ID]: Pre-failure crack detected on Machine [Machine_ID]. Stop Machine [Machine_ID] immediately and await Quality inspection."*
  3. **High-Noise / Hearing Accessibility:** Simultaneously renders a flashing (respecting `prefers-reduced-motion` via solid high-contrast border pulse) visual text transcript + alert siren icon so announcements remain unmistakable even in `90+ dB` stamping/welding bays.
  4. **Mandatory Operator Action:** Provides a large touch-friendly (`>= 48x48px`) button **`Acknowledge & Confirm Machine [Machine_ID] Stopped`**, sending `POST /api/v1/alerts/{alert_id}/acknowledge` with `machine_stopped_confirmed: true` and optional operator note.

---

## 5. Responsive Design, Accessibility (`NFR-04`) & QA Gates

- **Breakpoints:** Desktop Command Center (`>= 1280px`), Tablet/Plant Kiosk (`768px–1120px`), Shop-Floor Mobile/Handheld (`390px` zero horizontal overflow).
- **WCAG 2.1 Level AA:**
  - Minimum `4.5:1` text contrast and `3:1` UI component contrast across normal and red containment modal surfaces.
  - Non-color indicators (icons + explicit text labels) paired with all severity badges (`INFO`, `WARNING`, `CRITICAL_STOP`).
  - Full keyboard operability (`Enter`/`Space` activation, focus-trapped modals, visible `3px` focus ring).
- **Frontend Verification Gates:**
  1. `tsc -b && vite build` passes with zero TypeScript errors (`strict: true`, `noUnusedLocals`, `noUnusedParameters`).
  2. `vitest` unit/component tests cover `AuthProvider` 7-role guards, `VideoTimelineScrubber`, `GeminiReasoningDrawer`, and `ZoneEmergencyContainmentModal` + TTS trigger mocks.
  3. Playwright Chromium E2E + `@axe-core/playwright` WCAG 2.1 A/AA scans pass across desktop (`1440x900`) and mobile (`390x844`) viewports against live FastAPI + mock Gemini/Keycloak test harness.
