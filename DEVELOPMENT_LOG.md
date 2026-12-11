# ForgeSight AI — Development Log
## 2026-12-12 - Single-Terminal Unified Launcher, Safe Shutdown & Highlighted PDF Runbooks

- **Scope:** Local Windows DX automation from a single VS Code integrated PowerShell terminal plus updated operational documentation and PDFs.
- **Work completed:** Created `scripts/start-forgesight.ps1` (starts Keycloak, verifies `/health/ready` & `forgesight` OIDC discovery, verifies Neon PostgreSQL `SELECT 1`, starts FastAPI `uvicorn` & React `vite.js` with `CreationDate` + command-line PID tracking, deduplication, failure rollback, and `-Follow` log streaming with `Ctrl + C` shutdown) and `scripts/stop-forgesight.ps1` (stops only verified ForgeSight-managed processes). Added `.vscode/tasks.json` tasks. Upgraded `scripts/render_docs.py` with sky-blue command blocks (`code-block-cmd`) and emerald-green primary banner boxes (`code-block-primary`), updated `docs/guides/FORGESIGHT_START_STOP_AND_USAGE_GUIDE.md` & `docs/consolidated/08_Complete_User_Guide_and_Project_Explanation.md`, and regenerated `ForgeSight_Start_Stop_and_Usage_Guide.pdf` (`207,458` bytes) and `ForgeSight_08_User_Guide_and_Project_Explanation.pdf` (`190,504` bytes).
- **Tests and validation:** Executed live 4-part launcher verification (`task-1355`, exit code `0`): single-command startup (`kc=200`, `be=200`, `fe=200`, `swagger=200`), duplicate-prevention check (`NO_DUPLICATE_PIDS: PASS`), safe shutdown preserving unrelated Python process PID `7136` (`SHUTDOWN_AND_UNRELATED_PROCESS_SAFE: PASS`), and port `8000` conflict rollback cleaning up Keycloak (`FAILURE_ROLLBACK_CLEANUP: PASS`). `ruff check scripts/render_docs.py` passed (`0` errors) and both PDFs visually inspected cleanly.

## 2026-12-12 - Initial Platform Admin (`saravananmk010@gmail.com`) Provisioning & Authorization

- **Scope:** Keycloak `platform-admin` realm role, Neon PostgreSQL `ExternalIdentity` linkage, backend RBAC isolation, and live browser SSO verification.
- **Work completed:** Added dedicated `platform-admin` role in `scripts/provision_keycloak.py` (mapped to canonical `platform_super_admin` via `_KEYCLOAK_ROLE_ALIASES` in `backend/src/forgesight/oidc.py`), fixed home-tenant bootstrap validation in `oidc.py` when `claims.tenant_id == configured_tenant_id`, added server-side protection in `routers/auth.py` (`update_user_status`) preventing non-`platform_super_admin` callers from altering Platform Admin status, created secret-free `scripts/provision_platform_admin.py`, provisioned `saravananmk010@gmail.com` (`sub`: `86bfa030-93b8-4ee4-b337-7afdca338c3e`) in Keycloak + Neon PostgreSQL (`UserAccount` `79e9ce60-8a87-4def-b4e3-e03b9af26d82`, `ExternalIdentity`, `UserRoleAssignment` -> `platform_super_admin`), and isolated `backend/tests/conftest.py` from local `.env` overrides. No Alembic schema change required beyond `d7f3a1c8e2b4`.
- **Tests and validation:** `pytest backend/tests -q` (**99 passed, 0 failed**), `ruff check` (**0 errors**), `mypy --strict` (**0 errors on modified modules & provisioning script**), Neon PostgreSQL query verification (**single Platform Admin user + ExternalIdentity + `last_authenticated_at` + audit events**), and live Chromium Playwright login against running Keycloak + Neon PostgreSQL (**PKCE S256 SSO, TOTP setup flow, `platform_super_admin` Admin UI views, logout, `401` post-logout revocation, and test-OTP reset passed**).
- **Manual steps for owner:** On first real login at `http://127.0.0.1:5173/`, scan TOTP QR code with your authenticator app and rotate the temporary initial password.

## 2026-12-12 - Keycloak 26.8.2 IAM, Gmail SMTP, React PKCE S256 & Dynamic Tenant Isolation

- **Scope:** Phases 1–8 of local Keycloak IAM integration (`AUTH_MODE=local|hybrid|keycloak`, default `local`).
- **Work completed:** Installed official Keycloak `26.8.2` binary (`SHA-1`/`SHA-256` verified) into `.tools/keycloak/` with `scripts/keycloak-start.ps1` and `scripts/keycloak-stop.ps1` bound to `127.0.0.1:8180`. Provisioned `forgesight` realm (`emailAsUsername`, `verifyEmail`, `resetPassword`, `length(12)` password policy, `CONFIGURE_TOTP` `HmacSHA256` MFA, `bruteForceProtected`, 8 canonical ForgeSight roles matching `rbac.py`), `forgesight-frontend` (PKCE S256 public client + `forgesight-backend` audience & `tenant_id` mappers), `forgesight-backend` confidential client, Gmail SMTP (`smtp.gmail.com:587` STARTTLS using ignored `.env.keycloak.local`), and secret-stripped export `keycloak/realm-forgesight-local.json`. Added `PyJWT[crypto]`, `backend/src/forgesight/oidc.py`, `ExternalIdentity` ORM model + Alembic `d7f3a1c8e2b4` (applied to Neon PostgreSQL), `security.py` Bearer/cookie validation + audit logging + rate limiting, `/auth/oidc/config` & `/auth/oidc/session` endpoints, dynamic `principal.tenant_id` isolation across all 7 domain routers, and React Web Crypto PKCE S256 SSO (`frontend/src/auth/pkce.ts`, `Login.tsx`, StrictMode-safe `App.tsx` callback exchange, RP logout, zero `localStorage` tokens).
- **Tests and validation:** `pytest backend/tests -q` (**98 passed, 0 failed**), `npm.cmd test -- --run` (**7 Vitest passed, 0 failed**), `tsc -b && vite build` (**passed**), `ruff check backend` (**clean on edited files**), `mypy --strict backend/src` (**0 errors across all 24 auth/platform/router files; 1 pre-existing warning in untouched `ml/baseline.py:136`**), `pip check` (**No broken requirements found**), `testSMTPConnection` (`SMTP_TEST_DELIVERY=OK`), realm export secret scan (`SECRET_LEAKS_IN_EXPORT=0`), and live Chromium + Keycloak `26.8.2` + FastAPI SSO/TOTP/RBAC/RP-logout verification (**passed**).
- **Documentation deliverables:** Created `docs/reports/KEYCLOAK_AUTHENTICATION_IMPLEMENTATION.md` and updated `docs/reports/PROJECT_PROGRESS.md`.
- **Remaining manual/security notes:** Rotate initial local bootstrap admin password before any shared deployment; new named operators still verify Gmail link & enroll authenticator app on first login.

