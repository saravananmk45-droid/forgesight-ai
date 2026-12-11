# ForgeSight AI

**Industrial visual quality intelligence — M1 local prototype**

ForgeSight AI is a decision-support platform for manufacturing quality teams. The repository now contains a runnable local slice: a FastAPI service, SQLite persistence, authenticated asset/inspection/review APIs, local image storage, a fixed-view CPU anomaly baseline, dataset validation/evaluation commands, and a React review interface.

This is an early engineering prototype. It has not been validated on a production line, does not replace an inspection plan, and must not make quality disposition or machine-control decisions. A deviation score is not a defect probability or a root-cause finding. See [project progress](PROJECT_PROGRESS.md) for verified scope and gaps.

## Product direction

The longer-term platform is intended to connect visual inspection, process context, batch-level quality trends, evidence-based investigations and human-approved workflows across stamping, body shop, paint, assembly, end-of-line and machine monitoring. Each plant requires its own validated camera/sensor data, data agreements, integration design and acceptance thresholds.

## Implemented M1 slice

- Local single-operator sign-in using a configured secret and short-lived signed HttpOnly cookie; state-changing cookie-authenticated requests require a session-bound CSRF token and configured browser origin.
- Scoped asset/workstation registration and SQLite-backed inspection/review/audit records.
- Bounded image upload validation, hashing, local storage and authenticated image retrieval.
- Idempotent retry for the same station observation and image; conflicting replay is rejected.
- Explicit `not_evaluated` path when no compatible model is available.
- CPU fixed-view median/MAD grayscale baseline scoped to a product and capture station.
- Dataset manifest validation, exact cross-split duplicate checks and held-out evaluation metrics.
- Responsive React workspace for overview, workstation registration, evidence upload and human review.
- Alembic schema migration, Python tests, Ruff, strict mypy and frontend production build.

The fixed-view model assumes aligned images and stable lighting. Its threshold is a prototype default, not a calibrated operating point. The model is intended for software/pipeline learning only until data rights, representative labels, per-defect metrics and pilot acceptance are established.

## Technology

| Layer | Current M1 choice |
|---|---|
| Backend | Python 3.11, FastAPI, Pydantic Settings, SQLAlchemy 2, Alembic |
| Local database | SQLite; PostgreSQL 16 is integrated in the locally verified Compose profile |
| Media | Local filesystem in native development; persistent volume in Compose |
| Computer vision | Pillow and NumPy CPU baseline; no external AI service or API key |
| Frontend | React, TypeScript, Vite, Lucide icons |
| Quality | pytest, Ruff, mypy, npm audit and TypeScript/Vite production build |

See [ADRs](docs/adr/) for decisions and limitations. Docker Compose builds and PostgreSQL/API/Nginx smoke behavior have been verified locally with disposable credentials and volumes; hosted CI and production operations remain separate gates.

## Quick start on Windows

Use Python 3.11 and Node.js 20.19 or newer. From the repository root:

```powershell
Copy-Item .env.development.example .env
```

