# ForgeSight AI - Project Progress

**Overall completion: 95% (verified 5% checkpoint; early prototype, not production ready)**
**Current stage:** Stage 12 - deployment readiness
**Current task:** 95% checkpoint verified; implementation paused pending explicit approval to continue toward 100%
**Last updated:** 2026-12-11 (Asia/Calcutta)

## Milestone gate

- Last verified checkpoint: **95% (11 December 2026)**.
- Next checkpoint: **100%**. Work pauses at 95%; continue only after explicit user approval.
- The 90% to 95% deployment verification slice is complete against a local PostgreSQL Compose stack; hosted workflow execution and production acceptance remain pending.
- Progress represents integrated and verified capabilities, not generated files. The 100% state requires all acceptance criteria and deployment verification.

## Stage checklist

| Stage | Status | Evidence and remaining work |
|---|---|---|
| 0 - Discovery and planning | COMPLETED | Inventory, constraints, risks and roadmap are recorded in `docs/Project_Inventory.md`. |
| 1 - Documentation foundation | IN_PROGRESS | Requirements, stories, traceability, architecture, research, setup, testing, operations and user guide exist; seven consolidated PDFs are generated. Diagram rendering, visual QA and pilot-specific requirements remain. |
| 2 - Architecture and technology | BASELINE RECORDED | Initial ADRs cover application, database/media, advisory boundary and provenance. Decisions remain provisional pending pilot evidence. |
| 3 - Repository and environment setup | IN_PROGRESS | Python package/lock, React app, environment examples, migrations, Compose and CI exist. Local Compose build/runtime is verified with locked backend dependencies; hosted CI remains. |
| 4 - Core backend | IN_PROGRESS | Authenticated API includes scoped CRUD, source-preserving readings, tenant-bound signed sessions with persistent immediate logout revocation, CSRF/origin checks, database-backed inspection query/summary and health, and concurrent retry-safe writes. Local PostgreSQL runtime is verified; enterprise identity and Neon runtime remain. |
| 5 - Core AI/ML | IN_PROGRESS | Fixed-view CPU baseline, provenance validator and held-out metrics exist. No authorized industrial benchmark or calibrated threshold exists. |
| 6 - Frontend | IN_PROGRESS | Dynamic overview, search/filter/sort/pagination, explicit unavailable states and retry controls are integrated with the live API. Inspection detail has keyboard focus containment, Escape close, opener restoration and visible focus indication; four Chromium flows and axe checks pass. Manual screen-reader review remains. |
| 7 - Predictive intelligence | NOT_STARTED | Requires appropriate joined process/outcome data and site-approved unit, timing and range semantics. |
| 8 - Workflows | NOT_STARTED | Workflow specification exists; workflow engine and notifications are pending. |
| 9 - Enterprise capabilities | NOT_STARTED | Multi-user identity, RBAC, operations and enterprise hardening remain. |
| 10 - Advanced intelligence | NOT_STARTED | Simulation, adaptive recommendations and feedback learning await validated data and acceptance. |
| 11 - Integration and QA | IN_PROGRESS | Backend suite (76 tests), Ruff, strict mypy and `pip check` pass. PostgreSQL Compose upgrade/downgrade/re-upgrade and authenticated persistence across PostgreSQL/API restarts pass locally. Security review, performance, hosted CI and Neon runtime remain. |
| 12 - Deployment readiness | IN_PROGRESS | Local locked Compose build, PostgreSQL migration round trip, Nginx/API health, authenticated asset/media/review workflow and persistence across PostgreSQL/API restarts pass; ephemeral containers, volumes, credentials and state were removed. Hosted CI, production TLS/backup/recovery and Neon database connectivity remain unverified. |
| 13 - Final verification | NOT_STARTED | Begins after implementation and acceptance evidence exist. |

## Completed and verified

