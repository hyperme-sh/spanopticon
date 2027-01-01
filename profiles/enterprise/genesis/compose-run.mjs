import { read } from './common.mjs';
import { reconcile } from './reconcile.mjs';

process.umask(0o077);
try {
  const paths = { directory: '/network', pins: '/network/pins.json',
    key: '/reconciler/delegate.pem', state: '/private/services.json' };
  const admin = { ...read('/config/admin.json', true), keyFile: '/reconciler/admin.key' };
  await reconcile(process.argv[2], read('/config/services.json', true), paths,
    read('/config/revocations.json', true), admin, '/delivery');
} catch (error) {
  console.error(error.message.startsWith('Missing or invalid ') ? error.message : 'Service reconciliation failed');
  process.exitCode = 1;
}
