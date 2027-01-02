import { spawnSync } from 'node:child_process';
import { isDeepStrictEqual as equal } from 'node:util';
import { publicJwk, read, requireField } from './common.mjs';
import { loadServiceKey } from './service-keys.mjs';
import { serviceState } from './service-state.mjs';

function encode(value) {
  return Buffer.from(value).toString('base64');
}

// Run under the network lease after registration. Never pass keys in argv or env.
export function deliverSecrets(settings, paths, revocations, namespace, kubectl, action) {
  requireField(action === 'create' || action === 'reuse', 'delivery action');
  requireField(/^\/[a-zA-Z0-9_./-]+$/.test(kubectl), 'absolute kubectl path');
  const dns = /^[a-z0-9](?:[-a-z0-9]{0,61}[a-z0-9])?$/;
  requireField(dns.test(namespace), 'namespace');
  const certificates = serviceState('reuse', settings, paths, revocations);
  const inventory = read(paths.state, true);
  const run = (args, input) => {
    const result = spawnSync(kubectl, ['--namespace', namespace, ...args], {
      input, encoding: 'utf8', timeout: 30000, stdio: ['pipe', 'pipe', 'ignore'],
    });
    requireField(result.status === 0, 'Kubernetes Secret ' + args[0]);
    return result.stdout;
  };
  const pending = [];
  for (const [index, service] of settings.services.entries()) {
    const { name, clientId, keySetting } = service;
    requireField(dns.test(name), 'service name');
    const record = inventory.find(entry => entry.name === name);
    const key = loadServiceKey(record?.privateKey, keySetting);
    requireField(equal(publicJwk(key), certificates[index].publicKey), keySetting);
    const wire = key.export({ format: 'der', type: 'pkcs8' }).toString('base64');
    const { kid, keycloakIssuer } = certificates[index];
    const data = {
      KEYCLOAK_CLIENT_KEY_ID: encode(kid),
      KEYCLOAK_ISSUER: encode(keycloakIssuer),
      KEYCLOAK_JWKS_URL: encode(keycloakIssuer + '/protocol/openid-connect/certs'),
    };
    requireField(!Object.hasOwn(data, keySetting), 'reserved keySetting');
    data[keySetting] = encode(wire);
    const secret = 'service-key-' + name;
    const annotations = { 'spanopticon.sh/network-id': certificates[index].networkId,
      'spanopticon.sh/client-id': clientId };
    const existing = run(['get', 'secret', secret, '--ignore-not-found', '-o', 'json']);
    if (existing.trim()) {
      let current;
      try { current = JSON.parse(existing); }
      catch { throw new Error('Invalid service Secret response'); }
      requireField(current.type === 'Opaque' && equal(current.data, data) &&
        Object.entries(annotations).every(([k, v]) => current.metadata?.annotations?.[k] === v), secret);
    } else {
      requireField(action === 'create', secret);
      pending.push({ apiVersion: 'v1', kind: 'Secret', type: 'Opaque',
        metadata: { name: secret, namespace, annotations }, data });
    }
  }
  for (const secret of pending) run(['create', '-f', '-'], JSON.stringify(secret));
}
