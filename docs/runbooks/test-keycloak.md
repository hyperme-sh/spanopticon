# Verify TEST broker recovery and browser sign-in

Use Bash and GitHub CLI with Actions read access to FyberLabs/infra.
These commands read existing CI evidence. They never call a login, payment
or posting endpoint. Keep raw job logs, credentials and session data private.

## Find the rollout

```bash
repo=FyberLabs/infra
gh run list -R "$repo" -b main -w stacks-test-vm-deploy.yml -L 20 \
  --json databaseId,createdAt,conclusion,url
read -rp 'Deployment run ID: ' deploy
gh run view "$deploy" -R "$repo" --json headSha,conclusion,jobs \
  --jq '.headSha, .conclusion, (.jobs[] | [.name,.conclusion,.url])'
gh run view "$deploy" -R "$repo" --log |
  grep -E 'Selected TEST image for keycloak:|plane-test-keycloak-1 (Running|Recreated|Started)|TEST-STATE keycloak |TEST issuer stage:|test binding installed'
```

Require a successful deploy job. Record its URL, selected Keycloak tag and
these observations together in one attempt.

1. Compose reports both `Recreated` and `Started`. A retained `Running`
   container gives steady-state evidence only.
2. Count `TEST issuer stage: waiting for issuer discovery` messages.
   Zero means the retry was untested. A Docker snapshot retry is unrelated.
3. Confirm bootstrap configuration, administrator login, server version,
   client lookup and stable Keycloak state. A wait followed by failure
   does not demonstrate recovery.

VM output is buffered. Do not calculate startup time from adjacent Actions
timestamps. If Compose fails before discovery, record the failed step and
check the separate guest probe restoration step. A successful binding
installation can coexist with a failed deployment.

## Check both browser runs after recovery

```bash
gh run list -R "$repo" -w 468279281 -b main -L 20 \
  --json databaseId,createdAt,conclusion,url
read -rp 'Static parity run ID: ' parity
read -rp 'Fresh PKCE sign-in run ID: ' pkce
for run in "$parity" "$pkce"; do
  gh run view "$run" -R "$repo" --json jobs --jq \
    '.jobs[] | select(.name=="browser") | [.url,.conclusion,(.steps[] | select(.name|startswith("Verify ")) | [.name,.conclusion])]'
  gh run view "$run" -R "$repo" --log |
    grep -E 'TEST SIWE enrolled and mapped|TEST duplicate delivery, synthetic access, three captures, sample attestation and SIWE passed|TEST PKCE passed /forum/?$'
done
```

Require successful browser jobs and the applicable verification step in
each. Check the two distinct paths `/forum` and `/forum/`. A skipped browser
job, a build or a separate Squad roster check cannot establish sign-in.
Static parity covers synthetic access, capture-only social destinations,
duplicate delivery, sample attestation and mapped SIWE. Never substitute
real funds or live posts. If evidence is missing, record the gap and use
the authorized TEST CI path. Do not force an issuer restart.

Finish with the [scheduled integration check](test-scheduler.md).
[Deployment](https://github.com/FyberLabs/infra/actions/runs/52096598960/job/161087571832),
[parity](https://github.com/FyberLabs/infra/actions/runs/52097477557) and
[PKCE](https://github.com/FyberLabs/infra/actions/runs/52097503956) are examples.
