# Organization membership consistency

Run `scripts.test_vm_nightly.membership_consistency.check` only in an isolated
fixture with an administrator, one organization and a disposable user without
any grants. Use tenant sessions without a selected organization. The check
grants and revokes membership and compares organization discovery with the
authority decision before and after each change. Do not schedule on shared TEST.
