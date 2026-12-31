# Decision integration draft

The [HM-046](https://github.com/hyperme-sh/docs/blob/main/design/ai-service.md)
scenario in scripts/decision_spec.py expects two isolated synthetic tenant
policies for chat, one allowing fixture-model and one denying it. The CI adapter
must send service bearer tokens and a matching X-Tenant-ID to the internal
decision route. It reads Plane migration 0084 attempt and usage rows by tenant,
caller, class and request UUID and checks for corresponding customer usage.

The contract test exercises the assertions against synthetic responses only.
The integration lane is pending service deployment and caller fixtures.
