"""Stage private startup nightly fixtures under \$TMPDIR/startup-owner-fixture."""
from __future__ import annotations

import base64
import json
import os
import stat
from pathlib import Path


def stage(env: dict | None = None) -> Path:
    environment = os.environ if env is None else env
    tmp = (environment.get("TMPDIR") or "").strip()
    if not tmp:
        raise ValueError("TMPDIR required for startup fixture staging")
    identity_payload = environment.get("STARTUP_IDENTITY_FIXTURE_BUNDLE", "").strip()
    consumers_payload = environment.get("STARTUP_CONSUMERS_FIXTURE_BUNDLE", "").strip()
    if not identity_payload or not consumers_payload:
        raise ValueError(
            "Startup nightly refused: STARTUP_IDENTITY_FIXTURE_BUNDLE and "
            "STARTUP_CONSUMERS_FIXTURE_BUNDLE must be provisioned on the "
            "test GitHub Environment (Key Vault sync)."
        )
    root = Path(tmp).resolve(strict=True) / "startup-owner-fixture"
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    for name, payload in (("fixture.json", identity_payload), ("consumers.json", consumers_payload)):
        target = root / name
        raw = base64.b64decode(payload, validate=True)
        json.loads(raw)
        target.write_bytes(raw)
        target.chmod(stat.S_IRUSR | stat.S_IWUSR)
    return root


def main() -> int:
    stage()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())