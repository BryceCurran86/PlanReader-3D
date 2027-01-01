# Stage 1: Build the PlanReader VR Studio production bundle
FROM node:24-slim AS vr-builder
WORKDIR /vr-editor
COPY vr-editor/package*.json ./
RUN npm ci --no-audit --no-fund
COPY vr-editor/ ./
RUN npm run build

# Stage 2: Production Python + Streamlit + VR Studio runtime
FROM python:3.14.3-slim-bookworm AS runtime

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PYTHONPATH=/app \
    PLANREADER_ENV=production \
    PLANREADER_DATA_DIR=/var/data/planreader

RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        tesseract-ocr \
        poppler-utils \
        libgl1 \
        libglib2.0-0 \
        curl \
    && rm -rf /var/lib/apt/lists/* \
    && useradd --create-home --shell /bin/bash planreader

WORKDIR /app

COPY requirements.txt requirements-online.txt ./
# Both OpenCV packages write to the same folder: keep only the one the text reader asks for.
RUN python -m pip install --upgrade pip \
    && pip install -r requirements.txt -r requirements-online.txt \
    && pip uninstall -y opencv-python-headless \
    && pip install --force-reinstall --no-deps opencv-python==5.0.0.93

COPY . .
COPY --from=vr-builder /vr-editor/dist /app/vr-editor/dist

RUN mkdir -p /var/data/planreader \
    && chown -R planreader:planreader /app /var/data/planreader

USER planreader

EXPOSE 10000

HEALTHCHECK --interval=30s --timeout=5s --start-period=25s --retries=3 \
    CMD curl -fsS "http://127.0.0.1:${PORT:-10000}/_stcore/health" || exit 1

# The pages of pb_planreader_v133_app.py, with the 3D editor at /studio on the same address.
CMD ["sh", "-c", "streamlit run pb_planreader_server.py --server.address 0.0.0.0 --server.port ${PORT:-10000} --server.headless true --client.toolbarMode viewer --client.showErrorDetails type --browser.gatherUsageStats false"]