## 2026-12-11 - Stages 6–8 (100%): Full Local Integration, QA Audits & 8-PDF Documentation Sync

- **Stages:** Stage 6 (`85% → 90%`), Stage 7 (`90% → 95%`), and Stage 8 (`95% → 100%`).
- **Work completed:** Built `backend/tests/test_stage6_integration.py` verifying full end-to-end cross-layer workflows (hierarchy -> products/batches -> telemetry -> calibrated `patch-stat-cpu-v2` SoD deployment -> 6 live inspections under API latency SLA -> all 6 Stage 5 intelligence engines -> review & reconciled quality report) and isolated `scripts/seed_demo.py` SQLite seeding. Synchronized Traceability Matrix (`FS-RPT-09`), Audit Report (`FS-RPT-10`), QA Reports (`FS-RPT-12`), Overall Progress (`FS-RPT-13`), master tracker `PROJECT_PROGRESS.md`, consolidated docs `01_*`–`08_*`, and regenerated all 8 PDFs in `docs/pdf/`.
- **Tests and validation:** `pytest backend/tests -q` (**91 passed in 71s**), `ruff check` (**0 errors**), `mypy --strict` (**24 source files, 0 issues**), `pip check` (**clean**), `pip_audit` (**0 vulnerabilities**), `npm audit --omit=dev` (**0 vulnerabilities**), `tsc -b && vite build` (**clean**), `npm.cmd test` (**4 Vitest passed**), `npm.cmd run test:e2e -- --workers=1` (**5 Playwright + axe-core WCAG 2.1 A/AA tests passed in 33.2s**), `scripts/seed_demo.py --reset` (**passed**), Neon PostgreSQL at `b4e8f2c1a9d3 (head)`, and `scripts/render_docs.py` (**all 8 PDFs regenerated**).
- **Transparent scope boundaries:** Cloud/container deployment remains strictly out of scope; external third-party dataset archive benchmark (`AI-001` VisA) and physical OT hardware polling (`FR-007`) remain external site dependencies documented openly.
- **Final status:** **100% Verified Local Completion**.

## 2026-12-11 - Stage 5 (85%): Six Differentiating Platform Intelligence Pillars

- **Stage:** Stage 5 — Advanced Platform Intelligence (`70% → 85%`).
- **Work completed:** Added Stage 5 ORM models (`QualityForecast`, `AdaptiveInspectionPlan`, `SimulationRun`) + Alembic migration `b4e8f2c1a9d3`. Implemented all six intelligence services in `forgesight/intelligence.py` and endpoints in `routers/intelligence.py` enforcing epistemic honesty and operational safety (`AI-003` correlation-only candidate factors, `FR-011` mixed-unit envelope suppression, `FR-012` sparse `<5` forecast suppression, `SAFE-001` mandatory floor `>= max(0.10, floor)` + SoD human approval, `SAFE-002` human-curated Quality Memory without auto-retraining, `FR-015` strict OOD what-if rejection). Added `IntelligenceView.tsx` in React.
- **Tests and validation:** `pytest backend/tests -q` (**89 passed**), `ruff check` (**0 errors**), `mypy --strict` (**24 files, 0 issues**), `tsc -b && vite build` (**clean**), `npm.cmd test` (**4 Vitest passed**), `npm.cmd run test:e2e -- --workers=1` (**5 Playwright + axe-core passed in 31.2s**), and Neon PostgreSQL migrated cleanly to `b4e8f2c1a9d3 (head)`.
- **Issues / decisions:** Isolated 3 `mypy --strict` casts cleanly using `typing.cast` in `routers/intelligence.py`.
- **Next:** Proceed immediately to Stage 6 — Complete Local Integration (`85% → 90%`).

## 2026-12-11 - Stage 4 (70%): Calibrated Patch Anomaly Model, Duplicate Guard & DB Lineage

- **Stage:** Stage 4 — Core AI/ML Development (`60% → 70%`).
- **Work completed:** Upgraded `ml/dataset.py` with 64-bit `perceptual_dhash`, Hamming distance cross-split near-duplicate rejection, and manifest SHA-256 generation. Added CPU-compatible `patch-stat-cpu-v2` (`train_patch_model`) in `ml/baseline.py` with validation-only normal quantile threshold calibration (`target_fpr`) and split-leakage enforcement. Added `average_precision` (PR-AUC), F1, `evaluate_manifest` (format/resolution slices + zero train-to-test hash overlap check), and `benchmark_cpu_inference` (`p50`/`p95`/`p99` ms + `tracemalloc` MB) in `ml/evaluation.py`. Connected `create_inspection` to deployed DB `ModelVersion` SHA-256 verification and expanded `cli.py` with `train-patch`, `evaluate-manifest`, and `benchmark-inference`.
- **Tests and validation:** `pytest backend/tests -q` (**88 passed**), `ruff check` (**0 errors**), `mypy --strict` (**22 files, 0 issues**). External rights-cleared benchmark archive (VisA) remains honestly marked Pending owner acquisition.
- **Issues / decisions:** Structured near-duplicate check applies when `luma_std > 2.0` so solid uniform test matrices remain valid while real textured copies across splits are rejected.
- **Next:** Proceed immediately to Stage 5 — Advanced Platform Intelligence (`70% → 85%`).

## 2026-12-11 - Stage 3 (60%): Modular React Workspace, Role-Gated Views & Vitest Suite

