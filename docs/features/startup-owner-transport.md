# TEST owner reconciliation

The 06:11 UTC VPN dispatch runs both startup suites through the
[private guest transport](https://github.com/FyberLabs/infra/pull/5377).
Only the execution steps receive the existing TEST SSH binding. Host keys
are pinned on both hops. The SSH identity stays in the job's private tmpfs.
Each User, Auth or ACL step sends its mapping fingerprint and a short-lived
proof of that owner's credential on stdin. No credential is sent to a public
reconcile URL. A refusal stops the step without retrying through Edge.

[Startup identity](../../startup/nightly.py) exercises ordered retry and
repeat reconciliation against staged User, Auth and ACL, then verifies
the resolved identity, organization grants and denials.
[Startup consumers](../../startup/consumer_nightly.py) repeats the same
private calls through concurrent commands with a shared checkpoint, then
checks the independent ACL grant boundaries and scoped resource reads.
The Keycloak command retains its dedicated observer. Public consumer reads
remain unchanged. See [startup consumers](https://github.com/hyperme-sh/docs/blob/main/architecture/startup-consumers.md).

The version 2 TEST mapping uses the P-384 public point validator from
[controlplane-identity #72](https://github.com/hyperme-sh/controlplane-identity/pull/72).
Both nightly suites and their owner commands reject legacy P-256 TEST
mappings before making owner requests. Infra must provision a compatible
mapping before activation. The nightly never replaces a stored mapping.
The version 1 Entra contract stays on its existing revision.
The TEST runtime declaration must name `mapping_p384` and its dedicated `test-fixture-startup-mapping-p384` slot. There is no fallback to the older slot.

## TEST Host registration

The full TEST VM nightly calls the fixed guest operation
`host-registration-authority` with no input. Only the exact
`host-registration-authority-confirmed` line confirms that
[Plane](https://github.com/hyperme-sh/plane/blob/main/docs/features/host-setup.md)
checked the designated existing member and obtained a current ban decision
from User. Missing operator prerequisites fail the check. This verifies
authority without attempting device enrollment, approval or activation.
See the [startup architecture](https://github.com/hyperme-sh/docs/blob/main/architecture/startup-consumers.md).

The shared SSH helper retries an input-free probe once when OpenSSH exits
255 with no stdout and the exact two-line proxy banner timeout before the
guest session starts. Both attempts use the same pinned configuration.
Owner submissions with stdin, authentication failures, ambiguous connection
losses and failed probe results propagate immediately.
