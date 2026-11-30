# Stage 1: Build React + Vite frontend
FROM node:22-alpine AS frontend-builder
WORKDIR /frontend
COPY frontend/package.json ./
RUN npm install --no-audit --no-fund
COPY frontend/ ./
RUN npm run build

# Stage 2: FastAPI + unified VoiceProvider backend
FROM python:3.11-slim AS runtime
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    HF_HOME=/app/.cache/huggingface \
    FRONTEND_DIST_DIR=/app/static \
    DATABASE_PATH=/app/data/kaamsaathi.db

WORKDIR /app/backend
COPY backend/pyproject.toml ./
COPY backend/app ./app
RUN pip install --no-cache-dir --upgrade pip && \
    pip install --no-cache-dir .

# Pre-cache fastest Whisper model for zero-key offline Docker startup; skip on Render cloud builds.
ARG PRELOAD_WHISPER=true
ARG WHISPER_MODEL_SIZE=base
RUN if [ "$PRELOAD_WHISPER" = "true" ]; then \
      python -c "from faster_whisper import WhisperModel; WhisperModel('${WHISPER_MODEL_SIZE}', device='cpu', compute_type='int8')"; \
    fi

COPY --from=frontend-builder /frontend/dist /app/static
RUN mkdir -p /app/data

EXPOSE 8000
CMD ["sh", "-c", "uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000}"]