- **Stage:** Stage 3 — Frontend Development (`45% → 60%`).
- **Work completed:** Modularized `frontend/src/` into `utils/format.ts`, `components/` (`Common.tsx`, `Login.tsx`, `Overview.tsx`, `UploadPanel.tsx`, `InspectionDetail.tsx`), and `pages/` (`AssetsView.tsx`, `GovernanceView.tsx`, `WorkflowsView.tsx`, `ReportsView.tsx`, `AdminView.tsx`) alongside expanded `types.ts` and `api.ts`. Installed and configured Vitest + React Testing Library + `jsdom` (`vitest.config.ts`, `src/__tests__/components.test.tsx`). Added user/password login tab, role-aware sidebar tabs, hierarchy/product/batch/maintenance tabs, `escalation_requested` review button, review history display, SoD approval controls, workflow/notification inbox, filtered audit viewer, and JSON inspection report export.
- **Tests and validation:** `tsc -b && vite build` (**built in 3.76s**), `npm.cmd test` (**4 Vitest component tests passed**), and expanded `npm.cmd run test:e2e -- --workers=1` (**5 Playwright + axe-core WCAG 2.1 A/AA tests passed in 24.7s**).
- **Issues / decisions:** Restricted Vitest `include` glob to `src/**/*.test.{ts,tsx}` so Playwright E2E specs are not evaluated by Vitest, and formatted `<option>` labels in parent-asset select cleanly to avoid duplicate text matches during workstation creation E2E.
- **Next:** Proceed immediately to Stage 4 — Core AI/ML Development (`60% → 70%`).

## 2026-12-11 - Stage 2 (45%): Modular FastAPI Routers & Core Platform APIs

- **Stage:** Stage 2 — Core Backend Development (`30% → 45%`).
- **Work completed:** Split monolithic `api.py` into six modular FastAPI routers under `backend/src/forgesight/routers/` (`auth.py`, `assets.py`, `measurements.py`, `inspections.py`, `governance.py`, `workflows.py`, `deps.py`). Added `require_any_permission()` in `security.py`. Implemented full Stage 2 endpoints across User/Role/Tenant admin, Hierarchical Assets (`DELETE` protection + maintenance records), Product/Component effective-date overlap checks, Production Batch state machine, Dataset provenance & rights gate, Model lifecycle + SHA-256 Approval binding + Segregation-of-Duties (`403`), Workflows/Escalations/Notifications, filtered Audit events, `GET /inspections/{id}/reviews`, and reconciled `GET /reports/inspections`. Expanded OpenAPI contract test to cover all routes and created `backend/tests/test_stage2_backend.py`.
- **Tests and validation:** `pytest backend/tests -q` (**85 passed**), `ruff check` (**0 errors**), `mypy --strict` (**22 files, 0 issues**), `npm.cmd run test:e2e -- --workers=1` (**4 passed in 24.0s**).
- **Issues / decisions:** Caught and resolved permission split on model lifecycle transition (`ai_ml_engineer` owns `models:write` for `evaluated`, while `quality_engineer` owns `models:approve` for `approved`/`deployed`/`retired`) using `ModelsLifecycleDep` + per-target-state checks.
- **Next:** Proceed immediately to Stage 3 — Frontend Development (`45% → 60%`).

## 2026-12-11 - Stage 1 (30%): Foundation Strengthening, RBAC, Separation & Neon PostgreSQL Migrations

- **Stage:** Stage 1 — Foundation Strengthening (`15% → 30%`).
- **Work completed:** Added `.env.test.example` and isolated demo seeder `scripts/seed_demo.py` (`storage-demo/forgesight-demo.db`, `[DEMO]` labels). Fixed hardcoded `actor="local-operator"` in `api.py` (`create_asset`, `create_process_measurement`, `create_inspection`). Removed implicit `Base.metadata.create_all()` from default startup (`auto_create_schema=False` in `config.py`; `run-e2e.mjs` now runs `alembic upgrade head`). Added `rbac.py` (8 roles, 25 permissions), salted `scrypt` password hashing, `LoginRateLimiter`, and `require_permissions()` in `security.py`. Implemented 21 new ORM tables + `assets`/`predictions` lineage columns in `models.py` (fixing `passive_deletes="all"` for `RESTRICT` integrity) and Alembic revision `9c2d1f8a4b7e`.
- **Tests and validation:** `pytest backend/tests -q` (**82 passed**), `ruff check` (**0 errors**), `mypy --strict` (**17 files, 0 issues**), `npm.cmd run build` (**passed**), `npm.cmd run test:e2e -- --workers=1` (**4 passed** with Alembic migration on startup), `scripts/seed_demo.py --reset` (**passed**), and `alembic -c backend\alembic.ini upgrade head` on Neon PostgreSQL (**passed**, `30` tables, `alembic_version=9c2d1f8a4b7e`).
- **Issues / decisions:** Caught and fixed SQLAlchemy default `SET NULL` behavior on self-referential `Asset.children` delete using `passive_deletes="all"`.
- **Next:** Proceed immediately to Stage 2 — Core Backend Development (`30% → 45%`).

## 2026-12-11 - Stage 0 (15%): Full Project Audit, Documentation Consolidation & 8-PDF Package

- **Stage:** Stage 0 — Requirements Consolidation, Documentation Finalization & Implementation Audit.
- **Work completed:** Conducted full second-level repository & codebase audit against updated `Prompt.txt` (Local-Development-Only policy). Created 7 vector SVG diagrams (`docs/consolidated/diagrams/`), 8 consolidated Markdown specifications (`docs/consolidated/01_*.md`–`08_*.md`), 5 governance/audit/traceability/roadmap/verification/progress reports (`docs/reports/09_*`–`13_*`), updated `docs/README.md`, and upgraded `scripts/render_docs.py` (10.6pt typography, cover page, dynamic TOC, Page X of Y headers/footers, embedded vector SVGs) to generate all 8 PDFs in `docs/pdf/`. Added `Prompt.txt` to `.gitignore`.
- **Tests and validation:** Executed live baseline checks: `pytest backend/tests -q` (**76 passed**), `ruff check` (**passed**), `mypy --strict` (**14 files, 0 issues**), `pip check` (**clean**), `npm.cmd run build` (**passed**), `npm.cmd run test:e2e -- --workers=1` (**4 Chromium tests passed**), and `scripts/render_docs.py` (**8 consolidated PDFs generated & validated**). Visually inspected `ForgeSight_06_System_Architecture_and_Design.pdf`.
- **Issues / decisions needed:** Re-baselined progress from legacy M1-only `95%` to full-platform `15%` (Stage 0 complete). Recorded conflicts, `api.py` hardcoded `local-operator` audit actor defect, missing frontend component tests, `.gitignore` `docs` rule, and pending user decisions for Stage 1 DB target (SQLite vs. local PostgreSQL), Stage 4 dataset (VisA CC BY 4.0), and legacy doc cleanup.
- **Next:** Pause at Phase G; wait for explicit user approval and decisions before beginning Stage 1 (`15% → 20%`).

## 2026-12-11 - 95% checkpoint: local PostgreSQL deployment gate

