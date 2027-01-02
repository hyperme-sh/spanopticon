FROM node:24-bookworm-slim
COPY --chmod=0444 compose-run.mjs /app/compose-run.mjs
COPY --chmod=0444 verify.mjs /app/verify.mjs
USER 1000:1000
ENTRYPOINT ["node", "/app/verify.mjs", "/network", "/network/pins.json", "/reconciler/delegate.pem"]
