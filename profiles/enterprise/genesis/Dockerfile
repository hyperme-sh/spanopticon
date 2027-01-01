FROM node:24-alpine
COPY --chmod=0444 verify.mjs /app/verify.mjs
USER 1000:1000
ENTRYPOINT ["node", "/app/verify.mjs", "/network", "/network/pins.json", "/reconciler/delegate.pem"]