- **Stage:** Stage 12 - deployment readiness.
- **Work completed:** Built API from the locked backend requirements; extended CI deployment smoke with PostgreSQL Alembic upgrade/downgrade/re-upgrade before API/web workflows and restart persistence. Configured Neon CLI link without changing Python/SQLAlchemy architecture. Removed a credential-bearing URL from tracked examples/docs; local example uses SQLite.
- **Tests and validation:** **76 backend tests passed**; Ruff, strict mypy across 14 source files, `pip check`, frontend build and four Playwright flows passed. Local locked Compose/PostgreSQL migration round trip, health, authenticated asset/media/review workflow, and persistence across PostgreSQL/API restarts passed. Temporary containers, volumes, credentials and state were removed.
- **Issues / risks:** Hosted CI has not run. Neon branch DNS failed during migration verification; no Neon migration was applied. Rotate the exposed role password if repository history was shared or pushed, then use fresh credentials. Production recovery/security and industrial acceptance remain.
- **Next:** Pause at 95%; wait for explicit approval before continuing toward 100%.



- **Stage:** Stages 11 and 12.
- **Work completed:** Added local SQLite backup, checksum/integrity verification and safe restore CLI commands. The archive contains a transaction-consistent SQLite snapshot and local media files; restore goes to a new directory and refuses overwrite. Documented SQLite-only support and PostgreSQL recovery limits.
- **Files changed:** `backend/src/forgesight/backup.py`, `backend/src/forgesight/cli.py`, `backend/tests/test_cli.py`, backup/deployment/testing/user/setup/M1/audit docs, `PROJECT_PROGRESS.md`, this log and seven consolidated PDFs.
- **Tests and validation:** Backend suite **68 passed**; Ruff, strict mypy and `pip check` passed. Round-trip verifies database rows and media bytes; tampering and output-under-storage paths are rejected. Docker and `psql` are absent; port 5432 is closed.
- **Issues / risks:** This is a tested local SQLite recovery aid. It does not implement PostgreSQL backup, remote/object storage backups, policy-driven retention or site RPO/RTO. Production recovery remains unverified.
- **Next:** Pause at 90%; wait for explicit approval before work toward 95%.

## 2026-12-11 - 85% checkpoint: revocation cleanup and database outages

- **Stage:** Stages 4 and 11.
- **Work completed:** Added an integration test proving successful login removes expired revocation markers while retaining active markers. Rechecked explicit fail-closed behavior for protected session validation and explicit failure responses when login/logout security-state writes cannot complete. Rechecked PostgreSQL availability and offline migration compilation.
- **Files changed:** `backend/tests/test_api.py`, API/testing/M1/audit docs, `PROJECT_PROGRESS.md`, this log and seven consolidated PDFs.
- **Tests and validation:** Backend suite **65 passed**; Ruff and strict mypy passed (12 modules); `pip check` found no broken requirements. PostgreSQL dialect offline upgrade SQL generation passes.
- **Issues / risks:** No PostgreSQL server, Docker or `psql` is available, so database runtime/transaction compatibility is unverified. Backup/restore, retention operations and hosted CI remain open.
- **Next:** Pause at 85%; wait for explicit approval before work toward 90%.

## 2026-12-11 - 80% checkpoint: cross-process revocation and timestamp precision

- **Stage:** Stages 3, 4 and 11.
- **Work completed:** Added a spawned Python-process test using an independent FastAPI app/SQLAlchemy engine over the same SQLite database: logout in one process invalidates the session in the other. Restricted source timestamps to RFC 3339 with explicit offset and at most six fractional-second digits so accepted precision matches database microseconds. Added timestamp-boundary tests and exposed the accepted format in the OpenAPI request schema. Generated the full Alembic upgrade SQL with PostgreSQL's offline dialect.
- **Files changed:** `backend/src/forgesight/schemas.py`, `backend/tests/test_api.py`, `backend/tests/test_measurements.py`, API/database/testing/M1/audit docs, `PROJECT_PROGRESS.md`, this log and seven consolidated PDFs.
- **Tests and validation:** Backend suite **64 passed**; Ruff, strict mypy and `pip check` passed. Cross-process session revocation, RFC 3339/microsecond bounds, migration round trip and existing concurrent logout checks passed. Frontend production build and all four live-API Playwright checks passed. PostgreSQL migration SQL generation passed offline.
- **Issues / risks:** No PostgreSQL server, `psql` or Docker is installed/reachable, so offline DDL generation does not prove runtime compatibility. Manual screen-reader/security review and hosted deployment checks remain outstanding.
- **Next:** Pause at 80%; wait for explicit approval before work toward 85%.

## 2026-12-11 - 75% checkpoint: persistent logout revocation and input boundaries

- **Stage:** Stages 3, 4 and 11.
- **Work completed:** Added tenant binding to signed session claims and persistent `revoked_sessions` storage with an Alembic migration. Protected requests reject revoked sessions and return fail-closed service errors when revocation state is unavailable. Logout commits revocation plus audit before clearing cookies and handles concurrent identical logout. Login issues cookies only after audit/pruning commit and removes expired markers. Added decimal precision/magnitude boundary coverage.
- **Files changed:** `backend/src/forgesight/models.py`, `backend/src/forgesight/security.py`, `backend/src/forgesight/api.py`, `backend/alembic/versions/8f04c2a1d6b9_revoked_sessions.py`, backend API/measurement tests, database/security/API/testing/M1/audit docs, `PROJECT_PROGRESS.md`, this log and seven consolidated PDFs.
- **Tests and validation:** Backend suite **62 passed**; Ruff passed; strict mypy passed (12 modules). Focused cases cover logout replay and a concurrent logout race (five repeated passes), tenant mismatch, login/logout/revocation-store outage behavior, migration upgrade/downgrade/re-upgrade and accepted/rejected decimal boundaries. Frontend production build and all four live-API browser tests also passed.
- **Issues / risks:** Authentication remains a single bootstrap key without user roles or rate limiting. PostgreSQL behavior, hosted CI, container deployment and manual security review remain outstanding.
- **Next:** Pause at 75%; wait for explicit approval before work toward 80%.

## 2026-12-11 - 70% checkpoint: authentication and CSRF API contracts

