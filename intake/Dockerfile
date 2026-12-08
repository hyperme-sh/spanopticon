FROM python:3.15-slim-bookworm
WORKDIR /app
COPY intake/requirements.lock /app/requirements.lock
RUN python -m pip install --no-cache-dir --only-binary=:all: --require-hashes -r requirements.lock
COPY intake /app/intake
USER 10001:10001
ENTRYPOINT ["python", "-m", "intake"]
