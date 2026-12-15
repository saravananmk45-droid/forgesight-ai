# ForgeSight AI — Pages, Routes & 7-Role UI/UX Architecture (`v2.1`)

> **Track Status:** Tracked in Git (`docs/pages/PAGES_AND_ROLE_ARCHITECTURE.md`). Visual interactive prototypes matching every screen below live in `docs/ui-ux/` (git-ignored local UI/UX gallery).
> **Design System Foundation:** Every page inherits global tokens from `frontend/src/styles/tokens.css`, GPU hover elevation & typography rules from `frontend/src/styles/global.css` (`16px` base font, `>=14px` UI metadata floor, `.fs-interactive-card` `translateY(-5px)` lift), and reusable primitives (`<PageShell />`, `<KpiCard />` / `<StatCard />`, `<SurfaceCard />`, `<ActionButton />`).

---

## Section 1 — Generic Application Pages

### 1.1 `/login` — Passwordless Enterprise Email OTP Sign-In (`SignInPage.tsx`)
- **Access Policy:** Public entry point. **Zero front-page 7-role quick-switcher buttons** and **zero public `/register` self-signup route**. Only accounts pre-provisioned by `platform_super_admin` (including pre-seeded root Super Admin `saravananmk010@gmail.com`) can request a verification code.
- **Step 1 — Work Email Request:**
  - Components: `<SurfaceCard className="fs-auth-card" />`, single `Work Email Address` `<input type="email" />`, and `<ActionButton variant="primary">Send Verification Code</ActionButton>`.
  - Backend API: `POST /api/v1/auth/otp/request` (`{ "email": "..." }`). Dispatches a branded responsive HTML email (*"Welcome to ForgeSight AI — Sign-In Verification Code"*) via SMTP / Mailpit (`services/email_templates.py`), falling back to local console logging in non-production environments if SMTP is offline.
- **Step 2 — Strict 6-Box Numeric Verification (`<OtpCodeInput />`):**
  - Renders **6 individual square inputs** (`inputMode="numeric"`, `maxLength={1}`, `autoComplete="one-time-code"`).
  - Enforces `/^[0-9]$/` on keystrokes and `onBeforeInput`; non-digits (letters, symbols, spaces) are rejected immediately.
  - Auto-advances focus from Box `i` -> `i + 1`; handles `Backspace` navigation backward; supports 6-digit paste stripping non-digits and auto-submitting on completion.
  - Displays live expiry countdown (`5:00`), **"Resend Code"** button (`POST /api/v1/auth/otp/resend`), and **"Change Email"** link.
  - Backend API: `POST /api/v1/auth/otp/verify` (`{ "challenge_id": "...", "otp_code": "123456" }`), issuing `HttpOnly` signed session + CSRF cookies and returning `{ roles, profile_completed, redirect_to }`.

### 1.2 `/welcome` — Post-Login Welcome & Profile Completion (`WelcomeProfilePage.tsx`)
- **Trigger & Routing:** When `profile_completed === false` upon OTP sign-in (or initial workspace bootstrap), the user is routed to `/welcome`.
- **UI/UX & Fields:**
  - Animated `<SurfaceCard className="fs-welcome-card" />` greeting the signed-in user by email and displaying their canonical **Role Badge** (e.g., `Platform Super Admin` for `saravananmk010@gmail.com`).
  - Form inputs (`16px` ergonomic controls): **Full Name**, **Employee / Badge ID**, **Phone / Mobile Number**, **Department**, **Designation**, **Assigned Plant**, and **Shift Preference** (`Day Shift A`, `Swing Shift B`, `Night Shift C`).
- **Action Buttons:**
  - **`Skip for Now`** (`<ActionButton variant="secondary" />`): Marks onboarding skipped for the current session without blocking operations and redirects straight to the user's primary role dashboard.
  - **`Complete Profile`** (`<ActionButton variant="primary" type="submit" />`): Calls `PATCH /api/v1/users/me/profile` (`UserProfileUpdateRequest`), persists profile metadata + `profile_completed = True` + SHA-256 `AuditEvent` in the database, shows confirmation toast, and routes to the user's role home.

### 1.3 `/unauthorized` — Access Denied & SoD Boundary View (`App.tsx`)
- **Trigger:** Rendered cleanly when an authenticated user navigates to a URL outside their assigned role's `routeViewMap` or attempts an `/admin/*` / `/super-admin/*` route without `platform_super_admin`.
- **Behavior:** Displays explicit explanation of the Keycloak RBAC / Segregation-of-Duties boundary and a single **"Return to authorized dashboard"** `<ActionButton />`.

