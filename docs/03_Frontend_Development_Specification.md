# ForgeSight AI — Frontend Development and Technical Specification

| Document Control | Value |
|---|---|
| Document ID | FS-DOC-03 |
| Version | 2.0 (Local End-to-End Target; Baseline v1.0 Explicit) |
| Status | Exhaustive Frontend Specification (React 19 + `keycloak-js` + Zone TTS HMI; Cloud Out of Scope) |
| Date | 2026-12-15 |
| Companion Specs | `FS-DOC-01` (BRD), `FS-DOC-02` (User Stories), `FS-DOC-04` (Backend), `FS-DOC-05` (Tech Stack & Local Architecture) |

---

## 1. Frontend Architecture Overview & Baseline Resolution

In Baseline v1.0, `frontend/src/App.tsx` is a `1,218`-line monolithic state component using manual `window.location.pathname` routing, custom `fetchApi` (`frontend/src/api.ts`), and local Email-OTP/API-key forms (`Login.tsx`, `VerifyOtpPage.tsx`) without live camera stream tiles, video timeline scrubbing, Gemini diagnostic drawers, or real-time WebSocket + Web Speech TTS containment alerts.

Target v2.0 refactors the SPA into a **modular React 19.2 + TypeScript 5.9 + Vite 7.2 application** running locally (`http://127.0.0.1:5173`) against the local FastAPI backend (`http://127.0.0.1:8000`) and local Keycloak (`http://127.0.0.1:8180/realms/forgesight-prod`) via **React Router v7**, **TanStack Query v5**, and **`keycloak-js` OIDC Authorization Code + PKCE**.

![Figure 1: Modular React 19 Frontend, Keycloak OIDC PKCE and Zone Alert Architecture](diagrams/fig5_frontend_architecture.svg)

### 1.1 Engineering & Security Invariants
- **Zero Fabricated Metrics:** All dashboard counts, stream FPS/health indicators, Gemini classifications, telemetry lists, and audit trails originate exclusively from live backend REST/WebSocket payloads.
- **Fail-Honest Outage Behavior:** When `/api/v1/health` or `/api/v1/ws/zones/{zone_id}/alerts` drops, stale slice caches clear or mark degraded, displaying explicit Retry and reconnect banners (`NFR-04` / `SAFE-03`).
- **No `localStorage` Secrets:** Production/local-Keycloak OIDC keeps access tokens strictly in memory via `keycloak-js` with silent refresh (`minValidity: 30s`). Never write tokens or `GEMINI_API_KEY` into `localStorage`, `sessionStorage`, or Vite `VITE_*` client bundles.
- **Server-Authoritative RBAC:** `RequireRole` and `RequirePermission` UI guards control navigation ergonomics; FastAPI enforces all 7-role and zone-scope permissions server-side.

---

## 2. Target Modular File & Component Architecture

```text
frontend/src/
  app/
    AppRouter.tsx          # React Router v7 route tree + RequireRole / RequirePermission guards
    QueryProvider.tsx      # TanStack Query v5 QueryClient (retry, 401 handling, error boundary)
    AuthProvider.tsx       # keycloak-js (forgesight-prod PKCE S256) + local dev test adapter
    ZoneAlertProvider.tsx  # Persistent WebSocket /ws/zones/{zone_id}/alerts + 3s REST fallback + TTS
  api/
    client.ts              # Typed fetch wrapper (Bearer JWT / CSRF, FastAPI error normalization)
    streams.ts             # CameraStream CRUD, /probe, simulator start/stop, MJPEG/WebRTC URLs
    inspections.ts         # Image & Video upload, GeminiAnalysis, MediaArtifact, Review mutations
    alerts.ts              # AlertEvent list, NotificationDelivery status, Acknowledge & Resolve
    assets.ts              # Plant -> Line -> Zone -> Machine, ZoneTerminal, Products, Maintenance
    governance.ts          # Datasets, Models, SoD Approvals, Audits, 6 Intelligence Pillars
  components/
    layout/                # AppShell, RoleSidebar, HealthTopbar, OfflineBanner
    streams/               # CameraTile, BoundingBoxCanvas, StreamHealthBadge, SimulatorControls
    uploads/               # MediaDropzone (Image <=20M, Video <=250M), VideoTimelineScrubber
    diagnostics/           # GeminiReasoningDrawer, ConfidenceBar, AdvisoryCard, TelemetryCorrelationPanel
    alerts/                # ZoneEmergencyContainmentModal, WebSpeechTtsEngine, AlertSlaTimer
    common/                # FocusTrappedModal, DataTable, SeverityBadge, EmptyOrErrorState
  pages/
    LiveWallPage.tsx       # Track 1 live camera wall (RTSP / USB Webcam / Looped MP4 Simulator)
    InspectionsPage.tsx    # Track 2 upload workspace + paginated ledger + Gemini Drawer trigger
    AlertsPage.tsx         # Open/resolved AlertEvents, Mailpit delivery receipts & SLA timers
    TopologyPage.tsx       # Plant/Line/Zone/Machine + CameraStream + ZoneTerminal PA management
    IntelligencePage.tsx   # Visual Process Fingerprint, Forecast, RCA Packet, Adaptive, Memory, Simulator
    GovernancePage.tsx     # Rights-gated Datasets, ModelVersions, Dual-Party SoD Approvals
    ComplianceAuditPage.tsx# Read-only AuditEvent hash-chain verifier + SLA CSV/JSON exports
    SuperAdminPage.tsx     # Multi-tenant provisioning, Keycloak sync & local cluster diagnostics
```