- Implemented a local FastAPI service with single-operator bootstrap authentication, signed expiring cookie sessions, audit records, asset/inspection/review APIs, bounded image validation/storage, hashing and explicit no-model behavior.
- Implemented authenticated process measurement ingestion and tenant-scoped listing with raw value/unit/timestamp/source/quality preservation, idempotency and explicit conflict behavior.
- Implemented reasoned operator-asserted measurement links to inspections, with tenant/workstation checks, audit history and explicit retraction. Links are excluded from model scoring.
- Implemented SQLite schema and Alembic history. SQLite upgrade, downgrade-to-base and re-upgrade were verified in an earlier run.
- Implemented a fixed-view 64x64 grayscale median/MAD baseline with product/station scope, artifact integrity and dataset provenance. No public dataset was acquired.
- Implemented dataset rights-gated validation, exact cross-split duplicate checks and held-out evaluation tooling.
- Implemented a React/TypeScript workspace for workstation registration, inspection evidence, process context and human review.
- Implemented tenant-scoped SQL search across source/product/batch/status/workstation, typed status and asset filters, stable sorting, total count headers, bounded pagination and grouped database summary.
- Implemented a database-backed health check; the UI refreshes API/database reachability every 15 seconds and reports unavailable state on failure.
- Added API network/HTTP error handling, partial refresh behavior, stale-record clearing, and retry states for inspection and workstation views. Successful writes remain identified as saved if the follow-up refresh fails; failed workstation registration keeps entered values.
- Exact inspection event replay returns HTTP 200; concurrent persistence failure rolls back and removes the uncommitted image before returning a retry-safe 503.
- Process measurement exact concurrent replays resolve to the persisted row; conflicts return 409 after a retry, and transient database contention returns retry-safe 503. Association creation follows the same exact-versus-conflicting identity behavior.
- Association retraction uses a conditional active-state transition; identical retries return 200, conflicting reasons return 409, and concurrent requests write one retraction audit event.
- Added an explicit process-context retry control. If the association write succeeds but its follow-up read fails, the UI reports that it was saved, clears potentially stale readings/links and allows reloading from the API.
- Added database commit-failure/retry coverage for measurement ingestion and association creation/retraction; unchanged retries succeed without partial rows or duplicate audit events.
- Automated Alembic upgrade → downgrade-to-base → re-upgrade against a temporary SQLite database, including the process tables and foreign keys.
- Replaced the legacy test-only `httpx` dependency with Starlette's supported `httpx2` client; pinned its dependency set in `requirements.lock`. Added Alembic path separator configuration. Backend verification is warning-free.
- OpenAPI now documents replay, conflict, missing-resource and transient-service response codes for inspection and process-context writes; contract tests verify those responses and the measurement request schema.
- Baseline training CLI now requires a `train`/`training` split and `normal`/`good` folder, preventing an ordinary `test/normal` or `evaluation/good` path from being used as fitting input. Added negative tests for held-out paths and the actual explicit rights-review gate.
- Inspection detail dialogs now focus the close action on open, contain Tab/Shift+Tab focus, close on Escape and restore focus to the opener. Added a persistent `:focus-visible` outline and browser checks for these behaviors.
- Visually reviewed 1280×720 desktop and 390×844 mobile inspection detail screenshots; no overlap was observed in those states. This is targeted visual evidence, not a full manual accessibility or PDF review.
- Added database-unavailable health behavior and integration coverage for concurrent identical image submissions; database uniqueness ensures one persisted inspection and image.
- Audited frontend/backend production source paths: no mock API responses, static business metrics, fabricated records or production fixture imports were found. Test-generated values remain in dedicated tests and the isolated E2E runner.
- Added a user guide and centralized renderer. Exactly seven consolidated category PDFs are generated in `docs/pdf`; temporary HTML and obsolete chapter-level exports are removed after successful generation.
- Latest backend verification: **49 tests passed**. Ruff passed on backend source/tests and strict mypy passed across 12 backend modules. `pip check` found no broken requirements and `pip-audit` found no known vulnerabilities at the previous checkpoint.
- Latest frontend verification: TypeScript/Vite production build passed; **four Playwright Chromium tests passed** against live API and isolated SQLite, including search/filter/sort/paging, inspection-list and association-read aborts with retry, Enter-key retry from the process-context error state, review, measurement associations and mobile flow. IDs are generated per run; no API responses are stubbed.
- axe-core WCAG 2.1 A/AA automated checks pass on exercised key screens; Playwright verifies dialog keyboard operation. Screen-reader review and broader manual visual/responsive review remain.
- Seven generated PDFs have valid PDF signatures and exceed the renderer's 1.5 KB minimum. Chromium export passed. Graphical Mermaid rendering and representative manual page-layout review remain incomplete.
- Added an OpenAPI contract inventory covering every implemented API path and HTTP method, with explicit documented response-code assertions per operation. Evaluation CLI tests now reject both missing model artifacts and empty held-out evaluation splits without writing a report.
- Expanded the live browser workflow to run axe on the saved-but-refresh-failed process context state and activate its retry control with Enter. The new error-state scan found and corrected insufficient contrast in the review disclaimer; all four browser flows now pass with the expanded check.
- Latest 65% verification: **49 backend tests passed**; Ruff and strict mypy passed across 12 modules. Frontend TypeScript/Vite production build passed; all four live-API Playwright flows passed, including WCAG 2.1 A/AA checks on the process-context error state and keyboard retry.
- Protected API operations now expose the signed session-cookie security scheme, 401 session errors, and state-changing route CSRF cookie/header requirements with 403 outcomes. OpenAPI adds invalid-login, database-health, duplicate-asset and not-found resource outcomes. Six protected read routes have integration checks for missing sessions; public health and login remain public.
- Latest 70% verification: **55 backend tests passed**; Ruff and strict mypy passed across 12 backend modules. The full OpenAPI contract test covers every implemented path/method, session and CSRF declarations and shared errors. Browser and production build verification remain valid from the immediately preceding checkpoint; no frontend code changed in that slice.
- Added tenant-bound session claims and the `revoked_sessions` persistence model/migration. Logout commits the revocation marker and audit event before clearing cookies; protected routes reject copied revoked cookies. Session-store failure returns 503, login avoids issuing cookies if audit/pruning fails, and expired markers are cleaned up on successful login.
- Added tests for cookie replay after logout, cross-tenant session reuse, auth-state write/query outages, Alembic upgrade/downgrade/re-upgrade of the revocation table, decimal precision/magnitude boundaries, and concurrent logout. The suite now contains **62 passing backend tests**; Ruff and strict mypy pass. The concurrent logout case passed five consecutive runs. Frontend production build and all four live-API browser flows were rerun successfully against the updated authentication dependency.
- Added a spawned Python-process integration test: one app instance logs out a session against shared SQLite, and a separate app instance immediately rejects the copied cookie. Tightened measurement timestamp syntax to RFC 3339 with at most six fractional digits, matching database microsecond precision and preventing silent precision truncation in event ordering.
- Generated the complete Alembic upgrade SQL through PostgreSQL's offline dialect. This confirms migration compilation only; local checks found no PostgreSQL server, `psql`, or Docker, so PostgreSQL runtime and transaction behavior remain unverified.
- Latest 80% verification: **64 backend tests passed**; Ruff and strict mypy passed across 12 backend modules; `pip check` found no broken requirements. Frontend production build and all four live-API Playwright tests passed. Seven PDFs were regenerated and signature-checked; `git diff --check` passed.
- Added an integration test for revocation-marker cleanup: login deletes expired markers but keeps unexpired markers. Existing injected database failures verify explicit 503 behavior for protected session validation and no false success on failed login/logout state persistence.
- Latest 85% verification: **65 backend tests passed**; Ruff and strict mypy passed across 12 backend modules; `pip check` found no broken requirements. The full API suite passes; PostgreSQL remains offline-compile-only because the service/client tools are unavailable.
- Added `forgesight backup-local`, `verify-local-backup`, and `restore-local-backup` for persistent SQLite workspaces. The ZIP includes an online database snapshot and STORAGE_PATH media, a SHA-256 manifest, and SQLite integrity verification. Restore requires a new target directory; archives and targets are never overwritten. PostgreSQL is rejected with explicit `pg_dump` guidance.
- Latest 90% verification: backend suite **68 passed**; Ruff, strict mypy and `pip check` pass. Tests cover database/media round-trip, archive tampering and refusal to place backups inside STORAGE_PATH. Docker and `psql` are absent and localhost port 5432 is closed; PostgreSQL backup/recovery and production retention remain unverified.
- Added a GitHub Actions Compose smoke job using ephemeral CI-only credentials. It builds both deployment images, waits for PostgreSQL/API/web startup, checks web delivery, database health, login, asset CRUD, image upload/retrieval hash, human review, and logout. It then restarts PostgreSQL and the API and verifies that database rows, the review audit event, image bytes, and revoked-session state survive. This job has not run on hosted CI yet; do not count PostgreSQL/container behavior as verified until its run succeeds.
- Tightened production startup requirements: PostgreSQL only with required TLS and host/database, non-debug operation and exact HTTPS browser origins; placeholder/malformed URLs are rejected. Standard `postgresql://` URLs now map to the installed psycopg v3 driver for runtime and Alembic. Seven focused configuration/URL tests pass.
- Latest 95% regression: backend suite **76 passed**; Ruff and strict mypy pass across 14 source files; `pip check`, frontend production build and all four live-API Playwright flows pass. Locked Docker Compose build and full local PostgreSQL migration round trip (upgrade, downgrade, re-upgrade), Nginx/API health, authenticated asset/media/review flow, and persistence across PostgreSQL/API restarts pass. Hosted CI and live Neon connectivity remain pending.

