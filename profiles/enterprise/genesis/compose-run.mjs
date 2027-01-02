import { read } from './common.mjs';
import { reconcile } from './reconcile.mjs';

process.umask(0o077);
try {
  const paths = { directory: '/network', pins: '/network/pins.json',
    key: '/reconciler/delegate.pem', state: '/private/services.json' };
  const admin = { ...read('/config/admin.json', true), keyFile: '/reconciler/admin.key' };
  const rollout = JSON.parse(process.argv[3] ?? '{}');
  if (!rollout || typeof rollout !== 'object' || Array.isArray(rollout) ||
      Object.values(rollout).some(kid => typeof kid !== 'string' || !/^[a-f0-9]{64}$/.test(kid))) {
    throw new Error('Missing or invalid rollout confirmation');
  }
  await reconcile(process.argv[2], read('/config/services.json', true), paths,
    read('/config/revocations.json', true), admin, '/delivery', undefined, rollout);
} catch (error) {
  console.error(error.message.startsWith('Missing or invalid ') ? error.message : 'Service reconciliation failed');
  process.exitCode = 1;
}