---

## Section 2 — Role-by-Role Page Inventory & Navigation Matrix (`forgesight-prod`)

| Industry Role | Primary Home Route | Secondary Routes | Prohibited Actions (SoD / Least Privilege) | Global Components Used | Backend APIs Consumed |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **`platform_super_admin`** | `/super-admin/control-plane` | `/super-admin/users`, `/admin`, `/admin/otp-config`, `/audit/ledger` | Barred from quality inspection dispositions (`reviews:write`) & AI model approvals (`approvals:decide`) | `<PageShell />`, `<KpiCard />`, `<SurfaceCard />`, `<ActionButton />` | `GET /admin/overview`, `GET/POST /admin/users`, `POST /admin/users/{id}/sync-keycloak`, `GET/POST /tenants`, `GET/PUT /auth/otp-config`, `GET /health` |
| **`plant_admin`** | `/admin/plant` | `/operator/hmi`, `/quality/workbench`, `/maintenance/reliability`, `/workstations` | Barred from multi-tenant provisioning (`tenants:manage`) & self-approving AI models | `<PageShell />`, `<SurfaceCard />`, `<ActionButton />`, `.fs-interactive-card` | `GET/POST/DELETE /assets`, `GET/POST /streams`, `POST /streams/{id}/probe`, `GET/POST /terminals`, `POST /terminals/{id}/test-pa` |
| **`quality_engineer`** | `/quality/workbench` | `/inspections`, `/intelligence`, `/governance`, `/workflows` | Cannot create tenants, cannot alter OTP lockouts, cannot modify live camera streams | `<SurfaceCard />`, `<GeminiReasoningCard />`, `InspectionDetail`, `.fs-interactive-card` | `GET /alerts`, `POST /alerts/{id}/resolve`, `GET/POST /inspections`, `POST /inspections/{id}/reviews`, `GET /inspections/{id}/gemini-analysis`, `GET/POST /intelligence/fingerprints`, `POST /approvals/{id}/decide` |
| **`machine_operator`** | `/operator/hmi` | `/inspections`, `/workstations` | Cannot disposition defects, cannot approve AI models, cannot run What-If simulations | `<SurfaceCard />`, `<GeminiReasoningCard />`, `<ZoneEmergencyOverlay />` | `GET /streams`, `POST /streams/{id}/simulate-detection`, `POST /inspections`, `POST /inspections/videos`, `POST /alerts/{id}/acknowledge`, `WS /ws/zones/{zone_id}/alerts` |
| **`maintenance_engineer`** | `/maintenance/reliability` | `/workstations`, `/intelligence`, `/workflows` | Cannot approve AI model promotions (`models:approve`) or dispositions (`reviews:write`) | `<SurfaceCard />`, `<ActionButton />`, `.fs-interactive-card` | `GET /alerts`, `GET/POST /assets/{id}/maintenance-records`, `GET/POST /assets/{id}/measurements`, `GET/POST /intelligence/simulations` |
| **`ml_engineer`** | `/ml/studio` | `/governance`, `/intelligence` | Barred by Segregation of Duties from self-approving model promotion requests (`models:approve`) | `<SurfaceCard />`, `<KpiCard />`, `<ActionButton />` | `GET/POST /datasets`, `GET/POST /datasets/{id}/versions`, `GET/POST /models`, `GET/POST /models/{id}/versions`, `GET/POST /approvals`, `GET /intelligence/quality-memory`, `POST /intelligence/quality-memory/{id}/adjudicate` |
| **`compliance_auditor`** | `/audit/ledger` | `/reports` | **Strictly Read-Only** — zero POST/PUT/PATCH/DELETE controls exposed in UI or permitted by API | `<SurfaceCard />`, `<KpiCard />`, `.fs-interactive-card` | `GET /audit-events`, `GET /audit-events/verify-chain`, `GET /alerts/sla-report`, `GET /reports/inspections` |

---

## Section 3 — Per-Role Workspace Blueprints

### 3.1 `platform_super_admin` — Control Plane & User/Role Provisioning
- **Control Plane (`/super-admin/control-plane`):**
  - 4 KPI cards (`Active Tenants`, `Provisioned Users`, `Database & API Engine`, `Keycloak OIDC Realm`).
  - Multi-tenant workspace provisioning form + tenant drilldown + SoD guard banner + direct CTA **"Create User & Assign Role"** (`-> /super-admin/users`).
