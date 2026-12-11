FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1
WORKDIR /app

COPY pyproject.toml ./
COPY requirements.lock ./
COPY src ./src
COPY alembic.ini ./
COPY alembic ./alembic
RUN pip install --no-cache-dir --constraint requirements.lock . && \
    addgroup --system --gid 10001 forgesight && \
    adduser --system --uid 10001 --ingroup forgesight --home /nonexistent forgesight && \
    mkdir -p /var/lib/forgesight && chown -R forgesight:forgesight /var/lib/forgesight

ENV STORAGE_PATH=/var/lib/forgesight MODEL_PATH=/var/lib/forgesight/models/current.npz
USER 10001:10001
EXPOSE 8000
CMD ["sh", "-c", "alembic -c /app/alembic.ini upgrade head && uvicorn forgesight.api:app --host 0.0.0.0 --port 8000"]