- **Stage:** Stages 4 and 11.
- **Work completed:** Added a signed session-cookie API key security scheme to OpenAPI. Protected operations now document 401 session failures; mutating operations document required CSRF cookie/header and 403 origin/CSRF failures. Added shared error contracts for invalid login, unavailable health database, duplicate workstation and missing inspection/review. Expanded integration checks for missing-session rejection across six protected reads while confirming public health/login routes.
- **Files changed:** `backend/src/forgesight/security.py`, `backend/src/forgesight/api.py`, `backend/tests/test_api.py`, API/testing/M1/audit documents, `PROJECT_PROGRESS.md`, this log and seven consolidated PDFs.
- **Tests and validation:** Backend suite **55 passed**; Ruff passed; strict mypy passed (12 modules). The complete route/method OpenAPI contract test validates auth, CSRF, error responses and documented status codes.
- **Issues / risks:** Authentication remains a single shared bootstrap key and sessions are stateless until expiry; enterprise identity, session revocation, rate limiting and manual security review remain outstanding. PostgreSQL/Compose and hosted CI remain unverified.
- **Next:** Pause at 70%; wait for explicit approval before work toward 75%.

## 2026-12-11 - 65% checkpoint: full route contracts and accessible recovery

- **Stage:** Stages 4, 6 and 11.
- **Work completed:** Added an OpenAPI contract inventory for every implemented API path and HTTP method with documented response-code expectations. Added evaluation CLI negative cases for a missing model and empty held-out folders, asserting useful errors and no report artifact. Expanded the live process-context recovery flow with an axe scan of its error state and Enter-key retry. Corrected the review disclaimer foreground color after the new scan found a WCAG contrast failure.
- **Files changed:** `backend/tests/test_api.py`, `backend/tests/test_cli.py`, `frontend/e2e/workspace.spec.ts`, `frontend/src/styles.css`, API/testing/M1/audit documents, `PROJECT_PROGRESS.md`, this log and seven consolidated PDFs.
- **Tests and validation:** Backend suite **49 passed**; Ruff passed; strict mypy passed (12 modules); frontend production build passed; Playwright Chromium **4 passed** against live API/isolated SQLite, including axe on the process-context error state and keyboard retry.
- **Issues / risks:** Manual screen-reader testing and complete PDF visual review remain outstanding. Docker/PostgreSQL/Neon, hosted CI and factory acceptance remain unverified.
- **Next:** Pause at 65%; wait for explicit approval before work toward 70%.

## 2026-12-11 - 60% checkpoint: API contracts and accessible review flow

- **Stage:** Stages 4, 6 and 11.
- **Work completed:** Published OpenAPI response contracts for inspection and process-context idempotent writes and documented error statuses. Added OpenAPI assertions for request schemas and replay/conflict/service failure responses. Hardened CLI training path checks to require a `train`/`training` split and `normal`/`good` class; added tests for held-out input rejection and a real rights-review gate check. Added keyboard focus management to inspection details: initial focus, Tab containment, Escape close, opener restoration and visible focus style. Reviewed desktop and mobile detail screenshots.
- **Files changed:** `backend/src/forgesight/api.py`, `backend/src/forgesight/cli.py`, backend API/CLI tests, `frontend/src/App.tsx`, `frontend/src/styles.css`, `frontend/e2e/workspace.spec.ts`, API/testing/M1/audit documents, `PROJECT_PROGRESS.md`, this log and seven consolidated PDFs.
- **Tests and validation:** Backend suite **46 passed with no warnings**; Ruff passed; strict mypy passed (12 modules); frontend production build passed; Playwright Chromium **4 passed** against live API/isolated SQLite, including modal focus/escape, axe scans and mobile overflow; `pip check` reports no broken requirements. Targeted screenshots at 1280Ã—720 and 390Ã—844 showed no overlap in reviewed detail states.
- **Issues / risks:** Manual screen-reader testing and complete PDF visual review remain outstanding. Docker/PostgreSQL/Neon, hosted CI and factory acceptance remain unverified.
- **Next:** Pause at 60%; wait for explicit approval before work toward 65%.

## 2026-12-11 - 55% checkpoint: migration and database failure verification

- **Stage:** Stages 3, 4 and 11.
- **Work completed:** Added failure-injection/retry tests for measurement and association writes, including retraction transaction rollback and one-time audit emission. Added an automated SQLite Alembic upgrade/downgrade/re-upgrade round trip. Replaced the deprecated test-only `httpx` dependency with Starlette-supported `httpx2`, updated the pinned lock, and configured Alembic path parsing to remove its deprecation warning.
- **Files changed:** `backend/pyproject.toml`, `backend/requirements.lock`, `backend/alembic.ini`, `backend/tests/test_api.py`, `backend/tests/test_measurements.py`, testing/M1/audit documentation, `PROJECT_PROGRESS.md`, this log, seven consolidated PDFs.
- **Tests and validation:** Backend suite **44 passed with no warnings**; Ruff passed; strict mypy passed (12 modules); `pip check` found no broken requirements; `pip-audit` found no known vulnerabilities; frontend production build passed; Playwright Chromium **4 passed** against live API/isolated SQLite. Alembic round trip verified by test.
- **Issues / risks:** Docker/PostgreSQL/Neon and hosted CI remain unverified; Neon credential rotation still requires the owner. Graphical Mermaid rendering, manual PDF layout/accessibility review and factory acceptance remain outstanding.
- **Next:** Pause at 55%; wait for explicit approval before work toward 60%.

## 2026-12-11 - 50% checkpoint: concurrent process-write recovery

- **Stage:** Stages 4, 6 and 11.
- **Work completed:** Added retry-safe concurrent semantics for process measurement ingestion, operator association create/replay, and retraction. Exact retries return the persisted state; conflicting source payloads or reasons return 409; transient database contention returns retryable 503. Retraction performs a conditional active-state transition and emits its audit event only for the winner. Added selected process-context refresh/retry in the UI, preserving the distinction between a committed association and a failed follow-up read.
- **Files changed:** `backend/src/forgesight/api.py`, `backend/tests/test_measurements.py`, `frontend/src/App.tsx`, `frontend/e2e/workspace.spec.ts`, API/testing/user guide/M1/audit documents, `PROJECT_PROGRESS.md`, this log, seven consolidated PDFs.
- **Tests and validation:** Backend suite **41 passed**; Ruff passed on backend source/tests; strict mypy passed (12 modules); frontend production build passed; Playwright Chromium **4 passed** against live API and isolated SQLite, including an aborted association-context read followed by successful Retry. One Starlette TestClient/httpx deprecation warning remains. Documentation PDFs were regenerated and artifact-checked after verification.
- **Issues / risks:** Docker/PostgreSQL/Neon and hosted CI remain unverified; Neon credential rotation still requires the owner. Graphical Mermaid rendering, manual PDF layout/accessibility review and factory acceptance remain outstanding.
- **Next:** Pause at 50%; wait for explicit approval before work toward 55%.

