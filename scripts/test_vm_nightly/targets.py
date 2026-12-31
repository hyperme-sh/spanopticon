"""Canonical TEST plane VM constants (stacks/test-vm)."""
from __future__ import annotations

VM_NAME = "vm-test-plane-spano-eus2"
RESOURCE_GROUP = "rg-test-spano-eus2"
COMPOSE_PROJECT = "plane-test"
PLANE_REPOSITORY = "hyperme-sh/plane"

REQUIRED_ENV = (
    "STACKS_TEST_SSH_TARGET",
    "TEST_SSH_KEY",
    "STACKS_TEST_JUMP_HOST",
    "STACKS_TEST_KNOWN_HOSTS",
)

SUITE_NAMES = (
    "plane-health",
    "keycloak-health",
    "payment-history",
    "payment-usage",
    "payment-lease",
    "payment-invoice",
    "payment-obligations",
    "payment-obligation-rails",
    "payment-bank-journal",
    "payment-refund-journal",
    "payment-transfer-journal",
    "payment-capture-journal",
    "payment-usd-status",
    "payment-payouts",
    "payment-accounting-http",
    "pricing-http",
    "hypermesh-web",
    "conductor-accounting",
    "aiuditor-content-review",
)