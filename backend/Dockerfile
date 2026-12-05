# Project Echo Backend — Render Free Web Service compatible (512 MB RAM, single worker)
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PYTHONPATH=/app:/app/ai_engine

WORKDIR /app

# Install runtime dependencies (no PyTorch — FastEmbed ONNX CPU keeps image and RSS lean)
COPY requirements.txt ./
RUN pip install --upgrade pip && pip install -r requirements.txt

COPY ai_engine ./ai_engine
RUN pip install --no-deps --no-build-isolation -e ./ai_engine

COPY backend ./backend
COPY sample_data ./sample_data

EXPOSE 10000

# Single Uvicorn worker for Render Free 512 MB RAM; bind 0.0.0.0:$PORT
CMD ["sh", "-c", "uvicorn backend.app.main:app --host 0.0.0.0 --port ${PORT:-10000} --workers 1"]
