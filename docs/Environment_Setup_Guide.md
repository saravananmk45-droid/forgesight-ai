# ForgeSight AI — Local End-to-End Environment Setup Guide

| Document Control | Value |
|---|---|
| Document ID | FS-GUIDE-01 |
| Version | 2.0 (100% Local End-to-End Execution; Cloud Out of Scope) |
| Date | 2026-12-15 |
| Companion Specs | `01_Business_Requirements_Document.md` (`FS-DOC-01`), `05_Overall_Technology_Stack.md` (`FS-DOC-05`) |

---

## 1. Local End-to-End Overview

Every ForgeSight AI subsystem—including **Keycloak 26+ (`forgesight-prod`)**, **PostgreSQL 16 / SQLite**, **Redis 7**, **Mailpit SMTP**, **FFmpeg/OpenCV**, **ONNX/CPU Screening**, **Google Gemini (`GEMINI_API_KEY`)**, **WebSocket Zone Alerts**, and **Web Speech TTS**—runs **100% locally** on a developer workstation without cloud infrastructure.

> **Security Rule:** Never commit `.env`, `.env.local`, or real `GEMINI_API_KEY` / `APP_API_KEY` / `KEYCLOAK_CLIENT_SECRET` credentials to Git.

---

## 2. Step-by-Step Local Setup

1. **Create `.env` from `.env.example`:**
   ```powershell
   Copy-Item .env.example .env
   ```
2. **Generate `APP_API_KEY` (>= 32 characters):**
   ```powershell
   python -c "import secrets; print(secrets.token_urlsafe(48))"
   ```
3. **Configure Google Gemini API Key (`GEMINI_API_KEY`):**
   - Paste your Google AI Studio key into `GEMINI_API_KEY=` and set `GEMINI_MODE=live` for real multimodal image/video reasoning.
   - Leave `GEMINI_MODE=mock` for offline deterministic unit/E2E testing without external network calls.
4. **Start Local Infrastructure Services (Docker Compose or Native):**
   - **PostgreSQL 16** (`:5432`), **Redis 7** (`:6379`), **Keycloak 26+** (`:8180`, realm `forgesight-prod`), and **Mailpit** (SMTP `:1025`, Web Inbox `http://127.0.0.1:8025`).
   - *(Zero-service lightweight alternative)*: Keep `DATABASE_URL=sqlite:///./storage/forgesight.db` and `CELERY_TASK_ALWAYS_EAGER=true` for single-process backend development.
5. **Run Database Migrations & Start Backend + Workers:**
   ```powershell
   cd backend
   python -m alembic upgrade head
   python -m uvicorn forgesight.api:app --reload --host 127.0.0.1 --port 8000
   ```
   In separate terminals (when running async queues & continuous stream simulator):
   ```powershell
   celery -A forgesight.workers.celery_app worker --loglevel=info -Q ai_inference,alert_dispatch
   python -m forgesight.services.stream_ingest
   ```
6. **Start Frontend (`http://127.0.0.1:5173`):**
   ```powershell
   cd frontend
   npm.cmd ci
   npm.cmd run dev
   ```
7. **Verify Local End-to-End Loop:**
   - Sign in via local Keycloak (`forgesight-prod`), trigger a simulated crack frame or upload a sample video, observe the full-screen red Zone HMI overlay + Web Speech TTS voice announcement, and inspect the incident email inside **Mailpit (`http://127.0.0.1:8025`)**.
