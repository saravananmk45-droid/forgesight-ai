# ForgeSight AI — Development Log

## 2026-12-10 — Stage 0 discovery and Stage 2 planning

- **Work completed:** Re-read `Prompt.txt`, inventoried the repository and current documents, checked for repository-local instructions, and queried installed development tools and Python modules. Created a persistent project tracker.
- **Files changed:** `PROJECT_PROGRESS.md`, `DEVELOPMENT_LOG.md`, `docs/Project_Inventory.md`, ADRs to follow.
- **Commands executed:** `Get-ChildItem`, `rg --files`, `python --version`, Node/npm version checks, Python module availability inspection, Docker command lookup.
- **Tests:** None. No application code existed at inspection time.
- **Results:** Python 3.11.9, Node 26.13.1, npm 11.20.0, pytest and Pillow present; FastAPI, SQLAlchemy, Torch, OpenCV, Docker absent. npm PowerShell shim is blocked by execution policy; `npm.cmd` works. No AGENTS.md found.
- **Issues:** No Git metadata in workspace; Docker unavailable. External package network access not yet verified. Industrial data and system integration not supplied.
- **Decisions:** No third-party AI API key will be required for M1. Use free/local CPU-capable inference first; verify commercial license for any dataset before acquisition. Maintain advisory-only results and no OT write path.
- **Next:** Record ADRs and build initial backend/frontend/data scaffolding, then run tests and record actual results.

## 2026-12-10 — M1 implementation and dependency hardening

- **Work completed:** Implemented the authenticated backend, SQLite/Alembic schema, image ingestion and review flow, fixed-view baseline, provenance-aware dataset/evaluation CLI, React review UI, environment examples, CI and Compose deployment files. Corrected dataset workflow examples to include required provenance arguments. Updated the project tracker and implementation report.
- **Files changed:** Backend package and tests, frontend app/build files, migration/configuration, `.env*.example`, Docker/Compose/CI files, README, `PROJECT_PROGRESS.md`, `docs/M1_Implementation_Report.md`, `docs/Environment_Setup_Guide.md`, and dependency lock.
- **Verification:** 16 backend tests pass with 81% line coverage; Ruff passes; strict mypy passes for 12 source modules; frontend TypeScript/Vite build passes; SQLite migration upgrade/downgrade/re-upgrade passed; npm audit previously reported zero vulnerabilities.
- **Security audit:** First `pip-audit` pass found vulnerable Pillow, pytest, pip and setuptools versions. Upgraded Pillow to 13.0.0, pytest to 9.2.0, pip to 26.3.1 and setuptools to 84.2.1; the subsequent audit reported no known vulnerabilities.
- **Warning:** Starlette reports that its TestClient integration with `httpx` is deprecated and recommends `httpx2`; the current test suite still passes. Track a compatible dependency migration.
- **Limitations:** Docker is not installed, no browser-level test was run, and no rights-reviewed real dataset or factory pilot was available. No industrial accuracy or deployment readiness is claimed.
- **Next:** Add UI/browser tests, increase negative-path and CLI coverage, refresh the full generated documentation set, and pursue a Docker-capable deployment verification environment.
- **Verification update:** Added CLI integration coverage for rights gating, manifest generation, model training and held-out evaluation. Backend suite is now 18 passing tests at 90% line coverage; Ruff and strict mypy still pass. Frontend production build passes. All 21 generated PDFs have valid PDF headers and exceed 1 KB.
- **Final checks:** Latest `pip-audit` reports no known vulnerabilities; latest `npm audit --audit-level=high` reports zero vulnerabilities. Regenerated the M1 report and documentation audit PDFs after their evidence updates.

## 2026-12-10 — Stage 6 browser workflow verification

