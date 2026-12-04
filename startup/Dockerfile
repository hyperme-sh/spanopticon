# keycloak-owner is the unpacked, verified owner tooling archive build context.
FROM python:3.15-slim-bookworm
WORKDIR /app
COPY startup /app/startup
COPY --from=keycloak-owner keycloak /opt/keycloak-owner
ENV PYTHONDONTWRITEBYTECODE=1 STARTUP_KEYCLOAK_TOOL=/opt/keycloak-owner/startup_identity.py
USER 65532:65532
ENTRYPOINT ["python", "-m", "startup.bootstrap"]
