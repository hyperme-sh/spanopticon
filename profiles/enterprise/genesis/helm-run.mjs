import { existsSync } from 'node:fs';
import { registerPrivate } from './admin.mjs';
import { read, requireField } from './common.mjs';
import { deliverSecrets } from './helm-secrets.mjs';
import { withNetworkLease } from './network-lease.mjs';
import { verifiedContext } from './verify-records.mjs';

process.umask(0o077);
try {
  const [action, ...names] = process.argv.slice(2);
  requireField(action === 'create' || action === 'reuse', 'service action');
  const paths = { directory: '/network', pins: '/network/pins.json',
    key: '/reconciler/delegate.pem', state: '/private/services.json' };
  const admin = { ...read('/config/admin.json', true), keyFile: '/reconciler/admin.key' };
  const settings = read('/config/services.json', true);
  const reserved = ['KEYCLOAK_CLIENT_KEY_ID', 'KEYCLOAK_ISSUER', 'KEYCLOAK_JWKS_URL'];
  requireField(names.length === settings.services.length && settings.services.every(
    ({ name, keySetting }) => names.includes(name) && !reserved.includes(keySetting)), 'service inventory');
  const kubectl = '/usr/local/bin/kubectl';
  const namespace = process.env.POD_NAMESPACE;
  const pod = { name: process.env.POD_NAME, uid: process.env.POD_UID };
  const networkId = read(paths.pins, true).networkId;
  await withNetworkLease({ kubectl, namespace, pod, networkId }, async () => {
    const revocations = read('/config/revocations.json', true);
    // Resume partial installs from persistent state without minting replacement keys.
    const mode = action === 'create' && !existsSync(paths.state) ? 'create' : 'reuse';
    if (mode === 'create') verifiedContext(paths.directory, paths.pins, paths.key);
    await registerPrivate(settings, paths, revocations, admin, undefined, mode);
    deliverSecrets(settings, paths, revocations, namespace, kubectl, action);
  });
} catch {
  console.error('Helm service reconciliation failed');
  process.exitCode = 1;
}