- **Work completed:** Added Playwright Chromium end-to-end UI tests for rejected API-key feedback and the happy-path workstation registration → inspection upload → human review flow. Added the browser suite to CI and documented local execution. Updated test strategy, M1 acceptance evidence, progress and audit documentation.
- **Files changed:** `frontend/package.json`, `frontend/package-lock.json`, `frontend/playwright.config.ts`, `frontend/e2e/workspace.spec.ts`, `.github/workflows/ci.yml`, README, progress/log and testing/audit/M1 reports.
- **Tests:** `npm run test:e2e -- --workers=1` — 2 passed in real Chromium. API responses were stubbed, so live browser-to-backend integration remains unverified. `npm run build` passes.
- **Security:** npm install reported zero vulnerabilities for the added test dependency; the subsequent `npm audit --audit-level=high` run found zero vulnerabilities.
- **Issues:** First test run exposed a missing Playwright headless-shell download and then an ambiguous locator; switched to installed full Chromium and narrowed the assertion. Both tests now pass.
- **Next:** Regenerate updated report PDFs and expand live API browser testing, frontend accessibility, error/offline behavior and usability review.
- **Follow-up:** Extended Playwright with a real browser → FastAPI → temporary SQLite test. The actual endpoint rejected malformed PNG checksum data with an unhandled `SyntaxError`; API now returns a controlled 422 and a regression test covers it. Backend suite is now 19 passing tests at 90% coverage. Four browser checks pass, including live stack and 390px viewport checks. Added a runner that cleans up the API and Vite processes on Windows and Linux.
- **Accessibility follow-up:** Added axe-core scans for WCAG 2.1 A/AA and corrected low-contrast supporting text found on login, overview, workstations, inspections and detail screens. All scanned states now pass; manual screen-reader, keyboard and visual review is still needed.
- **Viewport and documentation:** Added a 390px mobile viewport/overflow check; all 4 Playwright checks and the production build pass. Latest npm audit reports 0 vulnerabilities. Refreshed all 21 documentation PDFs; each has a valid PDF header and is larger than 1 KB.
- **Reproducibility:** `npm ci` installed from the lockfile; the subsequent 4-browser-test suite, production build and `npm audit --audit-level=high` all passed. The clean Python lockfile verification is recorded in the follow-up below; hosted CI remains outstanding.
- **Python clean-room verification:** Installed all 69 pinned requirements in a temporary venv, installed the package without changing dependencies, and reran 19 tests (90% coverage), Ruff, strict mypy and pip-audit. All passed; no known vulnerabilities. The temporary venv was removed afterward. Only hosted CI execution remains unverified.

## 2026-12-10 — Stage 4 process measurement capture

- **Work completed:** Added authenticated read-only process measurement POST/list routes, source-preserving storage for decimal value text, unit, timestamp text, source system/event ID and quality flag, scoped idempotency, audit records, event-time listing and a late-arrival indicator. Added a versioned Alembic migration and updated API/database/traceability/M1 documentation.
- **Safety behavior:** Require a timezone-bearing ISO timestamp and finite bounded decimal string. Preserve unknown/source-reported quality without converting units or claiming engineering validity; responses expose unit unverified and clock/range/assessment not assessed. No OT write path was introduced.
- **Tests:** Full backend suite: 26 passed, 89% line coverage. Ruff passed for backend source/tests and new migration; strict mypy passed for all 12 source modules. SQLite Alembic upgrade, downgrade to base and re-upgrade completed successfully. One existing Starlette TestClient/httpx deprecation warning remains.
- **Limitations:** No customer unit registry, clock tolerance, plausible ranges, sensor feed or concurrency testing is available. Late-arrival status is advisory under concurrent ingestion. PostgreSQL runtime remains unverified.
- **Next:** Add contract/migration concurrency coverage and only activate engineering assessment after site-reviewed mapping and tolerance rules are supplied; then build process/inspection joining for predictive quality.

## 2026-12-10 — Stage 6 process context in inspection review

- **Work completed:** The inspection detail view now fetches and displays the selected workstation's recent process measurements, preserving the source timestamp/value/unit/quality in the UI and flagging late arrivals. It clearly states these are asset-level references, not a batch or inspection-window join, and shows unit/clock/range assessment as unverified or not assessed.
- **Files changed:** `frontend/src/types.ts`, `frontend/src/api.ts`, `frontend/src/App.tsx`, `frontend/src/styles.css`, `frontend/e2e/workspace.spec.ts`, README, test strategy, M1 report, progress tracker and this log.
- **Verification:** `npm.cmd run build` passed. `npm.cmd run test:e2e` passed all 4 Chromium cases, including a live browser → FastAPI → temporary SQLite reading ingestion and display flow. axe WCAG 2.1 A/AA checks pass on the expanded inspection detail state at desktop and 390px mobile widths; the mobile page has no horizontal overflow. The backend suite remains at 26 passing tests, Ruff and strict mypy passed in the preceding verification.
- **Limitations:** No automatic batch/time correlation is performed. A same-asset reading is contextual only; clock offset, unit meaning and engineering range need reviewed site configuration before correlation or scoring.
- **Next:** Define a traceable process/inspection association contract with explicit missingness and conservative behavior, then validate it with approved sample mappings when available.

