# Staged User ban probe

The full TEST VM nightly runs the host-authority probe inside User.
It requires the permanent TEST registration group ban to be active in
Plane and the same UUID to be unbanned as a user and device. User reads
the host caller credential locally and calls the
[Plane predicate](https://github.com/hyperme-sh/plane/pull/66) with a
separate credential. No database, token or subject inventory goes to CI.
The check fails on absent configuration or a mismatched answer.
Keep this spec in draft until the staged route and authoritative fixture
are installed. It neither creates nor modifies a ban.

The staged [operator write path](https://github.com/hyperme-sh/plane/pull/70)
must reject an absent session with 401 and an invalid session with 403.
The probe uses a fresh device UUID and requires no-store on both responses.
A 503 does not qualify. This checks denial only. Successful create and lift
still require a provisioned TEST operator and separate qualification.
