# Multi-stage: the api and worker share one dependency layer but differ in what
# scientific software they carry.

FROM python:3.12-slim AS base
WORKDIR /app
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
RUN apt-get update && apt-get install -y --no-install-recommends \
        curl ca-certificates && rm -rf /var/lib/apt/lists/*
COPY pyproject.toml ./
RUN pip install --no-cache-dir --upgrade pip && pip install --no-cache-dir .

# --- API: no docking software, deliberately kept lean -----------------------
FROM base AS api
COPY . .
EXPOSE 8000
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]

# --- Worker: RDKit, Meeko and the AutoDock Vina binary ----------------------
FROM base AS worker
# We install the official static binary rather than the `vina` pip package.
# That package ships no wheel and fails to build without Boost and SWIG, which
# was verified on this project's build machine.
ARG VINA_VERSION=1.2.5
RUN curl -fsSL -o /usr/local/bin/vina \
      "https://github.com/ccsb-scripps/AutoDock-Vina/releases/download/v${VINA_VERSION}/vina_${VINA_VERSION}_linux_x86_64" \
    && chmod +x /usr/local/bin/vina \
    && vina --version
RUN pip install --no-cache-dir "rdkit>=2024.3" "meeko>=0.9" "biopython>=1.84"
COPY . .
CMD ["python", "-m", "app.workers.tasks"]
