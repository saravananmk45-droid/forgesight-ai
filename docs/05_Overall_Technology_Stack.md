# ForgeSight AI — Overall Technology Stack & Local End-to-End Architecture

| Document Control | Value |
|---|---|
| Document ID | FS-DOC-05 |
| Version | 2.0 (Local End-to-End Target; Baseline v1.0 Explicit) |
| Status | Exhaustive Tech Stack & Local Orchestration Blueprint (Cloud Deployment Out of Scope) |
| Date | 2026-12-15 |
| Companion Specs | `FS-DOC-01` (BRD), `FS-DOC-02` (User Stories), `FS-DOC-03` (Frontend), `FS-DOC-04` (Backend) |

---

## 1. Scope Policy & Single-Tool-Per-Responsibility Governance

ForgeSight AI is architected for **100% end-to-end local working execution** on a developer workstation via local native processes or local Docker Compose services. **Cloud infrastructure provisioning (AWS/GCP/Azure, Kubernetes, S3 cloud buckets, SES, external CI/CD deployments) is explicitly out of scope.**

To eliminate bloat and competing abstractions, every layer enforces **one authoritative tool per responsibility**:

| Layer / Responsibility | Authoritative Technology (v2.0 Local E2E) | Baseline v1.0 Status | Prohibited Overlapping Tools |
|---|---|---|---|
| **Stream & Video Processing** | **FFmpeg** (`ffmpeg`/`ffprobe`) + **OpenCV** (`opencv-python-headless`) | Deferred in v1.0; required for v2.0 | GStreamer custom plugins, MoviePy |
| **Stage 1 Local CPU Vision** | **ONNX Runtime** (PatchCore / YOLOv8-seg) + Pillow/NumPy (`patch-stat-cpu-v2`) | Pillow + NumPy only | TensorFlow Serving alongside ONNX |
| **Stage 2 Multimodal LLM** | **Google Gemini API** via official **`google-genai`** SDK (`GEMINI_API_KEY`) + deterministic offline mock adapter | Not yet wired in v1.0 | LangChain/LlamaIndex wrapper bloat, multiple LLM SDKs |
| **Backend REST & WebSockets** | **Python 3.11+**, **FastAPI**, **Uvicorn**, **Pydantic v2** | Implemented (`api.py` + 7 routers) | Django, Flask, GraphQL |
| **ORM & Schema Migrations** | **SQLAlchemy 2.0+** & **Alembic** (`auto_create_schema=False` in Compose/prod-like runs) | Implemented (`33` models, `9` revisions) | Prisma, Tortoise ORM |
| **Relational Database** | **PostgreSQL 16** (local Docker Compose) + **SQLite** (zero-service unit tests / dev) | SQLite + Postgres `psycopg` verified | MongoDB, InfluxDB |
| **Local Evidence Vault** | **Local Filesystem Vault** (`STORAGE_PATH=./storage`) with SHA-256 verification on read/write | Implemented for images | Cloud S3/GCS buckets, DB BLOBs |
| **Cooldown Cache & Worker Queue** | **Redis 7** + **Celery** (with eager/in-process mode for unit tests) | Not yet wired in v1.0 | RabbitMQ + Kafka dual brokers |
| **Local Enterprise IAM** | **Keycloak 26+** (`forgesight-prod` realm, OIDC PKCE `S256`, JWKS `RS256`) | Custom `forgesight` SPI + local modes | Hardcoded `APP_API_KEY` (`local-operator`) |
| **Local Alert Email & TTS** | **Mailpit** (local SMTP `1025` + Web Inbox `8025`) / local SMTP relay + **Browser Web Speech API (`speechSynthesis`)** | DB `Notification` table only | AWS SES, Microsoft Graph, Twilio |
| **Frontend SPA** | **React 19**, **Vite 7**, **TypeScript 5.9**, **React Router v7**, **TanStack Query v5**, **`keycloak-js`**, **`lucide-react`** | React 19 + Vite + TS + `lucide-react` | Redux, Axios, Tailwind alongside `styles.css` |
| **QA, Security & PDF Docs** | **`pytest`**, **`httpx2`**, **`ruff`**, **`mypy --strict`**, **Vitest**, **Playwright + `axe-core`**, `scripts/render_docs.py` | Active and verified in v1.0 | Selenium alongside Playwright |

---

## 2. Local End-to-End Architecture & Sequence Blueprint

![Figure 1: Dual Multimodal Ingestion and Two-Stage Gemini Reasoning Pipeline](diagrams/fig2_multimodal_pipeline.svg)

### 2.1 End-to-End Local Process & Container Topology (ASCII Reference)

