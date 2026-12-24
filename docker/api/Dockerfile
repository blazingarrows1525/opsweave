# Multi-stage, non-root Dockerfile for OpsWeave API (Phase 11)
FROM python:3.12-slim AS builder
WORKDIR /app
RUN pip install --no-cache-dir uv==0.11.17
COPY pyproject.toml uv.lock README.md LICENSE ./
COPY src ./src
RUN uv sync --locked --no-dev --no-editable

FROM python:3.12-slim AS runtime
WORKDIR /app
RUN apt-get update && apt-get install -y --no-install-recommends libgomp1 \
    && rm -rf /var/lib/apt/lists/* \
    && useradd --create-home --uid 10001 opsweave \
    && mkdir -p /app/data/interim && chown -R opsweave:opsweave /app/data
COPY --from=builder /app/.venv /app/.venv
COPY --chown=opsweave:opsweave docs/runbooks ./docs/runbooks
COPY --chown=opsweave:opsweave experiments ./experiments
COPY --chown=opsweave:opsweave configs ./configs
COPY --chown=opsweave:opsweave examples ./examples
ENV PATH="/app/.venv/bin:$PATH" \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    OPSWEAVE_ENV=production \
    OPSWEAVE_ALLOW_REMOTE_LLM=false \
    OPSWEAVE_SEED_ON_STARTUP=true \
    OPSWEAVE_SEED_DEMO_SAMPLES=true
USER opsweave
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --retries=3 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/api/v1/health')" || exit 1
CMD ["sh", "-c", "uvicorn opsweave.api.app:app --host 0.0.0.0 --port ${PORT:-8000}"]
