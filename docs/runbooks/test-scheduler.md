# Check Spanopticon TEST scheduler runs

Use Bash and GitHub CLI with read access to Spanopticon Actions. Inspect
existing scheduled runs here. The VPN scheduler owns occurrence identity.
For a fresh [full TEST startup run](../startup-consumer-nightly.md#run-the-full-startup-suite-on-demand), use the separate manual option.
Do not replay a scheduler payload, SSH to TEST or invoke the suites by hand.

The pricing probe preserves first-attempt SSH diagnostics on stderr. Only
an SSH banner timeout with exit 255 and empty stdout gets one retry.
Host key and authentication failures remain visible.

## Select the three independent runs

```bash
repo=hyperme-sh/spanopticon
for lane in spanopticon-integration test-vm-nightly startup-nightly; do
  gh run list -R "$repo" -w "$lane.yml" -b main -e workflow_dispatch -L 3 \
    --json databaseId,displayTitle,createdAt,conclusion,url
done
read -rp 'Integration, TEST VM nightly and startup nightly IDs: ' hourly vm startup
for run in "$hourly" "$vm" "$startup"; do
  gh run view "$run" -R "$repo" --json url,headSha,conclusion,jobs --jq \
    '.url,.headSha,.conclusion,(.jobs[] | [.name,.conclusion,.url,(.steps[] | select(.conclusion=="failure") | .name)])'
done
gh run view "$hourly" -R "$repo" --log | grep -F '"suites":'
```

Check the external occurrence time, successful scheduler authorization and
actual TEST workload steps. To check a rollout, choose an occurrence
after [broker recovery](test-keycloak.md). A queued, cancelled or skipped
workload leaves that lane unverified.

| Lane | What to check in CI |
| --- | --- |
| Hourly | A passed summary with `ok` for payment-accounting-http, pricing-http, hypermesh-web, conductor-accounting and keycloak-health. |
| TEST VM nightly | Successful TEST VM workload including Compose and all selected nightly suites. An hourly pass cannot clear a nightly failure. |
| Startup nightly | Successful identity, consumer fixture staging and checks, and Portal broker login, session and logout. Inspect the first failed step in each job. |

Current hourly runs also report `payment-history`. The result `empty-list`
covers empty history only. Only `detail-and-isolation` demonstrates
the populated case. Never create a payment to change coverage. Older
runs may predate this check. See the [six-suite example](https://github.com/hyperme-sh/spanopticon/actions/runs/52185718026).

## Investigate without replaying API calls

```bash
for run in "$vm" "$startup"; do
  gh run view "$run" -R "$repo" --log-failed |
    grep -oE 'TEST probe refused or failed|"suite": "[a-z-]+"|Unable to resolve the declared TEST startup fixture|portal-keycloak-browser failed at [a-z-]+|"status": "failed"'
done
```

- For a refused probe, correlate the Plane tag with the deployment's
  guest binding installation. The harness in `scripts/test_vm_integration.py`
  comes from the running Plane tag. A missing file or changed tag fails
  qualification. Inspect the first failing suite before assuming later
  suites ran. A generic refusal alone cannot identify a service defect.
- For fixture staging failures, check Azure login and the staging step
  separately. With environment metadata access, compare names only against
  Infra's TEST declaration. These listings cannot prove vault access.

```bash
gh api "repos/$repo/environments/test/variables" --paginate --jq '.variables[].name'
gh api "repos/$repo/environments/test/secrets" --paginate --jq '.secrets[].name'
```

Expect KC_TEST_KEYCLOAK_URL, STARTUP_TEST_FIXTURES, STARTUP_KEY_VAULT,
STACKS_TEST_JUMP_HOST, STACKS_TEST_KNOWN_HOSTS and STACKS_TEST_SSH_TARGET.
The credential names are AZURE_CLIENT_ID, AZURE_TENANT_ID,
AZURE_SUBSCRIPTION_ID and TEST_SSH_KEY. Keep values out of reports.
If access is denied, report the metadata gap. Never fetch vault values
or assemble fixture bundles for diagnosis.

- For provider-link or identity failures, inspect the last completed stage.
  Keycloak health alone cannot establish Portal login or realm bootstrap.
  Do not dispatch a live realm reconciliation to diagnose a login failure.
- After a fix, check each scheduled run again. The successful
  [hourly run](https://github.com/hyperme-sh/spanopticon/actions/runs/52099256871)
  does not establish that either nightly workflow passed for
  [#264](https://github.com/hyperme-sh/spanopticon/issues/264).

## AIuditor PostgreSQL

In the hourly run, inspect the independent `aiuditor-postgres` job. It uses
the highest AIuditor `vMAJOR.MINOR.PATCH` tag and its frozen dependencies on
a GitHub-hosted runner with disposable PostgreSQL 17.12. No TEST database,
SSH key or cloud login is needed. The VPN dispatch is authorized again in
the job. AIuditor's original `scripts/check-postgres.sh` expects a native
GitHub schedule, so Spanopticon runs its pytest command under the real
dispatch identity.

Check the job summary for the AIuditor tag and commit, the total number of
passing cases and three explicit results from `test_content_review_outbox_postgres`.

- `test_rules_only_owner_transaction[False]` verifies commit.
- `test_rules_only_owner_transaction[True]` verifies rollback.
- `test_refusal_batch_persists_and_restart` verifies refusal replay. A fresh
  store must still suppress refused content and allow unrelated text.

Each case must pass exactly once.
A missing, duplicate or skipped required case fails verification, as does
any failed, errored or skipped test in the suite. The shared TEST probes
report separately.