## 2026-12-11 - 45% checkpoint: API failure recovery and concurrent idempotency

- **Stage:** Stages 4, 6 and 11.
- **Work completed:** Normalized frontend HTTP/network errors, including validation response details and a clear API-unreachable message. Workspace refresh is partial: each source failure clears its own stale state and is reported; inspection and workstation views show unavailable states and retry controls. Health polling clears cached workspace records during API/database outages and refreshes current data on recovery. Writes distinguish a saved action from a failed follow-up refresh; failed workstation creation preserves form input. Exact inspection retries return 200, and database persistence errors roll back and remove uncommitted media before returning a safe 503 retry instruction.
- **Files changed:** `frontend/src/api.ts`, `frontend/src/App.tsx`, `frontend/src/styles.css`, `frontend/e2e/workspace.spec.ts`, `backend/src/forgesight/api.py`, `backend/tests/test_api.py`, API/testing/M1/user-guide/audit documentation, `PROJECT_PROGRESS.md`, this log, seven consolidated PDFs.
- **Tests and validation:** Backend suite **39 passed**; one existing Starlette TestClient/httpx deprecation warning. Ruff passed; strict mypy passed for 12 modules; frontend production build passed. Playwright Chromium **4 passed** against live FastAPI and isolated SQLite, with one intentional inspection-list network abort verifying stale-row clearing and successful retry. The concurrent exact-upload test passed five consecutive standalone runs, each retaining one DB row and one image file. Database-down health test returns 503. npm audit: zero vulnerabilities. pip-audit: no known vulnerabilities. `git diff --check` passed before final documentation updates.
- **Issues / risks:** Docker/PostgreSQL/Neon and hosted CI remain unverified; Neon credential rotation still requires the owner. Graphical Mermaid rendering, manual PDF page-layout review, manual accessibility review and factory acceptance remain outstanding. The Starlette/httpx deprecation warning remains.
- **Next:** Pause at 45%; wait for explicit approval before the 50% slice.
## 2026-12-11 - 40% checkpoint: dynamic inspection operations and consolidated documentation

- **Stage:** Stages 1, 4, 6 and 11.
- **Work completed:** Added tenant-scoped database search, typed status/workstation filters, stable sorting, total counts and offset pagination for inspections. Added grouped status summary and DB-aware health check. Dashboard totals now use the summary API; the health indicator refreshes every 15 seconds and reports API/database unavailability. Added responsive inspection controls and E2E coverage. Audited production UI/backend source for mock responses, hardcoded business metrics, fake records and production fixture imports; none found in audited paths. Added a user guide and replaced individual generated chapter PDFs with seven consolidated PDFs from the central Chromium renderer.
- **Files changed:** Backend API/schemas/tests; React API, types, workspace, styles and E2E suite; `scripts/render_docs.py`; `docs/User_Guide.md`, documentation index/audit/inventory/M1 report; root README; `PROJECT_PROGRESS.md`; this log; seven consolidated PDF outputs. Prior removal of broad `docs` ignore remains.
- **Tests and validation:** Backend `pytest backend/tests -q`: **37 passed**, one existing Starlette/httpx deprecation warning. Ruff: passed. Strict mypy: passed (12 modules). Frontend production build: passed. Playwright Chromium: **4 passed** against live FastAPI and isolated SQLite, including inspection search/filter/sort/pagination, associations and mobile. axe checks passed on covered screens. `scripts/render_docs.py`: produced exactly seven valid PDFs above 1.5 KB; temporary HTML and obsolete generated chapter files were removed after validation.
- **Issues / risks:** Graphical Mermaid rendering and representative manual PDF visual review are still pending. Docker is unavailable; Neon credential rotation/project linking remains external and unverified. No dataset/site acceptance is available. TestClient/httpx warning remains.
- **Next:** Pause at 40% and wait for explicit user approval before implementing the 45% slice.
## 2026-12-10 â€” Stage 0 discovery and Stage 2 planning

- **Work completed:** Re-read `Prompt.txt`, inventoried the repository and current documents, checked for repository-local instructions, and queried installed development tools and Python modules. Created a persistent project tracker.
- **Files changed:** `PROJECT_PROGRESS.md`, `DEVELOPMENT_LOG.md`, `docs/Project_Inventory.md`, ADRs to follow.
- **Commands executed:** `Get-ChildItem`, `rg --files`, `python --version`, Node/npm version checks, Python module availability inspection, Docker command lookup.
- **Tests:** None. No application code existed at inspection time.
- **Results:** Python 3.11.9, Node 26.13.1, npm 11.20.0, pytest and Pillow present; FastAPI, SQLAlchemy, Torch, OpenCV, Docker absent. npm PowerShell shim is blocked by execution policy; `npm.cmd` works. No AGENTS.md found.
- **Issues:** No Git metadata in workspace; Docker unavailable. External package network access not yet verified. Industrial data and system integration not supplied.
- **Decisions:** No third-party AI API key will be required for M1. Use free/local CPU-capable inference first; verify commercial license for any dataset before acquisition. Maintain advisory-only results and no OT write path.
- **Next:** Record ADRs and build initial backend/frontend/data scaffolding, then run tests and record actual results.

## 2026-12-10 â€” M1 implementation and dependency hardening

- **Work completed:** Implemented the authenticated backend, SQLite/Alembic schema, image ingestion and review flow, fixed-view baseline, provenance-aware dataset/evaluation CLI, React review UI, environment examples, CI and Compose deployment files. Corrected dataset workflow examples to include required provenance arguments. Updated the project tracker and implementation report.
- **Files changed:** Backend package and tests, frontend app/build files, migration/configuration, `.env*.example`, Docker/Compose/CI files, README, `PROJECT_PROGRESS.md`, `docs/M1_Implementation_Report.md`, `docs/Environment_Setup_Guide.md`, and dependency lock.
- **Verification:** 16 backend tests pass with 81% line coverage; Ruff passes; strict mypy passes for 12 source modules; frontend TypeScript/Vite build passes; SQLite migration upgrade/downgrade/re-upgrade passed; npm audit previously reported zero vulnerabilities.
- **Security audit:** First `pip-audit` pass found vulnerable Pillow, pytest, pip and setuptools versions. Upgraded Pillow to 13.0.0, pytest to 9.2.0, pip to 26.3.1 and setuptools to 84.2.1; the subsequent audit reported no known vulnerabilities.
- **Warning:** Starlette reports that its TestClient integration with `httpx` is deprecated and recommends `httpx2`; the current test suite still passes. Track a compatible dependency migration.
- **Limitations:** Docker is not installed, no browser-level test was run, and no rights-reviewed real dataset or factory pilot was available. No industrial accuracy or deployment readiness is claimed.
- **Next:** Add UI/browser tests, increase negative-path and CLI coverage, refresh the full generated documentation set, and pursue a Docker-capable deployment verification environment.
- **Verification update:** Added CLI integration coverage for rights gating, manifest generation, model training and held-out evaluation. Backend suite is now 18 passing tests at 90% line coverage; Ruff and strict mypy still pass. Frontend production build passes. All 21 generated PDFs have valid PDF headers and exceed 1 KB.
- **Final checks:** Latest `pip-audit` reports no known vulnerabilities; latest `npm audit --audit-level=high` reports zero vulnerabilities. Regenerated the M1 report and documentation audit PDFs after their evidence updates.