Edit `.env`: replace `APP_API_KEY` with a random secret of at least 32 characters. Generate one locally with `python -c "import secrets; print(secrets.token_urlsafe(48))"`. Do not commit `.env` or paste the key into chat.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".\backend[dev]"
.\.venv\Scripts\uvicorn.exe forgesight.api:app --app-dir backend\src --host 127.0.0.1 --port 8000 --reload
```

In a second terminal:

```powershell
Set-Location frontend
npm.cmd ci
npm.cmd run dev
```

Open the local Vite URL and sign in with the configured key. Detailed setup, database, model-training, troubleshooting and API-key guidance is in [Environment Setup](docs/Environment_Setup_Guide.md) and [API Keys and Service Configuration](docs/API_Keys_and_Service_Configuration.md).

## Tests and builds

From the repository root:

```powershell
.\.venv\Scripts\python.exe -m pytest backend/tests -q
.\.venv\Scripts\ruff.exe check backend/src backend/tests scripts/compose_smoke.py
.\.venv\Scripts\mypy.exe --strict backend/src/forgesight scripts/compose_smoke.py
Set-Location frontend
npm.cmd run build
npx.cmd playwright install chromium
npm.cmd run test:e2e
npm.cmd audit
```

Automated tests use temporary SQLite databases and generated image inputs; they do not seed fabricated production records or claim manufacturing accuracy. Browser tests call the real API with unique, runtime-generated asset/event IDs. No public or factory dataset is bundled. After starting the local Compose stack and setting `APP_API_KEY` in the current process environment, `python scripts/compose_smoke.py` checks the Nginx shell and authenticated asset, image and review flow. The local Compose smoke has also verified persistence after restarting PostgreSQL and the API; the hosted deployment workflow repeats that gate in CI but has not run remotely. See the [M1 report](docs/M1_Implementation_Report.md) for actual results and limitations.

## Dataset and model workflow

No third-party dataset is downloaded or bundled. Before any dataset use, verify official terms and record the rights reference. MVTec AD/AD 2 and KolektorSDD standard licenses are noncommercial; VisA’s official repository states CC BY 4.0. Do not infer rights for other datasets from mirrors.

Prepared dataset layout for `forgesight dataset-validate`:

```text
dataset/
  train/normal/*.png
  test/normal/*.png
  test/anomaly/*.png
```

After rights review and with an authorized local dataset:

```powershell
.\.venv\Scripts\forgesight.exe dataset-validate --dataset-dir .\authorized-data --manifest .\storage\dataset-manifest.csv --rights-reference "Approved record reference" --dataset-name "Internal sample" --source-url "https://internal.example/dataset-record" --dataset-version "2026-01" --license-id "Internal-approval-Q123" --acquisition-date 2026-01-15 --rights-reviewed
.\.venv\Scripts\forgesight.exe train-baseline --input-dir .\authorized-data\train\normal --model-path .\storage\models\current.npz --product-code PART-A --asset-id WS-01 --source-description "Authorized station images" --rights-reference "Approved record reference" --dataset-name "Internal sample" --source-url "https://internal.example/dataset-record" --dataset-version "2026-01" --license-id "Internal-approval-Q123" --acquisition-date 2026-01-15 --rights-reviewed
```

Training uses only normal images. Evaluation needs held-out `normal` and `anomaly` image folders and a compatible model; never tune on the test set. `--rights-reviewed` records the operator’s acknowledgement, not legal approval. Exact instructions and metric interpretation are in the [M1 report](docs/M1_Implementation_Report.md).

## Deployment

`docker-compose.yml` defines PostgreSQL, API migrations and an Nginx-served frontend, bound to `127.0.0.1:8080`. It requires locally supplied `APP_API_KEY` and `POSTGRES_PASSWORD`. Run `docker compose up --build` only on a host with Docker and after reviewing environment/network settings. The locked API/web images and local PostgreSQL Compose stack have been built and run. PostgreSQL migration upgrade/downgrade/re-upgrade, authenticated smoke workflow and persistence across PostgreSQL/API restarts passed. Hosted CI and production TLS, backup/recovery and security acceptance remain unverified.

## Planned / incomplete capabilities

Source process measurement capture is implemented as an authenticated, read-only API that preserves event provenance. Recent workstation readings appear beside inspection evidence; an authenticated operator can record and later retract a reasoned inspection association, with an audit trail. The UI and API do not infer batch/time alignment, and linked readings remain unassessed. Unit normalization, clock-skew/range assessment, predictive quality trends, process fingerprints, multimodal root-cause investigation, adaptive inspection, maintenance recommendations, multi-user identity/RBAC, enterprise tenancy, customer OT adapters, model registry/approval lifecycle, production observability and site validation remain unimplemented. The implementation roadmap and progress tracker identify next work.

## Documentation

Start at [documentation index](docs/README.md). Markdown remains editable source; [seven consolidated PDFs](docs/pdf) are produced by `scripts/render_docs.py`. Diagrams are retained as labeled source blocks pending diagram rendering and visual review. The original task brief remains at `Prompt.txt`.