```text
  +-----------------------------------------------------------------------------------+
  |                       LOCAL DEVELOPER WORKSTATION (127.0.0.1)                     |
  |                                                                                   |
  |  [Track 1: Stream Sources]            [Track 2: Browser SPA :5173]                |
  |   - RTSP / ONVIF IP Camera             - React 19 + Vite + keycloak-js (PKCE)     |
  |   - USB Webcam (webcam://0)            - Live Camera Wall + Bounding Boxes        |
  |   - Looped MP4 Simulator (sim://)      - Image (<=20M) & Video (<=250M) Upload    |
  |           |                            - Zone Red Containment + Web Speech TTS    |
  |           v                                     | (REST + WebSocket /api/v1)      |
  |  [stream-ingestor Worker]                       v                                 |
  |   - FFmpeg + OpenCV (1-5 FPS)       +------------------------------------------+  |
  |   - Glare/Blur Gate                 | FastAPI API & WS Gateway (:8000)         |  |
  |   - 10s Rolling Clip Buffer  ---->  | - Keycloak JWKS JWT Validation (7 Roles) |  |
  |   - Stage 1 ONNX / CPU Vision       | - /ws/zones/{zone_id}/alerts             |  |
  |                                     +------------------------------------------+  |
  |                                          |               |               |        |
  |           +------------------------------+               |               v        |
  |           v                                              v          [Local IAM]   |
  |  [Celery Workers (api/ai/alerts)]               [Data & Vault]       Keycloak 26+ |
  |   - FFmpeg Video Keyframe Extractor             - PostgreSQL 16      :8180        |
  |   - Google Gemini API (google-genai)              (or SQLite dev)    forgesight-  |
  |     using GEMINI_API_KEY                        - Redis 7 (:6379)    prod realm   |
  |   - Mailpit SMTP Client (60s Cooldown) -------->- ./storage/ SHA-256              |
  |           |                                                                       |
  |           v                                                                       |
  |  [Mailpit Local SMTP :1025 & Web Inbox :8025]                                     |
  |   - Receives HTML Incident Emails with Annotated PNG & Deep-Link (<2s p95)        |
  +-----------------------------------------------------------------------------------+
```

![Figure 2: Sub-2-Second CRITICAL_STOP Alert, Zone Voice Stop and Audit Sequence](diagrams/fig4_alert_sequence.svg)

---

## 3. Data & Relational Storage Architecture

![Figure 3: Local PostgreSQL 16 / SQLite Domain and Data Entity Architecture](diagrams/fig3_er_database.svg)

- **PostgreSQL 16 (Local Docker Compose) & SQLite (Zero-Service Dev/Tests):** Single SQLAlchemy 2.0 + Alembic schema (`FS-DOC-04`). Composite indexes on `(tenant_id, asset_id, observed_at)` accelerate `+/-60m` telemetry window correlation without requiring external time-series engines.
- **Local SHA-256 Media Vault (`STORAGE_PATH=./storage`):** Organizes artifacts deterministically under `./storage/tenants/{tenant_id}/inspections/{inspection_id}/{artifact_uuid}.{ext}` with path-traversal `.resolve()` guards and `SHA-256` verification on every read.
- **Redis 7 (`127.0.0.1:6379`):** Executes atomic `SET NX EX 60` alert cooldown locks and powers Celery async queues (`ai_inference`, `alert_dispatch`).

---

## 4. Complete Local `.env.example` Variable Dictionary

Every local process and Docker Compose service reads configuration from `.env` (copied from `.env.example`). Real secrets (`GEMINI_API_KEY`, `APP_API_KEY`, `KEYCLOAK_CLIENT_SECRET`) are **never** committed to Git.

