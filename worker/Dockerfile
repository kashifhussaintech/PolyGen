FROM python:3.11-slim

ARG INSTALL_TRANSFORMERS=false
ARG INSTALL_LLM=false
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

RUN apt-get update \
    && apt-get install -y --no-install-recommends ca-certificates libgomp1 \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /opt/polygen-worker
COPY requirements.txt ./requirements.txt
COPY requirements-transformers.txt ./requirements-transformers.txt
COPY requirements-llm.txt ./requirements-llm.txt
RUN python -m pip install --upgrade pip \
    && pip install -r requirements.txt \
    && if [ "$INSTALL_LLM" = "true" ]; then pip install -r requirements-llm.txt; \
       elif [ "$INSTALL_TRANSFORMERS" = "true" ]; then pip install -r requirements-transformers.txt; fi

COPY polygen_worker ./polygen_worker
RUN useradd --system --uid 10001 --create-home polygen \
    && mkdir -p /var/lib/polygen-worker \
    && chown -R polygen:polygen /opt/polygen-worker /var/lib/polygen-worker

ENV HOME=/home/polygen
USER 10001:10001

ENTRYPOINT ["python", "-m", "polygen_worker"]
