# syntax=docker/dockerfile:1
# One image for the API with the interface, the worker and the migrations.

FROM node:22-slim AS interface
WORKDIR /build
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
ENV NEXT_TELEMETRY_DISABLED=1
RUN npm run build

FROM python:3.13-slim AS backend
COPY --from=ghcr.io/astral-sh/uv:0.13.1 /uv /usr/local/bin/uv
# The same folder layout as in the source tree, because the defaults for the interface and samples are relative to it.
WORKDIR /app/backend
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never
# Optional parts: s3, monitoring, semantic. Example: --build-arg EXTRAS="s3 monitoring semantic"
ARG EXTRAS="s3 monitoring"
COPY backend/pyproject.toml backend/uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project $(for e in $EXTRAS; do printf ' --extra %s' "$e"; done)
COPY backend/codescope ./codescope
COPY backend/repoweave ./repoweave
RUN uv sync --frozen --no-dev $(for e in $EXTRAS; do printf ' --extra %s' "$e"; done)

FROM python:3.13-slim
RUN useradd --uid 10001 --create-home --shell /usr/sbin/nologin codescope && install -d -o codescope -g codescope -m 700 /data
# The application files belong to root: the running process cannot change them.
COPY --from=backend /app/backend /app/backend
COPY --from=interface /build/out /app/frontend/out
COPY LICENSE NOTICE THIRD_PARTY_NOTICES.md /app/
COPY samples /app/samples
ENV PATH=/app/backend/.venv/bin:$PATH \
    PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 \
    HF_HOME=/data/models \
    REPOWEAVE_ENV=production REPOWEAVE_DATA_DIR=/data
WORKDIR /app/backend
USER codescope
VOLUME /data
EXPOSE 8000
HEALTHCHECK --interval=15s --timeout=8s --start-period=60s --retries=4 CMD ["python", "-m", "repoweave", "health", "api"]
# Alone, the image runs everything with SQLite: migrations, API and one worker. Start it with --init.
ENTRYPOINT ["python", "-m", "repoweave"]
CMD ["serve", "--host", "0.0.0.0"]
