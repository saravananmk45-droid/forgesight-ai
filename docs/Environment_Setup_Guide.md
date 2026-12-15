# ForgeSight AI — Environment Setup Guide

| Document Control | Value |
|---|---|
| Document ID | FS-GUIDE-01 |
| Version | 2.0 (Dual-Environment Parity: Local Dev & Enterprise Production) |
| Date | 2026-12-15 |
| Related Specs | `01_Business_Requirements_Document.md` (`FS-DOC-01`), `05_Overall_Technology_Stack.md` (`FS-DOC-05`) |

---

## 1. Overview

ForgeSight AI supports two runtime modes governed by the same configuration contract (`.env.example`):
1. **Local Developer Mode:** Runs on a developer workstation with SQLite, local filesystem storage (`./storage`), and `GEMINI_MODE=mock` (or a live `GEMINI_API_KEY`).
2. **Enterprise Production Mode:** Runs against PostgreSQL 16 + TimescaleDB, MinIO/S3, Redis 7+, Celery workers, Keycloak 26+ (`forgesight-prod` realm), SMTP/SES email, and live Google Gemini Multimodal API (`GEMINI_API_KEY`).

> **Security Rule:** Never commit `.env`, `.env.local`, real `GEMINI_API_KEY`, `APP_API_KEY`, `KEYCLOAK_CLIENT_SECRET`, or `SMTP_PASSWORD` values to Git.

---

## 2. Quick Start — Local Developer Mode

1. **Copy `.env.example` to `.env`:**
   ```powershell
   Copy-Item .env.example .env
   ```
2. **Generate a secure `APP_API_KEY` (>= 32 chars):**
   ```powershell
   python -c "import secrets; print(secrets.token_urlsafe(48))"
   ```
   Paste the output into `APP_API_KEY=` inside `.env`.
3. **Configure Gemini AI (`GEMINI_API_KEY`):**
   - For live multimodal reasoning, set `GEMINI_MODE=live` and paste your Google AI Studio key into `GEMINI_API_KEY=`.
   - For offline development/unit tests without external API calls, set `GEMINI_MODE=mock`.
4. **Install Backend & Run Migrations:**
   ```powershell
   cd backend
   python -m alembic upgrade head
   python -m uvicorn forgesight.api:app --reload --host 127.0.0.1 --port 8000
   ```
5. **Install & Run Frontend:**
   ```powershell
   cd frontend
   npm.cmd ci
   npm.cmd run dev
   ```

---

## 3. Enterprise Production Configuration Checklist

Before starting Production Mode (`APP_ENV=production`):
- `APP_DEBUG=false` and `AUTO_CREATE_SCHEMA=false` (run `alembic upgrade head` in deployment pre-step).
- `DATABASE_URL` uses `postgresql+psycopg://...` with `?sslmode=require` (or `verify-full`) and TimescaleDB enabled.
- `STORAGE_BACKEND=s3` configured with MinIO/S3 bucket, TLS endpoint, and KMS encryption.
- `REDIS_URL` and `CELERY_BROKER_URL` pointing to authenticated Redis 7+.
- `AUTH_MODE=keycloak` pointing to Keycloak 26+ HTTPS issuer (`.../realms/forgesight-prod`) with the 7 canonical roles (`platform_super_admin`, `plant_admin`, `quality_engineer`, `machine_operator`, `maintenance_engineer`, `ml_engineer`, `compliance_auditor`).
- `GEMINI_API_KEY` injected via secret manager (`GEMINI_MODE=live`, `GEMINI_MODEL=gemini-2.5-flash`).
- `SMTP_HOST` / `SMTP_PORT` / `SMTP_USER` / `SMTP_PASSWORD` configured for `CRITICAL_STOP` incident emails.
- `ALLOWED_ORIGINS` set strictly to exact HTTPS frontend origins (no wildcards).
