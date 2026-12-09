FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

RUN apt-get update \
    && apt-get install -y --no-install-recommends ca-certificates libgomp1 \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY requirements.txt ./requirements.txt
RUN python -m pip install --upgrade pip \
    && pip install -r requirements.txt

COPY app ./app
RUN useradd --system --uid 10001 --create-home polygen \
    && mkdir -p /var/lib/polygen/data /var/lib/polygen/storage/assets /var/lib/polygen/storage/datasets \
    && chown -R polygen:polygen /app /var/lib/polygen

ENV HOME=/home/polygen \
    POLYGEN_DATABASE_PATH=/var/lib/polygen/data/polygen.db \
    POLYGEN_STORAGE_DIR=/var/lib/polygen/storage/assets

USER 10001:10001
EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=30s --retries=3 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/api/health', timeout=3).read()" || exit 1

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