---

## 3. Keycloak OIDC PKCE & 7-Role Route Matrix (`forgesight-prod`)

### 3.1 `AuthProvider` Lifecycle (`keycloak-js`)
1. Reads Vite build/runtime vars: `VITE_AUTH_MODE=keycloak`, `VITE_KEYCLOAK_URL=http://127.0.0.1:8180`, `VITE_KEYCLOAK_REALM=forgesight-prod`, `VITE_KEYCLOAK_CLIENT_ID=forgesight-web`.
2. Calls `keycloak.init({ onLoad: 'login-required', pkceMethod: 'S256', checkLoginIframe: false })`.
3. Immediately queries `GET /api/v1/auth/session` with the Bearer token to obtain server-verified `{ sub, preferred_username, email, tenant_id, plant_id, zone_ids, roles, permissions }`.
4. Attaches `Authorization: Bearer <token>` on all API calls after `await keycloak.updateToken(30)`. On `401`, attempts refresh once; on failure, calls `keycloak.logout()`.

### 3.2 Exact 7-Role UI Navigation & Access Matrix

| Route | Default Landing Roles | Permitted Roles (`RequireRole`) | Hidden / Blocked Actions |
|---|---|---|---|
| `/operator/hmi` | `machine_operator` | `machine_operator`, `quality_engineer`, `plant_admin` | Operators see only `zone_ids`; `compliance_auditor` & `ml_engineer` blocked |
| `/quality/workbench` | `quality_engineer` | `quality_engineer`, `maintenance_engineer` (RO), `compliance_auditor` (RO) | Only `quality_engineer` submits Human Dispositions & approves Fingerprints/Models |
| `/maintenance/reliability` | `maintenance_engineer` | `maintenance_engineer`, `quality_engineer` (RO), `compliance_auditor` (RO) | Only `maintenance_engineer` / `quality_engineer` run What-If Simulator |
| `/admin/plant` | `plant_admin` | `plant_admin`, `quality_engineer` (RO) | Only `plant_admin` mutates Assets, `CameraStream`, `ZoneTerminal`, shift routing |
| `/ml/studio` | `ml_engineer` | `ml_engineer`, `quality_engineer` (approval tab), `compliance_auditor` (RO) | Submit disabled for `quality_engineer`; Approve disabled if `submitter === currentUser` |
| `/audit/ledger` | `compliance_auditor` | `compliance_auditor`, `platform_super_admin`, `quality_engineer` (RO) | Strictly zero mutating controls across all components |
| `/super-admin/control-plane` | `platform_super_admin` | `platform_super_admin` | No inspection disposition, model approval, or stream override controls |

---

## 4. Detailed UI Component & Workflow Specifications

### 4.1 Live Camera Monitoring Wall (`LiveWallPage` & `CameraTile`)
- **Layout & Feed Support:** Selectable `1x1`, `2x2`, `3x3`, `4x4` grid filtered by `plant_id` and `zone_ids`. Supports RTSP transcoded MJPEG/HLS previews, local USB webcams, and local looped MP4 stream simulators—including a `plant_admin` / developer **Simulator Control Pill** (`Start Loop`, `Inject Synthetic Crack Frame`, `Simulate Stream Drop`) for reproducible local testing.
- **Bounding-Box Canvas Overlay:** Renders normalized `[ymin, xmin, ymax, xmax]` boxes (`0..1000` coordinate space scaled to rendered video/img dimensions) color-coded and icon-badged by Stage 1 score and Stage 2 Gemini severity.
- **Explicit Health States (`SAFE-03`):** `LIVE` (green + FPS/latency), `DEGRADED IMAGING` (amber: glare/blur gate active), `STREAM OFFLINE` (high-contrast alert card showing reconnect countdown).

### 4.2 Multi-Format Image & Video Uploader (`MediaDropzone` & `VideoTimelineScrubber`)
- **Client Pre-Validation:**
  - Images: `.jpg`, `.jpeg`, `.png`, `.webp`, `.bmp` (`<= 20 MiB`).
  - Videos: `.mp4`, `.mov`, `.avi`, `.webm` (`<= 250 MiB`).
  - Rejects invalid MIME/size before upload while preserving server-authoritative magic-byte/`ffprobe` validation.
