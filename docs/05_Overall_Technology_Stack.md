# ForgeSight AI — Overall Technology Stack & System Architecture

| Document Control | Value |
|---|---|
| Document ID | FS-DOC-05 |
| Version | 2.0 (Production Requirement Baseline; Baseline v1.0 Explicit) |
| Status | Production Target Specification (Dual-Environment Parity) |
| Date | 2026-12-15 |
| Companion Specs | `FS-DOC-01` (BRD), `FS-DOC-02` (User Stories), `FS-DOC-03` (Frontend), `FS-DOC-04` (Backend) |

---

## 1. Architectural Governance & Single-Tool-Per-Responsibility Policy

ForgeSight AI is designed with **Dual-Environment Parity**: every subsystem runs cleanly in **Local Developer Mode** (zero-infrastructure workstation onboarding using SQLite, local storage, and deterministic mock adapters) AND scales seamlessly to **Enterprise Production Mode** (PostgreSQL 16 + TimescaleDB, MinIO/S3, Redis, Celery workers, Keycloak 26+, and Google Gemini Multimodal API via `GEMINI_API_KEY`) without changing domain logic or API contracts.

To prevent dependency bloat and conflicting abstractions, ForgeSight AI enforces **one authoritative tool per responsibility**:

| Layer / Responsibility | Authoritative Technology (v2.0 Target) | Baseline v1.0 Status | Prohibited Overlapping Tools |
|---|---|---|---|
| **Stream & Video Ingestion** | **FFmpeg** (`ffmpeg`/`ffprobe`) + **OpenCV** (`opencv-python-headless`) | Deferred in v1.0; required for v2.0 RTSP/MP4 | GStreamer custom C plugins, MoviePy |
| **Stage 1 Edge/Worker Vision** | **ONNX Runtime** (PatchCore / YOLOv8-seg) + Pillow/NumPy (`patch-stat-cpu-v2` fallback) | Pillow + NumPy only | TensorFlow Serving alongside ONNX Runtime |
| **Stage 2 Multimodal LLM** | **Google Gemini API** via official **`google-genai`** SDK (`GEMINI_API_KEY`) + offline Mock adapter | Not yet wired in v1.0 | LangChain/LlamaIndex wrapper bloat, OpenAI/Anthropic dual SDKs |
| **Backend API & WebSockets** | **Python 3.11+**, **FastAPI**, **Uvicorn**, **Pydantic v2** | Implemented (`api.py` + 7 routers) | Django, Flask, GraphQL |
| **ORM & Schema Migrations** | **SQLAlchemy 2.0+** & **Alembic** | Implemented (`33` models, `9` revisions) | Prisma, Tortoise ORM, runtime `create_all()` in prod |
| **Relational & Time-Series DB** | **PostgreSQL 16 + TimescaleDB** (Prod) / **SQLite** (Local Dev) | SQLite + Postgres `psycopg` verified | InfluxDB alongside TimescaleDB |
| **Evidence Object Storage** | **MinIO / AWS S3** (`boto3` S3 API) / **Local Filesystem** (Dev) | Local filesystem (`storage/`) only | Storing raw video/images as DB BLOBs |
| **Cache, Cooldown & Broker** | **Redis 7+** + **Celery** (or Dramatiq) async workers | Not yet wired in v1.0 | RabbitMQ + Kafka dual brokers |
| **Enterprise IAM & RBAC** | **Keycloak 26+** (`forgesight-prod` realm, OIDC Authorization Code + PKCE, JWKS) | Custom `forgesight` SPI + local modes | Auth0, Cognito, or hardcoded `APP_API_KEY` in prod |
| **Alert & Edge Messaging** | **FastAPI WebSockets** + **MQTT** (optional edge PA bridge) + **SMTP/SES/Graph** (Email) | DB `Notification` table only | External paid pager SaaS required for core zone alerts |
| **Frontend SPA** | **React 19**, **Vite 7**, **TypeScript 5.9**, **React Router v7**, **TanStack Query v5**, **`keycloak-js`**, **`lucide-react`** | React 19 + Vite + TS + `lucide-react` | Redux, Axios alongside native `fetch`, Tailwind alongside `styles.css` |
| **QA, Security & PDF Docs** | **`pytest`**, **`httpx2`**, **`ruff`**, **`mypy --strict`**, **Vitest**, **Playwright + `axe-core`**, `scripts/render_docs.py` | Active and verified in v1.0 | Selenium alongside Playwright |