## 2026-12-10 â€” Stage 6 browser workflow verification

- **Work completed:** Added Playwright Chromium end-to-end UI tests for rejected API-key feedback and the happy-path workstation registration â†’ inspection upload â†’ human review flow. Added the browser suite to CI and documented local execution. Updated test strategy, M1 acceptance evidence, progress and audit documentation.
- **Files changed:** `frontend/package.json`, `frontend/package-lock.json`, `frontend/playwright.config.ts`, `frontend/e2e/workspace.spec.ts`, `.github/workflows/ci.yml`, README, progress/log and testing/audit/M1 reports.
- **Tests:** `npm run test:e2e -- --workers=1` â€” 2 passed in real Chromium. API responses were stubbed, so live browser-to-backend integration remains unverified. `npm run build` passes.
- **Security:** npm install reported zero vulnerabilities for the added test dependency; the subsequent `npm audit --audit-level=high` run found zero vulnerabilities.
- **Issues:** First test run exposed a missing Playwright headless-shell download and then an ambiguous locator; switched to installed full Chromium and narrowed the assertion. Both tests now pass.
- **Next:** Regenerate updated report PDFs and expand live API browser testing, frontend accessibility, error/offline behavior and usability review.
- **Follow-up:** Extended Playwright with a real browser â†’ FastAPI â†’ temporary SQLite test. The actual endpoint rejected malformed PNG checksum data with an unhandled `SyntaxError`; API now returns a controlled 422 and a regression test covers it. Backend suite is now 19 passing tests at 90% coverage. Four browser checks pass, including live stack and 390px viewport checks. Added a runner that cleans up the API and Vite processes on Windows and Linux.
- **Accessibility follow-up:** Added axe-core scans for WCAG 2.1 A/AA and corrected low-contrast supporting text found on login, overview, workstations, inspections and detail screens. All scanned states now pass; manual screen-reader, keyboard and visual review is still needed.
- **Viewport and documentation:** Added a 390px mobile viewport/overflow check; all 4 Playwright checks and the production build pass. Latest npm audit reports 0 vulnerabilities. Refreshed all 21 documentation PDFs; each has a valid PDF header and is larger than 1 KB.
- **Reproducibility:** `npm ci` installed from the lockfile; the subsequent 4-browser-test suite, production build and `npm audit --audit-level=high` all passed. The clean Python lockfile verification is recorded in the follow-up below; hosted CI remains outstanding.
- **Python clean-room verification:** Installed all 69 pinned requirements in a temporary venv, installed the package without changing dependencies, and reran 19 tests (90% coverage), Ruff, strict mypy and pip-audit. All passed; no known vulnerabilities. The temporary venv was removed afterward. Only hosted CI execution remains unverified.

## 2026-12-10 â€” Stage 4 process measurement capture

- **Work completed:** Added authenticated read-only process measurement POST/list routes, source-preserving storage for decimal value text, unit, timestamp text, source system/event ID and quality flag, scoped idempotency, audit records, event-time listing and a late-arrival indicator. Added a versioned Alembic migration and updated API/database/traceability/M1 documentation.
- **Safety behavior:** Require a timezone-bearing ISO timestamp and finite bounded decimal string. Preserve unknown/source-reported quality without converting units or claiming engineering validity; responses expose unit unverified and clock/range/assessment not assessed. No OT write path was introduced.
- **Tests:** Full backend suite: 26 passed, 89% line coverage. Ruff passed for backend source/tests and new migration; strict mypy passed for all 12 source modules. SQLite Alembic upgrade, downgrade to base and re-upgrade completed successfully. One existing Starlette TestClient/httpx deprecation warning remains.
- **Limitations:** No customer unit registry, clock tolerance, plausible ranges, sensor feed or concurrency testing is available. Late-arrival status is advisory under concurrent ingestion. PostgreSQL runtime remains unverified.
- **Next:** Add contract/migration concurrency coverage and only activate engineering assessment after site-reviewed mapping and tolerance rules are supplied; then build process/inspection joining for predictive quality.

## 2026-12-10 â€” Stage 6 process context in inspection review

- **Work completed:** The inspection detail view now fetches and displays the selected workstation's recent process measurements, preserving the source timestamp/value/unit/quality in the UI and flagging late arrivals. It clearly states these are asset-level references, not a batch or inspection-window join, and shows unit/clock/range assessment as unverified or not assessed.
- **Files changed:** `frontend/src/types.ts`, `frontend/src/api.ts`, `frontend/src/App.tsx`, `frontend/src/styles.css`, `frontend/e2e/workspace.spec.ts`, README, test strategy, M1 report, progress tracker and this log.
- **Verification:** `npm.cmd run build` passed. `npm.cmd run test:e2e` passed all 4 Chromium cases, including a live browser â†’ FastAPI â†’ temporary SQLite reading ingestion and display flow. axe WCAG 2.1 A/AA checks pass on the expanded inspection detail state at desktop and 390px mobile widths; the mobile page has no horizontal overflow. The backend suite remains at 26 passing tests, Ruff and strict mypy passed in the preceding verification.
- **Limitations:** No automatic batch/time correlation is performed. A same-asset reading is contextual only; clock offset, unit meaning and engineering range need reviewed site configuration before correlation or scoring.
- **Next:** Define a traceable process/inspection association contract with explicit missingness and conservative behavior, then validate it with approved sample mappings when available.

## 2026-12-11 â€” Explicit measurement-to-inspection associations

