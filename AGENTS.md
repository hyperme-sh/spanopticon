## Standing rules and design docs

Hypermesh standing operating rules live in
[FyberLabs/infra `AGENTS.md`](https://github.com/FyberLabs/infra/blob/main/AGENTS.md).
Public design, architecture, the roadmap, and payments live in
[hyperme-sh/docs](https://github.com/hyperme-sh/docs). This file keeps
Spanopticon-only agent instructions; do not restate infra rules or internal
process vocabulary here.

# Spanopticon

Spanopticon is **not** a Hypermesh service. It is Compose and Helm deployment
and integration packaging: the runnable **control plane** (Auth, ACL, Edge,
Keycloak, Plane, Portal, and similar) is core to a deployment, while services
below the data plane (for example AI, AIuditor, Gateway, TURN) can be optional
depending on the preset. See
[D24 — Spanopticon is deployment integration](https://github.com/hyperme-sh/docs/blob/main/design/v0-plus-design-paper.md#d24-spanopticon-is-deployment-integration).
This repository maintains coordinated release metadata and hosts cross-service
verification scenarios. Service implementations stay in their own repositories.

## Contract-then-spec

Cross-repo features follow the
[contract-then-spec sequence](https://github.com/hyperme-sh/docs/blob/main/architecture/delivery-shapes.md#contract-then-spec-delivery-sequence)
in hyperme-sh/docs. Spanopticon's role in that sequence:

1. **Plane contract** lands first in the owning repository (often
   `hyperme-sh/plane`).
2. **Executable spec** — open a **draft** pull request here that adds or updates
   the integration scenario (Compose/Helm checks, `spanopticon-integration`,
   TEST-VM nightly cases, startup consumer matrix, or Keycloak realm bootstrap)
   that encodes the intended behavior against current `main`.
3. **Implementation** — merge the service pull request(s) that implement the
   feature.
4. **Spanopticon spec merge** — merge the draft spec pull request once the
   service change is on `main` and the scenario passes, following the standing
   merge rules in
   [FyberLabs/infra `AGENTS.md`](https://github.com/FyberLabs/infra/blob/main/AGENTS.md).
   That merge is the integration step in the canonical sequence, not a separate
   product sign-off.

Infra, Docs, and optional marketing steps from the canonical table remain in
their owning repositories.

## Workflows and integration timing

Spanopticon hosts: cross-service integration and e2e suites, ephemeral Compose
and Helm PR workflows, TEST-VM nightly verification (`test-vm-nightly.yml`),
startup identity and consumer nightly (`startup-nightly.yml`), and Keycloak
realm bootstrap (`keycloak-realm-bootstrap.yml`). **FyberLabs/infra** owns VPN
scheduler timing and dispatches; this repository forbids `on.schedule` and
exposes `workflow_dispatch` entry points only.

In **service and library** repositories, agents and pull requests should run
**unit and contract tests** only. Full integration, startup nightly, and
TEST-VM suites run on `main` when infra dispatches them — not by hand on shared
hosts.

In **this** repository, run local unit and contract checks from the repo root;
do not run the full integration suites locally on shared resources. Pull request
CI may still run ephemeral Compose integration and enterprise Helm smoke when
relevant paths change.

## Local checks (agents)

From the repo root (Python 3.11+; install `requirements-deployment.txt` and
`requirements-test.txt` before the full `validate` workflow parity):

```sh
python3 -m pip install -r requirements-deployment.txt
python3 -m pip install --only-binary=:all: --require-hashes -r requirements-test.lock
python3 scripts/check_workflow_triggers.py
python3 -m unittest discover -s tests -v
```

`check_workflow_triggers.py` rejects `on.schedule` in any workflow and enforces
the VPN scheduler contract on `test-vm-nightly.yml`, `startup-nightly.yml`, and
`spanopticon-integration.yml` (`workflow_dispatch` with `scheduler_occurrence`,
fork guard, and `EXTERNAL_CI_ACTOR_ID`). Do not add GitHub cron schedules here;
infra dispatches these lanes.

Startup consumer nightly behavior and case matrix: [docs/startup-consumer-nightly.md](docs/startup-consumer-nightly.md).

## Component dependencies

Components never call, pin, or import workflows or code from their parent or
consumer repo. The parent pulls the component's version-tagged artifact.

## Payments: Connect only

Hosted Hypermesh payments follow [payments design in hyperme-sh/docs](https://github.com/hyperme-sh/docs/blob/main/design/payments-connect-fiat.md): Stripe Connect only, with no Stripe Checkout in Hypermesh's payment flow. Packaged and self-hosted Spanopticon ships only the bundled fake payment system.
