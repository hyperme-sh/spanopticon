"""Canonical TEST plane VM constants (stacks/test-vm)."""
from __future__ import annotations

VM_NAME = "vm-test-plane-spano-eus2"
RESOURCE_GROUP = "rg-test-spano-eus2"
COMPOSE_PROJECT = "plane-test"
PLANE_REPOSITORY = "hyperme-sh/plane"

REQUIRED_ENV = (
    "STACKS_TEST_SSH_TARGET",
    "TEST_SSH_KEY",
    "AZURE_CLIENT_ID",
    "AZURE_TENANT_ID",
    "AZURE_SUBSCRIPTION_ID",
)

SUITE_NAMES = (
    "plane-health",
    "keycloak-health",
    "payment-accounting-http",
    "pricing-http",
    "hypermesh-web",
    "conductor-accounting",
)