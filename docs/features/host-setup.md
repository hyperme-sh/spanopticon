# Existing TEST Host membership

The full TEST VM nightly requests the fixed guest operation `host-setup`.
Staged User verifies an existing marketplace Host grant, the session lookup
and denial controls through the [Plane contract](https://github.com/hyperme-sh/plane/blob/main/docs/features/host-setup.md).
Only an exact success marker counts. The scheduler receives no credentials,
subjects or organization records. A missing operator-managed account or
binding is a failed prerequisite. This check never registers a device.
See the [startup architecture](https://github.com/hyperme-sh/docs/blob/main/architecture/startup-consumers.md).

After Compose health passes, the full nightly reports existing membership and
registration authority separately. A failed Host check leaves the lane red
while the other check and service suites run. The summary includes only fixed
Host outcomes. A failed membership check alone cannot distinguish an absent
grant from an unavailable service.
