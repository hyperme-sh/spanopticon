import { replacement } from './renewal.mjs';
import { randomUUID } from 'node:crypto';
import { renameSync } from 'node:fs';
import { registerPrivate } from './admin.mjs';
import { publicJwk, read, requireField, save } from './common.mjs';
import { loadServiceKey } from './service-keys.mjs';
import { verifiedContext } from './verify-records.mjs';
import { isDeepStrictEqual as equal } from 'node:util';

export async function reconcile(action, settings, paths, revocations, admin, output, fetcher, rollout = {}) {
  // Reuse must reach registration cleanup even when the delegate has expired.
  if (action === 'create') verifiedContext(paths.directory, paths.pins, paths.key);
  const reserved = new Set(['KEYCLOAK_CLIENT_KEY_ID', 'KEYCLOAK_ISSUER', 'KEYCLOAK_JWKS_URL']);
  requireField(!/[\r\n$]/.test(settings.issuer), 'issuer');
  for (const service of settings.services) {
    requireField(!reserved.has(service.keySetting), 'keySetting');
    requireField(typeof service.name === 'string' &&
      /^[a-zA-Z0-9][a-zA-Z0-9._-]*$/.test(service.name), 'Compose service name');
  }
  const certificates = await registerPrivate(settings, paths, revocations, admin, fetcher, action, rollout);
  const records = read(paths.state, true);
  const deliveries = settings.services.map(({ name, keySetting }, index) => {
    let record = records.find(item => item.name === name);
    if (record && record.certificate.kid !== certificates[index].kid) {
      record = replacement(paths, record.certificate, certificates[index]);
    }
    const key = loadServiceKey(record?.privateKey, keySetting);
    requireField(equal(publicJwk(key), certificates[index].publicKey), keySetting);
    const encoded = key.export({ format: 'der', type: 'pkcs8' }).toString('base64');
    const { kid, keycloakIssuer } = certificates[index];
    const line = [
      keySetting + '=' + encoded,
      'KEYCLOAK_CLIENT_KEY_ID=' + kid,
      'KEYCLOAK_ISSUER=' + keycloakIssuer,
      'KEYCLOAK_JWKS_URL=' + keycloakIssuer + '/protocol/openid-connect/certs',
    ].join('\n') + '\n';
    return { name, line };
  });
  for (const { name, line } of deliveries) {
    const target = output + '/' + name + '.env';
    const temp = target + '.' + randomUUID();
    save(temp, line);
    renameSync(temp, target);
  }
}
