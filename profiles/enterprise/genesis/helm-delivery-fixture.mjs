import { withNetworkLease } from './network-lease.mjs';
import assert from 'node:assert/strict';
import { deliverSecrets } from './helm-secrets.mjs';
import { read } from './common.mjs';

const [directory, pins, namespace, kubectl, pass] = process.argv.slice(2);
const paths = { directory: directory + '/public', pins, key: directory + '/reconciler/delegate.pem',
  state: directory + '/reconciler/services.json' };
const settings = read(directory + '/fixture-services.json', true);
const status = { revokedKids: [], revokedDelegateIds: [] };
const deliver = action => deliverSecrets(settings, paths, status, namespace, kubectl, action);
const options = { kubectl, namespace, networkId: read(pins, true).networkId };
if (pass === 'install') {
  await assert.rejects(withNetworkLease(options, () => { throw new Error('simulated failure'); }),
    /simulated failure/);
}
await withNetworkLease(options, async () => {
  await assert.rejects(withNetworkLease(options, () => assert.fail('concurrent writer admitted')),
    /already held/);
  if (pass === 'install') {
    assert.throws(() => deliver('reuse'), /service-key-alpha/);
    const original = settings.services[0].keySetting;
    settings.services[0].keySetting = 'KEYCLOAK_CLIENT_KEY_ID';
    assert.throws(() => deliver('create'), /reserved keySetting/);
    settings.services[0].keySetting = original;
    deliver('create');
  }
  deliver('reuse');
  status.revokedKids = [read(paths.state, true)[0].certificate.kid];
  assert.throws(() => deliver('reuse'), /service certificate/);
  console.log('Verified per-service Secret delivery', pass);
});