| Variable | Default / Example Placeholder | Purpose & Constraints |
|---|---|---|
| `APP_ENV` | `development` | `development` (local HTTP origins allowed) or `production` (strict TLS check). |
| `APP_DEBUG` | `false` | FastAPI debug toggle (`false` recommended). |
| `APP_API_KEY` | `REPLACE_WITH_RANDOM_SECRET_AT_LEAST_32_CHARACTERS` | `>= 32` chars HMAC signing key for internal worker tokens & local dev sessions. |
| `TENANT_ID` | `local-development` | Default workspace ID for local seed/dev scripts. |
| `ALLOWED_ORIGINS` | `http://127.0.0.1:5173,http://localhost:5173` | Exact CORS origins permitted by FastAPI & WebSocket handshake. |
| `DATABASE_URL` | `sqlite:///./storage/forgesight.db` | Switch to `postgresql+psycopg://forgesight:forgesight@127.0.0.1:5432/forgesight` for Compose Postgres. |
| `AUTO_CREATE_SCHEMA` | `false` | Always use `alembic upgrade head` for persistent DBs. |
| `STORAGE_PATH` | `./storage` | Local directory for immutable `MediaArtifact` files and ONNX/NPZ model files. |
| `MODEL_PATH` | `./storage/models/current.npz` | Path to active Stage 1 baseline/ONNX model artifact. |
| `MAX_IMAGE_BYTES` | `20971520` | `20 MiB` maximum upload size for JPEG/PNG/WebP/BMP images. |
| `MAX_VIDEO_BYTES` | `262144000` | `250 MiB` maximum upload size for MP4/MOV/AVI/WebM videos. |
| `GEMINI_API_KEY` | `your_google_ai_studio_api_key_here` | Google AI Studio API key consumed by `google-genai` SDK (`SecretStr`; never logged). |
| `GEMINI_MODEL` | `gemini-2.5-flash` | Target Gemini multimodal model for Stage 2 frame/video + telemetry reasoning. |
| `GEMINI_MODE` | `mock` | `live` (calls Google Gemini API with `GEMINI_API_KEY`) or `mock` (offline deterministic CI fixtures). |
| `GEMINI_TIMEOUT_SECONDS` | `15` | Timeout before failing closed to `fallback_human_review`. |
| `REDIS_URL` | `redis://127.0.0.1:6379/0` | Local Redis instance for `60s` alert cooldown and Celery broker. |
| `CELERY_BROKER_URL` | `redis://127.0.0.1:6379/0` | Celery broker URL (`CELERY_TASK_ALWAYS_EAGER=true` supported for unit tests). |
| `CELERY_RESULT_BACKEND` | `redis://127.0.0.1:6379/1` | Celery task state backend. |
| `ALERT_COOLDOWN_SECONDS` | `60` | Per-`(machine_id, defect_category)` notification deduplication window. |
| `ALERT_ACK_TIMEOUT_SECONDS` | `30` | Escalation SLA threshold when an operator has not acknowledged a `CRITICAL_STOP` alert. |
| `AUTH_MODE` | `keycloak` | `keycloak` (recommended local OIDC PKCE), `hybrid`, or `local`. |
| `KEYCLOAK_ISSUER_URL` | `http://127.0.0.1:8180/realms/forgesight-prod` | Local Keycloak 26+ realm issuer URL. |
| `KEYCLOAK_JWKS_URL` | `http://127.0.0.1:8180/realms/forgesight-prod/protocol/openid-connect/certs` | JWKS endpoint for RS256 signature validation. |
| `KEYCLOAK_AUDIENCE` | `forgesight-api` | Expected JWT `aud` claim. |
| `KEYCLOAK_CLIENT_ID` | `forgesight-web` | Public SPA OIDC PKCE client ID. |
| `KEYCLOAK_BACKEND_CLIENT_ID` | `forgesight-api` | Confidential backend client ID. |
| `KEYCLOAK_CLIENT_SECRET` | `REPLACE_WITH_KEYCLOAK_BACKEND_CLIENT_SECRET` | Confidential backend secret provisioned in local Keycloak. |
| `SMTP_HOST` | `127.0.0.1` | Local Mailpit SMTP host (`mailpit` inside Compose). |
| `SMTP_PORT` | `1025` | Local Mailpit SMTP port (`587` if using external STARTTLS relay). |
| `SMTP_USER`, `SMTP_PASSWORD`, `SMTP_FROM` | `alerts@forgesight.local` | Alert sender identity and optional relay password. |
| `SMTP_USE_TLS` | `false` | `false` for local Mailpit `:1025`; `true` for STARTTLS relays. |
| `VITE_API_BASE_URL` | `/api/v1` | Vite proxy prefix to `http://127.0.0.1:8000`. |
| `VITE_AUTH_MODE` | `keycloak` | Frontend auth adapter toggle. |
| `VITE_KEYCLOAK_URL` | `http://127.0.0.1:8180` | Local Keycloak base URL for `keycloak-js`. |
| `VITE_KEYCLOAK_REALM` | `forgesight-prod` | Canonical 7-role realm name. |
| `VITE_KEYCLOAK_CLIENT_ID` | `forgesight-web` | PKCE client ID for browser login. |

---

## 5. Local Docker Compose & Native Orchestration Blueprint

### 5.1 Local Docker Compose Services (`docker-compose.yml` Target)
1. **`db` (`postgres:16-alpine`):** Port `5432`, persistent local volume `postgres-data`, healthcheck `pg_isready`.
2. **`redis` (`redis:7-alpine`):** Port `6379`, healthcheck `redis-cli ping`.
3. **`keycloak` (`quay.io/keycloak/keycloak:26.0`):** Port `8180`, auto-imports `keycloak/forgesight-prod-realm.json` containing all **7 canonical roles** and pre-seeded demo users (`superadmin`, `plantadmin`, `qe`, `operator`, `maint`, `ml`, `auditor`).
4. **`mailpit` (`axllent/mailpit:latest`):** SMTP port `1025` + local browser Email Inbox UI on `http://127.0.0.1:8025` to inspect sub-2s `CRITICAL_STOP` emails with embedded defect snapshots locally.
5. **`api` (`./backend`):** FastAPI + Uvicorn on `:8000` running `alembic upgrade head` before accepting traffic.
6. **`worker` (`./backend`):** Celery worker executing `ai_inference` (FFmpeg/OpenCV/ONNX/`google-genai`) and `alert_dispatch` (Mailpit SMTP + SLA timers).
7. **`stream-ingestor` (`./backend`):** Continuous Track 1 worker sampling local RTSP/webcam/looped MP4 simulators.
8. **`web` (`./frontend`):** React 19 + Vite dev server (`:5173`) or Nginx bundle (`:8080`) with Zone WebSocket & Web Speech TTS support.