## Failed tests and technical issues

- No unresolved failing test at this checkpoint. Earlier verification runs exposed a misplaced E2E assertion, an ambiguous locator, and a contrast issue on the loading state; these were corrected and the full four-test browser suite passed.
- No unresolved failing test or backend warning at this checkpoint. Playwright prints a benign Node `NO_COLOR`/`FORCE_COLOR` environment warning.
- Latest `npm audit --audit-level=high` reports zero vulnerabilities; latest `pip-audit --skip-editable --cache-dir .pip-audit-cache` reports no known vulnerabilities. Repeat both before release as advisory databases change.

## Pending tasks

- [ ] Add consumer-generated contract checks and complete security review, including enterprise identity, rate limits and penetration testing.
- [ ] Add reviewed plant unit mappings, source clock tolerances and parameter ranges before marking readings assessed or using them predictively; obtain representative source clocks and precision requirements before widening timestamp limits.
- [ ] Expand offline/error browser coverage; complete manual responsive and screen-reader review with assistive technology.
- [ ] Run hosted CI and verify production deployment network/secrets; local locked Compose/PostgreSQL migration/runtime and persistence gates pass.
- [ ] Acquire rights-reviewed intended-use data; run reproducible per-category model evaluation, threshold calibration and target-device latency/memory study with quality-owner criteria.
- [ ] Implement predictive quality, full process context, workflow automation, enterprise identity/RBAC, integration adapters and operational observability.
- [ ] Render Mermaid diagrams graphically, complete visual PDF review, detailed OpenAPI/contract validation and requirement traceability.
- [ ] Rotate the Neon role password if repository/history was shared, then verify Neon connectivity/migrations using fresh credentials.

