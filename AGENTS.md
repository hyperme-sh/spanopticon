## Standing rules and design docs

Hypermesh standing operating rules are maintained once in [FyberLabs/infra `AGENTS.md`](https://github.com/FyberLabs/infra/blob/main/AGENTS.md) (**R1** for one copy of global rules; **R57** for cross-repo PR ordering). Public design, architecture, the roadmap, and payments live in [hyperme-sh/docs](https://github.com/hyperme-sh/docs). This file keeps Spanopticon-only agent instructions; do not restate infra rules here.

# Spanopticon

Spanopticon owns deployment templates, coordinated release metadata, and the
cross-service verification lane for Hypermesh. Service implementations stay in
their own repositories.

## Contract-then-spec

For features that span services, follow the **Contract-then-spec** chain:

1. **Contract** — `hyperme-sh/plane` (or the repo that owns the API contract)
   lands the durable contract doc and contract tests first.
2. **Executable spec** — open a **draft** Spanopticon PR that adds or updates the
   cross-service integration or end-to-end suite (Compose/Helm ephemeral checks,
   `spanopticon-integration`, TEST-VM nightly cases, startup consumer matrix, or
   Keycloak realm bootstrap) that encodes the intended behavior against current
   main.
3. **Implementation** — merge the service PR(s) that implement the feature.
4. **Sign-off** — mark the Spanopticon test PR ready for review; merge with green
   CI once the service change is on main and the spec passes.

Spanopticon owns: cross-service integration and e2e suites, ephemeral Compose and
Helm PR workflows, TEST-VM nightly verification (`test-vm-nightly.yml`),
startup identity and consumer nightly (`startup-nightly.yml`), and Keycloak realm
bootstrap (`keycloak-realm-bootstrap.yml`). Nightly timing and VPN scheduler
dispatches are owned by **FyberLabs/infra**; this repo exposes `workflow_dispatch`
entry points only.

On pull requests and in agent chat, run **unit and contract tests** only. Full
integration, startup nightly, and TEST-VM suites run in CI on main via infra
scheduler dispatch or owner-authorized workflow runs — not by hand on shared hosts
(infra **R6**).

## Local checks (agents)

From the repo root (Python 3.11+; install `requirements-deployment.txt` before the
full `validate` workflow parity):

```sh
python3 scripts/check_workflow_triggers.py
python3 -m unittest discover -s tests -v
```

`check_workflow_triggers.py` rejects `on.schedule` in any workflow and enforces
the VPN scheduler contract on `test-vm-nightly.yml`, `startup-nightly.yml`, and
`spanopticon-integration.yml` (`workflow_dispatch` with `scheduler_occurrence`,
fork guard, and `EXTERNAL_CI_ACTOR_ID`). Do not add GitHub cron schedules here;
infra dispatches these lanes.

PR CI also runs ephemeral Compose integration and enterprise Helm smoke when
relevant paths change; agents do not run those scripts on shared resources.

Startup consumer nightly behavior and case matrix: [docs/startup-consumer-nightly.md](docs/startup-consumer-nightly.md).

## Component dependencies

Components never call, pin, or import workflows or code from their parent or
consumer repo. The parent pulls the component's version-tagged artifact.

## Payments: Connect only

Hosted Hypermesh payments follow [payments design in hyperme-sh/docs](https://github.com/hyperme-sh/docs/blob/main/design/payments-connect-fiat.md): Stripe Connect only, with no Stripe Checkout in Hypermesh's payment flow. Packaged and self-hosted Spanopticon ships only the bundled fake payment system.