FROM node:20-alpine AS frontend-builder
WORKDIR /build/frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
RUN npm run build

FROM python:3.12-slim AS runtime
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    CHECKPOINT_DATABASE_PATH=/var/lib/shopcare/checkpoints.db
WORKDIR /app

RUN groupadd --system shopcare \
    && useradd --system --gid shopcare --home-dir /app --shell /usr/sbin/nologin shopcare \
    && mkdir -p /app/data /var/lib/shopcare

COPY pyproject.toml README.md alembic.ini ./
COPY app ./app
COPY migrations ./migrations
COPY scripts ./scripts
COPY --from=frontend-builder /build/frontend/dist ./frontend/dist

RUN python -m pip install --no-cache-dir ".[postgres]" \
    && chown -R shopcare:shopcare /app /var/lib/shopcare

USER shopcare
EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=30s --retries=3 \
    CMD python -c "import os, urllib.request; urllib.request.urlopen('http://127.0.0.1:' + os.environ.get('PORT', '8000') + '/health', timeout=3)"

ENTRYPOINT ["python", "scripts/docker_entrypoint.py"]