- **Create User & Assign Role (`/super-admin/users` — `CreateRoleUserPage.tsx`):**
  - Interactive 7-role card selector (`platform_super_admin` .. `compliance_auditor`) summarizing exact permissions.
  - Form inputs for `email`, `full_name`, `plant_id`, `zone_ids`, `department`, `shift`.
  - Submits `POST /api/v1/admin/users`, persisting `UserAccount` + `UserRoleAssignment` + chained `AuditEvent` AND invoking `services/keycloak_admin.py` (`POST /admin/realms/forgesight-prod/users` + realm role mapping), displaying `SYNCED` vs `PENDING` Keycloak pill + manual **Sync** retry button.

### 3.2 `plant_admin` — Shop-Floor Topology, Camera Streams & PA Terminals (`/admin/plant`)
- Plant -> Line -> Zone -> Machine hierarchy registration builder (`POST /api/v1/assets`).
- Live RTSP / ONVIF / Webcam / MP4 Simulator onboarding (`POST /api/v1/streams`, stream health probe `POST /streams/{id}/probe`).
- Zone HMI / PA terminal setup (`POST /api/v1/terminals`) configuring Quality Engineer & Maintenance Engineer shift email routing lists and Web Speech TTS test (`POST /terminals/{id}/test-pa`).

### 3.3 `quality_engineer` — Incident Triage & Multimodal Investigation (`/quality/workbench`)
- Priority Alert & Anomaly Inspection Triage Queue (`CRITICAL_STOP` first).
- Interactive `<GeminiReasoningCard />` showing structured JSON output, normalized 0–1000 bounding-box citations, video seek timestamps, and **Advisory / Unconfirmed (AI-03)** epistemic guardrail banner.
- 4-button Human Disposition panel (`Confirmed Defect`, `False Positive`, `Inconclusive`, `Escalate`) recording final human accountability (`POST /api/v1/alerts/{id}/resolve` & `POST /api/v1/inspections/{id}/reviews`).

### 3.4 `machine_operator` — Live Zone HMI & `<2s` Containment Overlay (`/operator/hmi`)
- Live Zone Camera Monitor cards with preview frames and test crack detection simulation trigger.
- Drag-and-drop Photo (`JPEG/PNG/WebP/BMP` up to 20 MiB) and Video (`MP4/MOV/AVI/WebM` up to 250 MiB) manual inspection uploader with extracted keyframe scrubber.
- **Global WebSocket Containment Modal (`ZoneEmergencyOverlay.tsx`):** Subscribes to `/api/v1/ws/zones/{zone_id}/alerts`. On `CRITICAL_STOP_ALERT`, renders a high-contrast full-screen crimson containment dialog naming the exact Machine ID and invokes `window.speechSynthesis` TTS stop SOP announcement until operator confirms physical machine stop (`POST /api/v1/alerts/{id}/acknowledge`).

### 3.5 `maintenance_engineer` — Telemetry Drift & What-If Simulator (`/maintenance/reliability`)
- Pre-breakdown equipment alert feed and asset selector.
- Maintenance & calibration logbook (`POST /api/v1/assets/{id}/maintenance-records`).
- Empirical convex-hull bounded **What-If Production Simulator** (`POST /api/v1/intelligence/simulations`) displaying historical baseline score, prediction intervals, and deterministic `422` Out-of-Domain safety bounds notice.

### 3.6 `ml_engineer` — Datasets, Quality Memory & SoD Promotion Studio (`/ml/studio`)
- Rights-cleared `Dataset` & `DatasetVersion` curator fed by Quality Memory entries (`POST /api/v1/datasets`, `POST /api/v1/intelligence/quality-memory/{id}/adjudicate`).
- Model Registry (`POST /api/v1/models/{id}/versions`) and SoD approval submission (`POST /api/v1/approvals`) paired with visual Segregation-of-Duties banner barring self-approval.

### 3.7 `compliance_auditor` — Immutable SHA-256 Ledger & SLA Export (`/audit/ledger`)
- Strictly read-only KPI dashboard displaying live **SHA-256 Chain Status** (`GET /api/v1/audit-events/verify-chain`), open alert queue posture, and **Alert-to-Ack-to-Stop SLA** metrics (`GET /api/v1/alerts/sla-report`).
- Filterable `AuditEvent` table with client-side JSON compliance bundle export and zero mutation UI controls.