- **Interactive Video Timeline Frame Scrubber:**
  - Renders HTML5 `<video>` player paired with a horizontal scrubbing bar showing clickable **anomaly marker pins** at every `video_timestamps[].start_ms` returned by Gemini and Stage 1 CV.
  - Clicking any marker seeks the `<video>` element to `start_ms / 1000`, highlights the corresponding bounding box on `<BoundingBoxCanvas>`, and scrolls the Telemetry Panel to measurements within `+/- 5s` of that timestamp.

### 4.3 Gemini Diagnostic Reasoning Drawer (`GeminiReasoningDrawer`)
- Accessible focus-trapped slide-over (`role="dialog"`, `aria-modal="true"`, `Tab` trap, `Escape` close, focus restoration).
- **Four Synchronized Sections:**
  1. **Evidence & Integrity Header:** Raw/annotated frame toggle, video scrubber (if video), `SHA-256` digest + `Vault Integrity: Verified` badge.
  2. **Structured Gemini Output Card:** `defect_category`, `severity` (`INFO`|`WARNING`|`CRITICAL_STOP`), `confidence_score` bar, `gemini_model` & `prompt_version` (or `"Fallback: Stage 1 Only — Manual Review Required"` if Gemini errored).
  3. **Advisory Root-Cause & Containment Card:** Mandatory high-contrast notice banner: **`ADVISORY / UNCONFIRMED — Correlation Does Not Prove Root Cause (AI-03)`**, listing ranked `root_cause_hypotheses` and ordered `recommended_containment_action` steps.
  4. **Telemetry Context & Human Disposition:** Correlated `ProcessMeasurement` list (`unit_status`, `clock_status`, `late_arrival`), operator `Link / Retract` form (`rationale >= 5 chars`), and `quality_engineer` Disposition Form (`confirmed_defect`, `false_positive`, `inconclusive`, `escalation_requested`).

### 4.4 Full-Screen Zone Emergency Containment Modal & Web Speech TTS (`ZoneEmergencyContainmentModal`)
- **WebSocket Engine (`ZoneAlertProvider`):** Connects to `ws://127.0.0.1:8000/api/v1/ws/zones/{zone_id}/alerts` using Bearer JWT; sends `pong` on `15s` server `ping`; auto-reconnects with exponential backoff while activating a `3s` REST `/api/v1/alerts?status=open` fallback poll and visible `Live Socket Reconnecting` banner.
- **Exact Behavior on `CRITICAL_STOP_ALERT`:**
  1. Opens a full-screen high-contrast red containment overlay (`z-index: 9999`) showing `Zone_ID`, `Machine_ID`, `defect_category`, annotated frame snapshot, and explicit SOP instruction: **`STOP MACHINE [Machine_ID] IMMEDIATELY AND AWAIT QUALITY INSPECTION`**.
  2. **Automated Web Speech TTS Announcement:** Calls `window.speechSynthesis.cancel()` then `window.speechSynthesis.speak(utterance)` (`rate=0.95`, `pitch=1.0`, `volume=1.0`) speaking verbatim:
     > *"Critical Alert in Zone [Zone_ID]: Pre-failure crack detected on Machine [Machine_ID]. Stop Machine [Machine_ID] immediately and await Quality inspection."*
  3. **Accessible Visual Transcript & Shop-Floor High-Noise Support:** Displays live visual caption banner + `prefers-reduced-motion`-safe pulsing border + optional local browser Web Audio API warning tone (muted/replayable button for testing).
  4. **Operator Acknowledgement & Stop Confirmation:** Large touch-friendly button (`>= 48x48px`) **`Acknowledge & Confirm Machine [Machine_ID] Stopped`** dispatches `POST /api/v1/alerts/{alert_id}/acknowledge` (`machine_stopped_confirmed: true`), recording `operator_acknowledged_at` and `machine_stopped_at`.

---

## 5. Responsive Design, WCAG 2.1 AA & Automated Frontend QA Gates

- **Responsive Breakpoints:** Desktop (`>= 1280px`), Plant Kiosk/Tablet (`768px–1120px`), Mobile (`390px` zero horizontal overflow).
- **WCAG 2.1 Level AA:** Contrast `>= 4.5:1` for text and `>= 3:1` for UI controls; non-color icons alongside every status badge; full keyboard navigation (`Enter`/`Space`, modal focus traps, `3px` `:focus-visible` halo); visual captions matching all TTS audio alerts.
- **Verification Gates:**
  1. `npm.cmd run build` (`tsc -b && vite build`) with zero TypeScript errors.
  2. `vitest` unit/component suite covering 7-role route guards, `VideoTimelineScrubber`, `GeminiReasoningDrawer`, and `ZoneEmergencyContainmentModal` (with mocked `window.speechSynthesis`).
  3. Playwright Chromium + `@axe-core/playwright` E2E tests against the live local backend across `1440x900` and `390x844` viewports reporting `0` WCAG 2.1 A/AA violations.
