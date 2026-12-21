# The API server and the worker: one image, two commands (docker-compose.yml). Built from the
# repository root, because the checked written explanations live in data/eval.

# ---- stage 1: the locked packages ----------------------------------------------
FROM python:3.12-slim@sha256:191083cdf6c7bda8c76158983163ead5d5cf7b77cf3033e805bb0f5296f51b4b AS packages
COPY backend/requirements.lock /tmp/requirements.lock
# --require-hashes: only the exact files the lock names.
RUN pip install --no-cache-dir --root-user-action=ignore --require-hashes --no-deps \
    --prefix=/packages -r /tmp/requirements.lock

# ---- stage 2: runtime ----------------------------------------------------------
FROM python:3.12-slim@sha256:191083cdf6c7bda8c76158983163ead5d5cf7b77cf3033e805bb0f5296f51b4b
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 \
    NOCAP_STORAGE_DIR=/data/uploads \
    NOCAP_EXPLANATION_CACHE=/data/cache/explanations.sqlite3

COPY --from=packages /packages /usr/local
# The same layout as the repository: nocap finds data/eval two folders up (nocap.evaluation).
COPY backend/nocap /app/backend/nocap
COPY data/eval/references.json data/eval/templates.json /app/data/eval/

# HIGH CVEs with a Debian fix the pinned base image does not carry yet (image-scan gate).
RUN apt-get update \
    && apt-get install -y --only-upgrade --no-install-recommends libc6 libc-bin libssl3t64 openssl openssl-provider-legacy libzstd1 passwd login.defs \
    && rm -rf /var/lib/apt/lists/*

# Never run as root. The code stays read-only for this user; only /data is its to write.
RUN useradd --system --uid 10001 --no-create-home nocap \
    && install -d -o nocap -g nocap -m 0700 /data/uploads /data/cache
USER nocap
WORKDIR /app/backend
EXPOSE 8000

# The tables first, then the server. No access log: nocap writes its own, without paths.
CMD ["sh", "-c", "python -m nocap.db && exec uvicorn nocap.api.app:app_from_env --factory --host 0.0.0.0 --port 8000 --no-access-log --log-level warning --proxy-headers --forwarded-allow-ips \"${FORWARDED_ALLOW_IPS:-}\""]
