import assert from 'node:assert/strict';
import { registerServices } from './register.mjs';

export async function checkRegistration(settings, paths, status, certificates) {
  const registry = new Map();
  const clients = '/admin/realms/' + settings.realm + '/clients';
  let issuer = settings.issuer;
  let writes = 0;
  const request = async (method, path, body) => {
    if (path === '/realms/' + settings.realm + '/.well-known/openid-configuration') return { issuer };
    if (method === 'GET' && path.startsWith(clients + '?clientId=')) {
      const id = path.split('=')[1];
      return registry.has(id) ? [{ id, clientId: id }] : [];
    }
    if (method === 'GET') return structuredClone(registry.get(path.slice(clients.length + 1)));
    writes++;
    if (method === 'POST') {
      assert.equal(path, clients);
      registry.set(body.clientId, { id: body.clientId, ...body });
      return;
    }
    assert.equal(method, 'PUT');
    const current = registry.get(path.slice(clients.length + 1));
    assert.equal('protocolMappers' in body, false);
    current.authorizationServicesEnabled = body.authorizationServicesEnabled ?? false;
    Object.assign(current, body);
  };
  const run = () => registerServices(request, settings, paths, status);
  issuer = 'https://wrong.example';
  await assert.rejects(run, /issuer/);
  assert.equal(writes, 0);
  issuer = settings.issuer;
  await run();
  assert.equal(writes, 2);
  for (const cert of certificates) {
    const client = registry.get(cert.clientId);
    const { keys } = JSON.parse(client.attributes['jwks.string']);
    assert.deepEqual(Object.keys(keys[0]).sort((a, b) => a.localeCompare(b)), ['alg', 'crv', 'kid', 'kty', 'use', 'x', 'y']);
    assert.equal(keys[0].kid, cert.kid);
    assert.equal(client.clientAuthenticatorType, 'client-jwt');
  }
  const [first, second] = registry.values();
  const initial = structuredClone([first, second]);
  first.authorizationServicesEnabled = true;
  first.attributes.custom = 'preserve';
  first.attributes['use.jwks.string'] = 'false';
  first.protocolMappers = [{ name: 'existing' }];
  await run();
  assert.equal(first.authorizationServicesEnabled, true);
  assert.equal(first.attributes.custom, 'preserve');
  assert.equal(first.attributes['use.jwks.string'], 'true');
  assert.equal(first.protocolMappers[0].name, 'existing');
  await run();
  assert.equal(writes, 3);
  for (const flow of ['standardFlowEnabled', 'implicitFlowEnabled']) {
    first[flow] = true;
    await assert.rejects(run, /confidential service client/);
    first[flow] = false;
  }
  for (const provider of ['client-x509', 'client-secret', 'custom-provider']) {
    first.clientAuthenticatorType = provider;
    await assert.rejects(run, /existing authenticator/);
  }
  first.clientAuthenticatorType = 'client-jwt';
  first.attributes['x509.subjectdn'] = 'existing';
  await assert.rejects(run, /X.509 settings/);
  delete first.attributes['x509.subjectdn'];
  first.attributes['use.jwks.url'] = 'true';
  await assert.rejects(run, /URL-backed/);
  delete first.attributes['jwks.string'];
  await assert.rejects(run, /URL-backed/);
  first.attributes['use.jwks.url'] = 'false';
  first.attributes['use.jwks.string'] = 'false';
  for (const field of ['jwt.credential.certificate', 'jwt.credential.public.key']) {
    first.attributes[field] = 'existing';
    await assert.rejects(run, /uploaded client credentials/);
    delete first.attributes[field];
  }
  await assert.rejects(run, /existing inline service key/);
  first.attributes['jwks.string'] = second.attributes['jwks.string'];
  await assert.rejects(run, /existing service key/);
  first.publicClient = true;
  await assert.rejects(run, /confidential service client/);
  assert.equal(writes, 3);

  const reset = () => {
    for (const client of structuredClone(initial)) registry.set(client.id, client);
  };
  const keys = client => JSON.parse(client.attributes['jwks.string']).keys;
  const alpha = () => registry.get(first.id);
  const beta = () => registry.get(second.id);
  const [original] = keys(initial[0]);
  const [replacement] = keys(initial[1]);
  reset();
  status.revokedKids = [certificates[0].kid];
  alpha().standardFlowEnabled = true;
  alpha().attributes['jwks.string'] = JSON.stringify({ keys: [original, replacement] });
  await assert.rejects(run, /service certificate/);
  assert.deepEqual(keys(alpha()), [replacement]);
  assert.equal(alpha().enabled, true);
  assert.equal(alpha().standardFlowEnabled, true);
  assert.deepEqual(beta(), initial[1]);
  const count = writes;
  await assert.rejects(run, /service certificate/);
  assert.equal(writes, count);

  reset();
  status.revokedKids = [];
  status.revokedDelegateIds = [certificates[0].delegateKid];
  alpha().authorizationServicesEnabled = true;
  alpha().implicitFlowEnabled = true;
  beta().serviceAccountsEnabled = false;
  await assert.rejects(run, /service certificate/);
  assert.equal(alpha().authorizationServicesEnabled, true);
  for (const client of registry.values()) {
    assert.equal(client.enabled, false);
    assert.deepEqual(keys(client), []);
  }
  status.revokedDelegateIds = [];

  reset();
  const clock = Date.now;
  try {
    Date.now = () => certificates[0].notAfter * 1000;
    await assert.rejects(run, /service certificate/);
    assert.equal(alpha().enabled, false);
    assert.deepEqual(keys(alpha()), []);
  } finally {
    Date.now = clock;
  }
  console.log('Verified expired and revoked Keycloak key removal');
}
