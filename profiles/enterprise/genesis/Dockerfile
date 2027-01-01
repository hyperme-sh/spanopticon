FROM node:24-alpine
COPY verify.mjs /app/verify.mjs
ENTRYPOINT ["node", "/app/verify.mjs", "/network", "/network/pins.json", "/reconciler/delegate.pem"]