- **Work completed:** Added tenant/workstation-scoped association and retraction endpoints, persisted association basis/reasons/actor/status, append-only audit actions, same-asset validation, idempotent exact replay, and UI actions/history. Associations require an operator assertion and remain excluded from engineering assessment; no timestamp or batch inference is performed.
- **Database:** Added `process_measurement_associations` and Alembic revision `4aa8cb55d9fe`, with unique-pair and status/basis constraints. SQLite upgrade â†’ downgrade base â†’ upgrade head passed.
- **Tests:** Backend suite: **30 passed**, **90% coverage**; Ruff and strict mypy pass. Frontend build passes. All **4 Chromium tests** pass against the live API/temporary SQLite service with runtime-generated IDs and no stubbed responses or seeded fake records; coverage includes association/retraction, axe accessibility checks and 390px mobile detail overflow.
- **Files changed:** Backend model/schema/API/tests/migration; frontend API/types/detail workflow/styles/e2e tests; README, API and database specs, traceability, testing and M1 docs, project progress and generated PDFs.
- **Limitations:** `operator_asserted` is a human assertion, not verified part genealogy, temporal alignment or a validated process-quality label. Site-defined evidence and OT/source integration remain future gates.
- **Next:** Add source-genealogy and time-window link bases only after approved site contracts; continue predictive trend work with explicit missingness and no unsupported scoring.
- **Updated test policy:** Removed the former Playwright API stubs to satisfy the no-mocked-data requirement. Browser tests now exercise only the actual FastAPI/SQLite flow; generated image bytes are test upload input, not product or model-training data.

## 2026-12-11 â€” Live API browser verification and test data isolation

- **Work completed:** Verified the Playwright runner uses an isolated temporary database/media/model directory, shuts down its API and Vite child processes, validates the resolved cleanup path is inside the OS temp directory, then removes the dedicated test directory. Re-ran frontend build and live API browser suite.
- **Tests:** `npm.cmd run build` passed. `npm.cmd run test:e2e` passed all 4 Chromium cases (17.5s); logs show dynamic asset/measurement/association records were created through the real API, with no API stubs. Runner exited 0.
- **Results:** Browser records are generated at runtime and isolated; no persistent test database/media is intentionally written to project storage by this runner. Existing historical test artifacts were not removed.
- **Neon request from project brief:** Reviewed as a deployment requirement, but external project linking was not performed. No Neon integration tool or credentials are connected in this workspace; do not claim the referenced Neon project is linked. Next define safe connection configuration and verify against an authorized database when available.
- **Next:** Configure and verify PostgreSQL/Neon only after the exposed credential has been rotated and an authorized connection path is available; continue the staged roadmap and keep project completion at 36%.

## 2026-12-11 â€” Neon setup documentation and example-secret cleanup

- **Work completed:** Added Neon connection and migration setup guidance, marked the named Neon project as unlinked/unverified, and updated API-key/deployment docs. Replaced credential-shaped `DATABASE_URL` values in all checked-in environment examples with local SQLite defaults or secret-manager placeholders. Official Neon connection and pooler docs were consulted.
- **Security:** The example files contained a credential-shaped database URL. It has been removed from the examples. Treat the exposed database credential as compromised and rotate/revoke its role password in Neon before using the project; this workspace has no Neon management connection, so rotation was not performed. The value was not tested.
- **Documentation:** Re-rendered Markdown HTML and regenerated all 21 PDFs with Playwright Chromium; all PDF signatures and sizes validated. The first Edge headless export attempt failed due to an unusable GPU process; it was not treated as a pass.
- **Tests:** Frontend production build passed; all 4 live API Playwright tests passed. No PostgreSQL/Neon runtime test was run.
- **Next:** Rotate the exposed Neon role credential, then provide an authorized connection/configuration channel if remote linking and PostgreSQL integration verification are to proceed. Continue staged implementation; project remains 36% complete.

## 2026-12-11 - Cookie write CSRF protection (35% checkpoint)

- **Work completed:** Bound a random CSRF token into the signed session; set a same-site readable CSRF cookie; require matching cookie/header for authenticated state-changing requests; reject supplied browser origins outside the exact configured CORS allowlist; delete the CSRF cookie on logout. Updated the React API client, CORS header list and live API browser test helper.
- **Tests:** Backend: 31 passed, 1 existing Starlette/httpx deprecation warning. Ruff passed. Strict mypy passed across 12 backend modules. Frontend production build passed. Playwright: 4 passed against the live API and isolated SQLite, with runtime-generated IDs and no stubbed responses. First E2E rerun failed because a direct browser test request omitted the new token; the test now sends the actual session token and the full suite passes.
- **Security limits:** CSRF/origin enforcement does not replace OIDC, per-user RBAC, login throttling, security review or PostgreSQL validation. Origin is checked when supplied; all authenticated writes require the session-bound token.
- **Progress gate:** Replaced the prior non-gated 36% estimate with the 35% checkpoint under the supplied 5% milestone policy. Implementation stops here pending explicit approval to proceed toward 40%. Removed the broad `docs` ignore rule so the documentation deliverables are visible to source control.
- **Next:** At 40%, consolidate documentation into the seven required PDFs, audit production code for static/fabricated business data, and implement/verify the next dynamic workflow slice. Neon rotation/linking and Docker/PostgreSQL runtime remain external blockers.

- **Work completed:** Built the API with `backend/requirements.lock`; extended CI deployment smoke to execute PostgreSQL Alembic upgrade/downgrade/re-upgrade before authenticated API/web workflows and restart persistence checks. Configured the Neon CLI project link without changing the Python/SQLAlchemy architecture. Removed a credential-bearing URL from tracked examples/docs and changed the example to local SQLite; `.env.local` remains ignored.
- **Tests and validation:** **76 backend tests passed**; Ruff, strict mypy (14 source files), `pip check`, frontend production build and all four Playwright flows passed. The locked local Compose stack passed PostgreSQL migration round trip, Nginx/API health, authenticated asset/image/review workflow, logout/revocation, and persistence across PostgreSQL/API restarts. Temporary containers, volumes, credentials and smoke state were removed.
- **Issues / risks:** Hosted CI has not run. Neon CLI linking is configured, but DNS resolution to the branch endpoint failed during the migration attempt; no migration was applied. Rotate the role password if the exposed example was shared or pushed, then verify with fresh credentials. Production TLS, backup/recovery, identity, security and industrial acceptance remain open.
- **Next:** Pause at 95%; wait for explicit approval before continuing toward 100%.
