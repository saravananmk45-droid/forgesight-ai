# ADR-0001: Initial Technology Stack (Historical M1 Decision; Superseded for v2.0)

- **Status:** Superseded for Production v2.0 by `FS-DOC-05` (`05_Overall_Technology_Stack.md`)
- **Original Date:** 2026-12-10 | **Superseded Date:** 2026-12-15
- **Decision Owners:** ForgeSight Architecture

## Context

In M1 (Baseline v1.0), ForgeSight AI targeted a zero-service local workstation prototype without Docker, Redis, live cameras, or external AI APIs. Those constraints enabled rapid initial verification of FastAPI, SQLAlchemy 2 + Alembic, SQLite, Pillow/NumPy (`fixed-view-mad-v1`), and React 19 + Vite.

## Updated Decision (Production v2.0)

While **Local Developer Mode** retains SQLite, local filesystem storage, and offline mock adapters for rapid developer onboarding, **Production Target v2.0** supersedes the "no Redis, no external LLM, no video/OpenCV" M1 restrictions:
- **Stream & Video Processing:** FFmpeg, OpenCV, and ONNX Runtime (retaining Pillow/NumPy fallback).
- **Multimodal Reasoning:** Google Gemini Multimodal API via the official `google-genai` SDK (`GEMINI_API_KEY`) with an offline mock adapter for deterministic CI tests.
- **Persistence & Messaging:** PostgreSQL 16 (local Docker Compose) + SQLite (zero-service local dev), local `./storage` SHA-256 media vault, Redis 7+, Celery async workers, and Mailpit local SMTP. Cloud deployment remains explicitly out of scope.
- **Enterprise IAM:** Keycloak 26+ OIDC/OAuth2 (`forgesight-prod` realm) with the canonical 7-role RBAC model.
