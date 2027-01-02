// Disposable Compose lane only. The listener is isolated on the project network.
import { isDeepStrictEqual } from 'node:util';
import { createServer } from 'node:https';
import { mkdirSync, statSync } from 'node:fs';
import assert from 'node:assert/strict';
import { generate, read, save } from './common.mjs';

const [action, root] = process.argv.slice(2);
const names = ['alpha', 'beta'];
if (action === 'prepare') {
  const genesis = read(root + '/state/public/genesis.json', true);
  for (const sub of ['config', 'private', 'delivery']) mkdirSync(root + '/' + sub, { mode: 0o700 });
  save(root + '/config/services.json', { network: genesis.name, realm: genesis.realm,
    issuer: genesis.keycloakIssuer,
    services: names.map(name => ({ name, clientId: name + '-api', keySetting: 'SERVICE_KEY' })) });
  save(root + '/config/admin.json', { origin: 'https://fixture:8080',
    clientId: 'fixture-admin', kid: 'disposable' });
  save(root + '/config/revocations.json', { revokedKids: [], revokedDelegateIds: [] });
  save(root + '/admin.key', generate().export({ format: 'der', type: 'pkcs8' }).toString('base64'));
} else if (action === 'check') {
  const records = read(root + '/private/services.json', true);
  assert.equal(records.length, names.length);
  for (const name of names) {
    const file = root + '/delivery/' + name + '.env';
    assert.equal(statSync(file).mode & 0o777, 0o600);
    const { privateKey, certificate } = records.find(record => record.name === name);
    const issuer = read(root + '/config/services.json', true).issuer;
    const expected = [
      'SERVICE_KEY=' + privateKey,
      'KEYCLOAK_CLIENT_KEY_ID=' + certificate.kid,
      'KEYCLOAK_ISSUER=' + issuer,
      'KEYCLOAK_JWKS_URL=' + issuer + '/protocol/openid-connect/certs',
    ].join('\n') + '\n';
    assert.ok(read(file) === expected, 'service-specific key and issuer delivery');
  }
  console.log('Verified concurrent Compose delivery');
} else if (action === 'serve') {
  const registry = new Map();
  let original;
  let updates = 0;
  const tls = { cert: read('/tls/fixture.crt'), key: read('/tls/fixture.key') };
  createServer(tls, async (req, res) => {
    const url = new URL(req.url, 'https://fixture:8080');
    const reply = data => res.end(JSON.stringify(data));
    if (url.pathname.endsWith('/openid-configuration')) return reply({ issuer: read('/config/services.json', true).issuer });
    if (url.pathname.endsWith('/token')) return reply({ access_token: 'disposable' });
    if (req.headers.authorization !== 'Bearer disposable') return res.writeHead(403).end();
    if (url.pathname === '/fixture/drift' && req.method === 'POST') {
      const client = registry.get('alpha-api');
      if (!client || original) return res.writeHead(409).end();
      client.protocolMappers = [{ name: 'existing' }];
      client.authorizationServicesEnabled = true;
      client.attributes.custom = 'preserve';
      original = structuredClone(client);
      client.attributes['use.jwks.string'] = 'false';
      return res.writeHead(204).end();
    }
    if (url.pathname === '/fixture/check') {
      const current = registry.get('alpha-api');
      const ok = original && updates === 1 && registry.size === 2 &&
        isDeepStrictEqual(current, original);
      return res.writeHead(ok ? 204 : 409).end();
    }
    if (req.method === 'PUT') {
      const current = registry.get(url.pathname.split('/').at(-1));
      if (!current) return res.writeHead(404).end();
      let body = '';
      for await (const chunk of req) body += chunk;
      const patch = JSON.parse(body);
      if (Object.hasOwn(patch, 'protocolMappers') || patch.authorizationServicesEnabled !== true) {
        return res.writeHead(400).end();
      }
      Object.assign(current, patch);
      updates++;
      return res.writeHead(204).end();
    }
    if (req.method === 'POST') {
      let body = '';
      for await (const chunk of req) body += chunk;
      const client = JSON.parse(body);
      if (registry.has(client.clientId)) return res.writeHead(409).end();
      registry.set(client.clientId, { ...client, id: client.clientId });
      return res.writeHead(201).end();
    }
    const id = url.searchParams.get('clientId');
    if (id) return reply(registry.has(id) ? [registry.get(id)] : []);
    return reply(registry.get(url.pathname.split('/').at(-1)));
  }).listen(8080);
}
