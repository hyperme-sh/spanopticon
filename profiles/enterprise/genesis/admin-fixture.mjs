import assert from 'node:assert/strict';
import { createPublicKey, verify } from 'node:crypto';
import { checkOverlap } from './overlap-fixture.mjs';
import { reconcile } from './reconcile.mjs';
import { generate, read, save } from './common.mjs';
import { registerPrivate } from './admin.mjs';

export async function checkAdmin(settings, paths, status) {
  const key = generate();
  const admin = { origin: 'https://internal.example', clientId: 'fixture-admin', kid: 'fixture',
    keyFile: paths.state + '.admin' };
  save(admin.keyFile, key.export({ format: 'der', type: 'pkcs8' }).toString('base64'));
  let requests = 0;
  await assert.rejects(registerPrivate(settings, paths, status,
    { ...admin, origin: 'http://internal.example', allowPrivateHttp: true },
    async () => { requests++; return Response.json({ issuer: settings.issuer }); }), /private Keycloak origin/);
  assert.equal(requests, 0);
  console.log('Rejected cleartext admin origin before discovery');
  const ids = new Set();
  let creates = 0;
  const clients = new Map();
  let expired = false;
  const fetcher = async (url, options) => {
    assert.equal(options.redirect, 'error');
    assert.equal(new URL(url).origin, admin.origin);
    if (url.endsWith('/.well-known/openid-configuration')) {
      assert.equal(options.headers, undefined);
      return Response.json({ issuer: settings.issuer });
    }
    if (url.endsWith('/token')) {
      assert.equal(url, admin.origin + '/realms/master/protocol/openid-connect/token');
      const [header, payload, sig] = options.body.get('client_assertion').split('.');
      assert.ok(verify('sha384', Buffer.from(header + '.' + payload),
        { key: createPublicKey(key), dsaEncoding: 'ieee-p1363' }, Buffer.from(sig, 'base64url')));
      const claims = JSON.parse(Buffer.from(payload, 'base64url'));
      assert.equal(claims.iss, admin.clientId);
      assert.equal(claims.sub, admin.clientId);
      assert.equal(claims.aud, url);
      assert.equal(claims.exp - claims.iat, 60);
      ids.add(claims.jti);
      return Response.json({ access_token: 'disposable' });
    }
    assert.ok(options.headers.Authorization === 'Bearer disposable');
    if (expired) {
      const endpoint = new URL(url);
      const id = endpoint.searchParams.get('clientId');
      if (id) return Response.json([{ id, clientId: id }]);
      const client = clients.get(endpoint.pathname.split('/').at(-1));
      if (options.method === 'GET') return Response.json(client);
      assert.equal(options.method, 'PUT');
      Object.assign(client, JSON.parse(options.body));
      return new Response(null, { status: 204 });
    }
    if (options.method === 'GET') return Response.json([]);
    const client = JSON.parse(options.body);
    clients.set(client.clientId, { ...client, id: client.clientId });
    creates++;
    return new Response(null, { status: 201 });
  };
  for (let i = 0; i < 2; i++) await registerPrivate(settings, paths, status, admin, fetcher);
  assert.equal(ids.size, 2);
  assert.equal(creates, settings.services.length * 2);
  await assert.rejects(registerPrivate(settings, paths, status,
    { ...admin, origin: admin.origin + '/override' }, fetcher), /private Keycloak origin/);
  const clock = Date.now;
  const delegate = read(paths.directory + '/delegate.json', true);
  try {
    expired = true;
    await checkOverlap(settings, paths, status, admin, clients, fetcher);
    Date.now = () => delegate.notAfter * 1000;
    await assert.rejects(reconcile('reuse', settings, paths, status, admin, '/unused', fetcher), /delegate.json/);
    assert.equal(clients.size, settings.services.length);
    for (const client of clients.values()) {
      assert.equal(client.enabled, false);
      assert.deepEqual(JSON.parse(client.attributes['jwks.string']).keys, []);
    }
    console.log('Verified Compose cleanup at delegate expiry');
  } finally {
    Date.now = clock;
  }
  console.log('Verified private registration transport with disposable admin assertions');
}
