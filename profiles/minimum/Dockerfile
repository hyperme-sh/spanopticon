FROM python:3.15-slim-bookworm
WORKDIR /app
COPY examples/operator/requirements.lock requirements.lock
RUN python -m pip install --no-cache-dir --only-binary=:all: --require-hashes -r requirements.lock
COPY examples/operator/identity.py examples/operator/common.py examples/operator/passwords.py examples/operator/
COPY profiles/minimum/service.py profiles/minimum/migrate.py profiles/minimum/client.py profiles/minimum/
USER 10001:10001