## Blocked / external dependencies

- Docker Compose and PostgreSQL were verified locally using elevated Docker access. Hosted CI has not run.
- Neon CLI project linking is configured, but the branch endpoint could not resolve from this host during the migration check; no Neon migration was applied. Rotate the exposed example credential if shared and use fresh credentials before live verification.
- No rights-reviewed production dataset, factory line, camera/sensor feed, MES/QMS credentials or pilot sponsor input is available.
- `.git` is read-only under current workspace permissions, so changes cannot be committed locally.

## Current limitations and risks

- The prototype is advisory only; it has no PLC or machine-control path and is not validated for production quality disposition.
- Authentication is one shared bootstrap key, not OIDC/MFA/RBAC. Tenant scope is one configured tenant per app instance.
- The baseline assumes aligned images and stable lighting; its threshold is generic and uncalibrated.
- Same-asset process readings are not automatically joined to an inspection batch/time window; units, clocks and ranges remain unassessed.
- Hosted CI, Neon runtime, PostgreSQL/production backup/recovery and factory acceptance are unverified. Local PostgreSQL/Compose behavior and SQLite recovery are tested, but no site retention target or RPO/RTO has been approved.

## Next action

95% checkpoint is verified; pause here for explicit approval before continuing toward 100%. Hosted CI, fresh-credential Neon runtime/migration verification, production recovery and site acceptance remain. Do not infer plant genealogy or time-window rules without approved site semantics.
