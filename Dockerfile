FROM node:22-slim AS frontend
WORKDIR /app/frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

FROM python:3.11-slim
COPY --from=ghcr.io/astral-sh/uv:0.13.13 /uv /bin/uv
WORKDIR /app
ENV UV_PYTHON_DOWNLOADS=never \
    UV_NO_DEV=1 \
    PYTHONUNBUFFERED=1 \
    BSA_DATA_DIR=/data \
    PATH="/app/.venv/bin:$PATH"
COPY pyproject.toml uv.lock README.md .python-version ./
COPY src/behavioral_signal_analysis/ src/behavioral_signal_analysis/
COPY --from=frontend /app/src/behavioral_signal_analysis/review_assets/ src/behavioral_signal_analysis/review_assets/
RUN uv sync --locked --no-default-groups
CMD ["python", "-m", "behavioral_signal_analysis.web.hosted_dashboard"]