---

## 2. End-to-End System Architecture

![Figure 1: Dual Multimodal Ingestion and Two-Stage Gemini Reasoning Pipeline](diagrams/fig2_multimodal_pipeline.svg)

### 2.1 End-to-End Operational Flow (ASCII Reference)

```text
  [Shop-Floor Equipment]                 [ForgeSight Edge & API Tier]               [Storage & Workers]
  ======================                 ==========================               ===================
  Track A: RTSP/ONVIF/WebRTC  ----->  FFmpeg + OpenCV Sampler (Glare/Blur Gate)
  Track B: Image/Video Upload ----->  FastAPI /api/v1 (Keycloak JWT 7-Role RBAC) --> MinIO/S3 (SHA-256 Vault)
  PLC / SCADA Sensors         ----->  TimescaleDB ProcessMeasurement Hypertable   --> PostgreSQL 16 (Ledger)
                                                    |
                                                    v
                                      Stage 1: ONNX Runtime Screening (<100ms)
                                                    | (Anomaly Trigger or Track B)
                                                    v
                                      Stage 2: Google Gemini (google-genai SDK)
                                      [Keyframes/Clip + Telemetry -> JSON Schema]
                                                    |
                                                    v
                                      Redis Cooldown Gate + Transactional Outbox
                                           /                    \
                                          v                      v
                         [Celery Email Worker]          [FastAPI WebSocket / MQTT]
                         SMTP/SES/Graph (<2s)           /ws/zones/{zone_id}/alerts
                                  |                                 |
                                  v                                 v
                    Quality & Maintenance Eng.         Zone HMI Terminal + PA/TTS Audio
                    (Email Deep-Link -> RCA)           (Red Overlay + Voice Stop SOP)
                                                                    |
                                                                    v
                                                       Human Operator Physical Stop
                                                       & Certified ISO 13849 Interlock
```

---

## 3. Data, Storage & Domain Architecture

![Figure 2: Production v2.0 Domain and Data Entity Architecture](diagrams/fig3_er_database.svg)

- **PostgreSQL 16 + TimescaleDB:** Stores transactional relational data (Tenants, Assets, Streams, Terminals, Inspections, GeminiAnalyses, AlertEvents, Approvals, SHA-256 chained AuditEvents) alongside time-partitioned `process_measurements` hypertables for rapid `+/-60m` telemetry window correlation.
- **MinIO / S3 Object Vault:** Stores immutable raw images, uploaded videos, event ring-buffer clips, and annotated overlays keyed strictly by `tenants/{tenant_id}/inspections/{inspection_id}/{artifact_uuid}.{ext}` with server-side encryption and `SHA-256` verification on every read.
- **Redis 7+:** Serves two distinct low-latency functions: (1) sliding cooldown keys (`forgesight:cooldown:{tenant_id}:{machine_id}:{category}`) to prevent alert fatigue without dropping DB rows, and (2) Celery/Dramatiq task broker for async video decoding, Gemini inference, and email delivery.

---

## 4. Dual-Environment Configuration & `.env.example` Specification

Every deployment—whether Local Developer Mode or Enterprise Production Mode—is driven by validated Pydantic `Settings` (`backend/src/forgesight/config.py`). Secrets are **never** committed to Git; `.env.example` provides safe placeholder templates.

