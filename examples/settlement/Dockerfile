FROM python:3.15-slim-bookworm
WORKDIR /app
COPY examples/settlement/requirements.lock /app/requirements.lock
RUN python -m pip install --no-cache-dir --only-binary=:all: --require-hashes -r requirements.lock
COPY examples/settlement /app/examples/settlement
RUN useradd --uid 10001 --create-home service
USER 10001
CMD ["python", "-m", "uvicorn", "examples.settlement.server:create_app", "--factory", "--host", "0.0.0.0", "--port", "8000"]