## 2026-12-11 — Explicit measurement-to-inspection associations

- **Work completed:** Added tenant/workstation-scoped association and retraction endpoints, persisted association basis/reasons/actor/status, append-only audit actions, same-asset validation, idempotent exact replay, and UI actions/history. Associations require an operator assertion and remain excluded from engineering assessment; no timestamp or batch inference is performed.
- **Database:** Added `process_measurement_associations` and Alembic revision `4aa8cb55d9fe`, with unique-pair and status/basis constraints. SQLite upgrade → downgrade base → upgrade head passed.
- **Tests:** Backend suite: **30 passed**, **90% coverage**; Ruff and strict mypy pass. Frontend build passes. All **4 Chromium tests** pass against the live API/temporary SQLite service with runtime-generated IDs and no stubbed responses or seeded fake records; coverage includes association/retraction, axe accessibility checks and 390px mobile detail overflow.
- **Files changed:** Backend model/schema/API/tests/migration; frontend API/types/detail workflow/styles/e2e tests; README, API and database specs, traceability, testing and M1 docs, project progress and generated PDFs.
- **Limitations:** `operator_asserted` is a human assertion, not verified part genealogy, temporal alignment or a validated process-quality label. Site-defined evidence and OT/source integration remain future gates.
- **Next:** Add source-genealogy and time-window link bases only after approved site contracts; continue predictive trend work with explicit missingness and no unsupported scoring.
- **Updated test policy:** Removed the former Playwright API stubs to satisfy the no-mocked-data requirement. Browser tests now exercise only the actual FastAPI/SQLite flow; generated image bytes are test upload input, not product or model-training data.

## 2026-12-11 — Live API browser verification and test data isolation

- **Work completed:** Verified the Playwright runner uses an isolated temporary database/media/model directory, shuts down its API and Vite child processes, validates the resolved cleanup path is inside the OS temp directory, then removes the dedicated test directory. Re-ran frontend build and live API browser suite.
- **Tests:** `npm.cmd run build` passed. `npm.cmd run test:e2e` passed all 4 Chromium cases (17.5s); logs show dynamic asset/measurement/association records were created through the real API, with no API stubs. Runner exited 0.
- **Results:** Browser records are generated at runtime and isolated; no persistent test database/media is intentionally written to project storage by this runner. Existing historical test artifacts were not removed.
- **Neon request from project brief:** Reviewed as a deployment requirement, but external project linking was not performed. No Neon integration tool or credentials are connected in this workspace; do not claim the referenced Neon project is linked. Next define safe connection configuration and verify against an authorized database when available.
- **Next:** Configure and verify PostgreSQL/Neon only after the exposed credential has been rotated and an authorized connection path is available; continue the staged roadmap and keep project completion at 36%.

## 2026-12-11 — Neon setup documentation and example-secret cleanup

- **Work completed:** Added Neon connection and migration setup guidance, marked the named Neon project as unlinked/unverified, and updated API-key/deployment docs. Replaced credential-shaped `DATABASE_URL` values in all checked-in environment examples with local SQLite defaults or secret-manager placeholders. Official Neon connection and pooler docs were consulted.
- **Security:** The example files contained a credential-shaped database URL. It has been removed from the examples. Treat the exposed database credential as compromised and rotate/revoke its role password in Neon before using the project; this workspace has no Neon management connection, so rotation was not performed. The value was not tested.
- **Documentation:** Re-rendered Markdown HTML and regenerated all 21 PDFs with Playwright Chromium; all PDF signatures and sizes validated. The first Edge headless export attempt failed due to an unusable GPU process; it was not treated as a pass.
- **Tests:** Frontend production build passed; all 4 live API Playwright tests passed. No PostgreSQL/Neon runtime test was run.
- **Next:** Rotate the exposed Neon role credential, then provide an authorized connection/configuration channel if remote linking and PostgreSQL integration verification are to proceed. Continue staged implementation; project remains 36% complete.
