import { randomUUID } from 'node:crypto';
import { renameSync } from 'node:fs';
import { registerPrivate } from './admin.mjs';
import { publicJwk, read, requireField, save } from './common.mjs';
import { loadServiceKey } from './service-keys.mjs';
import { verifiedContext } from './verify-records.mjs';
import { isDeepStrictEqual as equal } from 'node:util';

export async function reconcile(action, settings, paths, revocations, admin, output, fetcher) {
  // Reuse must reach registration cleanup even when the delegate has expired.
  if (action === 'create') verifiedContext(paths.directory, paths.pins, paths.key);
  for (const service of settings.services) {
    requireField(typeof service.name === 'string' &&
      /^[a-zA-Z0-9][a-zA-Z0-9._-]*$/.test(service.name), 'Compose service name');
  }
  const certificates = await registerPrivate(settings, paths, revocations, admin, fetcher, action);
  const records = read(paths.state, true);
  const deliveries = settings.services.map(({ name, keySetting }, index) => {
    const record = records.find(item => item.name === name);
    const key = loadServiceKey(record?.privateKey, keySetting);
    requireField(equal(publicJwk(key), certificates[index].publicKey), keySetting);
    const encoded = key.export({ format: 'der', type: 'pkcs8' }).toString('base64');
    return { name, line: keySetting + '=' + encoded + '\n' };
  });
  for (const { name, line } of deliveries) {
    const target = output + '/' + name + '.env';
    const temp = target + '.' + randomUUID();
    save(temp, line);
    renameSync(temp, target);
  }
}
