"""On-demand TEST Gateway checks using only the two existing fixture keys."""
import json
import os
import re
import time

from startup.consumer_nightly import CONTROL_TENANT, GatewayChecks
from startup.nightly import exchange
from .stage_fixtures import VAULT, consumer_fields, control_key

RENTER = "5554b4d4-13c6-56d8-82b5-8502cb6fa20f"
GATEWAY = "https://api.test.hyperme.sh"
TARGETS = {
    "catalog_id": "llama-3.1-8b-q4",
    "foreign_catalog_id": "llama-3.1-8b-q4-nx",
    "foreign_tenant_id": "69d6d445-efc0-5e04-8bfc-4e171077f51f",
}


class Qualification(GatewayChecks):
    tenant = RENTER
    urls = {"gateway": GATEWAY}
    targets = TARGETS

    def __init__(self, fixture):
        if (fixture["environment"] != "test" or fixture["tenant_id"] != RENTER
                or fixture["origins"]["gateway"] != GATEWAY):
            raise ValueError("Unexpected TEST fixture")
        fields, self.key = consumer_fields(fixture)
        if (not isinstance(self.key, str) or not re.fullmatch(r"[a-f0-9]{16}\.[A-Za-z0-9_-]{43}", self.key)
                or fields["key_prefix"] != self.key.split(".")[0]
                or any(fields[name] != value for name, value in TARGETS.items())):
            raise ValueError("Gateway fixture drift")
        self.control = control_key(fixture["runtime"], self.key)
        self.request = exchange

    def control_credential(self):
        return self.control

    def visible(self, tenant, key, expected, forbidden):
        status, reply = self.get("gateway", "/v1/models", tenant=tenant, token=key)
        if status != 200 or reply["object"] != "list" or not isinstance(reply["data"], list):
            raise ValueError("Unexpected Gateway response")
        models = {item["id"] for item in reply["data"]}
        if forbidden in models:
            raise ValueError("Catalog isolation failed")
        return expected in models

    def run(self):
        deadline = time.monotonic() + 360
        agx, nx = TARGETS["catalog_id"], TARGETS["foreign_catalog_id"]
        while time.monotonic() < deadline:
            renter = self.visible(RENTER, self.key, agx, nx)
            control = self.visible(CONTROL_TENANT, self.control, nx, agx)
            if renter and control:
                return self.gateway_key_scope()
            print(f"TEST catalog visible AGX64-1={renter} J4012-1={control}", flush=True)
            time.sleep(10)
        raise TimeoutError("Gateway catalogs pending")


if __name__ == "__main__":
    try:
        if not __debug__ or os.environ["STARTUP_KEY_VAULT"] != VAULT:
            raise ValueError("Invalid qualification environment")
        Qualification(json.loads(os.environ["STARTUP_TEST_FIXTURES"])).run()
    except Exception:
        raise SystemExit("TEST Gateway qualification failed") from None
    print("Both TEST catalogs passed visibility, tenant isolation and inference")