| Variable | Environment Scope | Purpose & Production Rules |
|---|---|---|
| `APP_ENV` | Both | `development` or `production` (`production` enforces TLS, `APP_DEBUG=false`, `AUTO_CREATE_SCHEMA=false`). |
| `APP_DEBUG` | Both | Must be `false` in production. |
| `APP_API_KEY` | Local Dev / Signing | >=32-char HMAC key for local session/OTP signing and internal worker HMACs. |
| `TENANT_ID` | Local Dev Default | Default workspace ID in single-tenant dev mode (`local-development`); production resolves `tenant_id` from Keycloak JWT. |
| `DATABASE_URL` | Both | `sqlite:///./storage/forgesight.db` (Local Dev) or `postgresql+psycopg://user:pass@host:5432/forgesight?sslmode=require` (Prod). |
| `AUTO_CREATE_SCHEMA` | Both | `false` in production (strictly `alembic upgrade head`). |
| `STORAGE_BACKEND` | Both | `local` (Local Dev) or `s3` (MinIO / AWS S3 Production). |
| `STORAGE_PATH` | Local Dev | `./storage` root directory for local artifacts and models. |
| `S3_ENDPOINT_URL`, `S3_BUCKET`, `S3_ACCESS_KEY`, `S3_SECRET_KEY`, `S3_REGION` | Production | MinIO/S3 object vault connection parameters. |
| `GEMINI_API_KEY` | Both | Google AI Studio / Gemini API key read by `google-genai` SDK (`SecretStr`; never logged). |
| `GEMINI_MODEL` | Both | Target multimodal model ID (`gemini-2.5-flash`). |
| `GEMINI_MODE` | Both | `live` (calls Gemini API) or `mock` (offline deterministic CI/dev adapter). |
| `REDIS_URL` | Production | `redis://redis:6379/0` for cooldown deduplication and Celery broker. |
| `CELERY_BROKER_URL`, `CELERY_RESULT_BACKEND` | Production | Async worker queues for video decoding, Gemini inference, and email dispatch. |
| `ALERT_COOLDOWN_SECONDS` | Both | Default `120`; suppresses duplicate email/PA bursts per `(machine_id, category)`. |
| `ALERT_ACK_TIMEOUT_SECONDS` | Both | Default `30`; triggers supervisor escalation if `CRITICAL_STOP` is unacknowledged. |
| `AUTH_MODE` | Both | `keycloak` (Production OIDC PKCE), `hybrid`, or `local` (Local Dev only). |
| `KEYCLOAK_ISSUER_URL` | Both | Realm issuer URL, e.g., `https://sso.plant.example.com/realms/forgesight-prod`. |
| `KEYCLOAK_AUDIENCE`, `KEYCLOAK_CLIENT_ID`, `KEYCLOAK_BACKEND_CLIENT_ID`, `KEYCLOAK_CLIENT_SECRET` | Both | OIDC audience (`forgesight-backend`), SPA PKCE client (`forgesight-frontend`), confidential backend client. |
| `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASSWORD`, `SMTP_FROM`, `SMTP_USE_TLS` | Both | Incident alert email transport (or `EMAIL_PROVIDER=ses|graph`). |
| `MAX_IMAGE_BYTES`, `MAX_VIDEO_BYTES` | Both | `20971520` (`20 MiB` images) and `262144000` (`250 MiB` videos). |
| `ALLOWED_ORIGINS` | Both | Exact HTTPS origins in production (`http://127.0.0.1:5173` in local dev). |
| `VITE_API_BASE_URL`, `VITE_AUTH_MODE`, `VITE_KEYCLOAK_URL`, `VITE_KEYCLOAK_REALM`, `VITE_KEYCLOAK_CLIENT_ID` | Frontend | Build/runtime SPA configuration targeting `/api/v1` and `forgesight-prod`. |

---

## 5. Deployment Topology & Dual-Mode Parity

### 5.1 Local Developer Mode
- **Services:** Single Uvicorn process (`127.0.0.1:8000`) + Vite dev server (`127.0.0.1:5173`), SQLite database, local `./storage/` directory, `GEMINI_MODE=mock` (or live `GEMINI_API_KEY` if supplied), in-process fallback for async tasks, and local Keycloak or dev auth adapter.
- **Verification:** `pytest`, `ruff`, `mypy --strict`, `vitest`, Playwright + `axe-core`.

### 5.2 Enterprise Production Mode
- **Containers / Orchestration:** Kubernetes or hardened multi-container Docker Compose behind TLS reverse proxy (Nginx / Envoy):
  1. `api` (stateless FastAPI REST + WebSocket replicas)
  2. `worker-ai` (Celery workers for FFmpeg video extraction, ONNX Runtime, and `google-genai` Gemini calls)
  3. `worker-alerts` (high-priority Celery queue for sub-2s SMTP/SES email dispatch & SLA timers)
  4. `edge-ingestor` (plant-side RTSP/ONVIF stream sampler nodes with local ring buffers)
  5. `web` (Nginx serving compiled React 19 + Vite static bundle)
  6. Stateful Infrastructure: PostgreSQL 16 + TimescaleDB (HA + PITR), Redis 7 Sentinel/Cluster, MinIO/S3 (versioned + SSE-KMS), and Keycloak 26+ (`forgesight-prod` realm).
