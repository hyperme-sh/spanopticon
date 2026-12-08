FROM python:3.15-slim-bookworm
WORKDIR /app
COPY LICENSE /app/LICENSE
COPY examples/operator/requirements.lock /app/requirements.lock
RUN python -m pip install --no-cache-dir --only-binary=:all: --require-hashes -r requirements.lock
COPY examples/operator /app/examples/operator
COPY examples/settlement /app/examples/settlement
RUN useradd --uid 10001 --create-home service && mkdir /state && chown service:service /state
USER 10001
ARG SOURCE_COMMIT
LABEL org.opencontainers.image.source="https://github.com/hyperme-sh/spanopticon" \
      org.opencontainers.image.revision=$SOURCE_COMMIT
