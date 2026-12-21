# Fleet templates

Plane and Gateway publish independently. Supply each deployment's selected
semver tag to the Compose or Helm templates. Fleet inventory qualification remains available through `scripts/qualify_fleet.py`
when `fleet/test.json` is configured; the retired no-op workflow no longer runs in CI.
