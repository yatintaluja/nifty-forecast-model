# syntax=docker/dockerfile:1
# The daily Nifty run, as a container that runs itself.
#
# Base: the slim Python image, because a run needs no browser. numpy and pandas are pinned in
# requirements.txt to the versions the published numbers were produced on; the image installs those
# exact pins, so a run inside it cannot drift from a run outside it.
#
# Build:  docker build -t nifty-forecast-model .
# Run:    docker compose up -d --build          (see compose.yaml, and RUNBOOK.md for the env vars)
FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    TZ=Asia/Kolkata \
    MODE=schedule \
    RUN_TIMES=08:20:morning,16:45:evening \
    PUBLISH=0 \
    STATE_DIR=/state \
    HEALTH_PORT=8080 \
    GRACE_MINUTES=90

RUN apt-get update \
 && apt-get install -y --no-install-recommends ca-certificates curl tzdata \
 && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# The pins first, so a code change does not rebuild the wheels.
COPY requirements.txt /app/requirements.txt
RUN pip install --no-cache-dir -r requirements.txt

COPY . /app

# The scripts are executed directly, so the image must not depend on the file modes in the checkout.
RUN chmod +x /app/docker/*.sh

# Fail the build, not the first run, if the model cannot import.
RUN python3 -c "import numpy, pandas, model; print('numpy', numpy.__version__, 'pandas', pandas.__version__, 'model ok')"

RUN mkdir -p /state && chmod 0777 /state
VOLUME ["/state"]
EXPOSE 8080

# Healthy means today's run happened and succeeded, not that the process is up.
HEALTHCHECK --interval=5m --timeout=15s --start-period=5m --retries=2 \
  CMD ["python3", "docker/health.py"]

ENTRYPOINT ["/app/docker/entrypoint.sh"]
