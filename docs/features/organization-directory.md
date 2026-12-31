# Organization directory

The [HM-041](https://github.com/hyperme-sh/docs/blob/main/planning/roadmap.md)
case `scripts.test_vm_nightly.organization_directory.check` uses an authorized
tenant admin client and a known organization. Supply an ASCII legal name
up to 256 characters without wildcard characters that matches only this
organization. The case compares detail with filtered pages through User,
including an empty trailing page. It performs no writes. See the
[Plane contract](https://github.com/hyperme-sh/plane/pull/128).
