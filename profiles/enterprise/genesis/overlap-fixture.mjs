import assert from 'node:assert/strict';
import { mkdirSync } from 'node:fs';
import { read, save } from './common.mjs';
import { reconcile } from './reconcile.mjs';
import { renewalTime } from './renewal.mjs';

export async function checkOverlap(settings, paths, status, admin, clients, fetcher) {
  const snapshot = structuredClone(clients);
  const state = paths.state + '.overlap';
  const output = state + '.delivery';
  mkdirSync(output, { mode: 0o700 });
  const [record] = read(paths.state, true);
  save(state, [record]);
  const service = settings.services[0];
  const run = (confirmation = {}, transport = fetcher) => reconcile('reuse',
    { ...settings, services: [service] }, { ...paths, state }, status, admin, output, transport, confirmation);
  const clock = Date.now;
  const current = record.certificate;
  const registered = () => JSON.parse(clients.get(service.clientId).attributes['jwks.string']).keys.map(k => k.kid);
  try {
    Date.now = () => renewalTime(current) * 1000;
    await assert.rejects(run({}, async (url, options) => {
      if (options.method === 'PUT') throw new Error('interrupted registration');
      return fetcher(url, options);
    }), /Keycloak request failed/);
    const path = state + '.' + current.kid + '.pending';
    const next = read(path, true).certificate.kid;
    assert.deepEqual(registered(), [current.kid]);
    await run();
    assert.deepEqual(registered(), [current.kid, next]);
    assert.ok(read(output + '/' + service.name + '.env').includes('KEYCLOAK_CLIENT_KEY_ID=' + next + '\n'));
    await run({ [service.name]: current.kid });
    assert.deepEqual(registered(), [current.kid, next]);
    assert.equal(read(state, true)[0].certificate.kid, current.kid);
    Date.now = () => current.notAfter * 1000;
    await assert.rejects(run(), /service certificate/);
    assert.deepEqual(registered(), [next]);
    assert.equal(read(state, true)[0].certificate.kid, current.kid);
    await run({ [service.name]: next });
    assert.deepEqual(registered(), [next]);
    assert.equal(read(state, true)[0].certificate.kid, next);
    await run();
    assert.deepEqual(registered(), [next]);
  } finally {
    Date.now = clock;
    for (const [id, client] of snapshot) clients.set(id, client);
  }
}
