# syntax=docker/dockerfile:1

# ---------------------------------------------------------------- console (Vite + React)
# shortcut: major-version tag; pin to a digest in CI for reproducible builds
FROM --platform=$BUILDPLATFORM node:22-alpine AS web
WORKDIR /web
RUN --mount=type=bind,source=frontend/package.json,target=package.json \
    --mount=type=bind,source=frontend/package-lock.json,target=package-lock.json \
    --mount=type=cache,target=/root/.npm \
    npm ci --no-audit --no-fund
COPY frontend/ ./
RUN npm run build

# ---------------------------------------------------------------- engine dependencies
FROM python:3.12.12-slim AS deps
WORKDIR /build
RUN python -m venv /venv
ENV PATH=/venv/bin:$PATH PIP_DEFAULT_TIMEOUT=120 PIP_RETRIES=10
COPY backend/pyproject.toml backend/constraints.txt ./
COPY backend/kavach ./kavach
RUN --mount=type=cache,target=/root/.cache/pip pip install -c constraints.txt .

# ---------------------------------------------------------------- runtime
FROM python:3.12.12-slim AS runtime
LABEL org.opencontainers.image.title="Kavach" \
      org.opencontainers.image.description="Query-time PII masking for SQLite, PostgreSQL and MySQL (BFSI-01)"
RUN groupadd --system --gid 1001 kavach && useradd --system --uid 1001 --gid kavach --no-create-home kavach
WORKDIR /app
ENV PATH=/venv/bin:$PATH \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    KAVACH_ROOT=/app \
    KAVACH_STATE_DIR=/app/state
COPY --link --from=deps /venv /venv
COPY --link --chown=1001:1001 data/saffron_bank.db data/staff.csv data/performance.json ./data/
COPY --link --chown=1001:1001 --from=web /web/dist ./frontend/dist
RUN mkdir -p /app/state && chown 1001:1001 /app/state
USER kavach
EXPOSE 8765
HEALTHCHECK --interval=15s --timeout=3s --retries=5 \
  CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8765/api/health', timeout=2)"]
ENTRYPOINT ["uvicorn", "kavach.api:app", "--host", "0.0.0.0", "--port", "8765", "--proxy-headers"]
