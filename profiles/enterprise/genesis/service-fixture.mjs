import { checkGrants } from './grants-fixture.mjs';
import { prepareRenewals, renewalTime } from './renewal.mjs';
import { checkAdmin } from './admin-fixture.mjs';
import { checkRegistration } from './registration-fixture.mjs';
import assert from 'node:assert/strict';
import { statSync } from 'node:fs';
import { publicJwk, read, save } from './common.mjs';
import { loadServiceKey } from './service-keys.mjs';
import { serviceState } from './service-state.mjs';

export async function checkServices(directory, pins, genesis) {
  const paths = { directory: directory + '/public', pins, key: directory + '/reconciler/delegate.pem',
    state: directory + '/reconciler/services.json' };
  const settings = { network: genesis.name, issuer: genesis.keycloakIssuer, realm: genesis.realm,
    services: ['alpha', 'beta'].map(name => ({ name, clientId: name + '-api', keySetting: 'API_PRIVATE_KEY' })) };
  const status = { revokedKids: [], revokedDelegateIds: [] };
  const reuse = () => serviceState('reuse', settings, paths, status);
  assert.throws(reuse, /services.json/);
  const certs = serviceState('create', settings, paths, status);
  assert.equal(statSync(paths.state).mode & 0o777, 0o600);
  assert.notEqual(certs[0].kid, certs[1].kid);
  assert.equal(certs[0].notAfter - certs[0].notBefore, 30 * 86400);
  assert.throws(() => serviceState('create', settings, paths, status), /EEXIST/);
  assert.deepEqual(reuse(), certs);
  await checkGrants();
  await checkRegistration(settings, paths, status, certs);
  await checkAdmin(settings, paths, status);
  const records = read(paths.state, true);
  assert.equal(renewalTime({ kid: "00000000", notAfter: 11 * 86400 }), 86400);
  assert.equal(renewalTime({ kid: "0001517f", notAfter: 11 * 86400 }), 1);
  const due = Math.min(...certs.map(renewalTime));
  const prepare = now => prepareRenewals(settings, paths, status, records, now);
  assert.deepEqual(prepare(due - 1), []);
  const pending = prepare(due);
  assert.ok(pending.length > 0);
  assert.deepEqual(prepare(due), pending);
  const active = certs.find(cert => cert.clientId === pending[0].clientId);
  assert.ok(due > active.notAfter - 11 * 86400 && due <= active.notAfter - 10 * 86400);
  assert.equal(statSync(paths.state + "." + active.kid + ".pending").mode & 0o777, 0o600);
  assert.notEqual(active.kid, pending[0].kid);
  assert.ok(pending[0].notAfter > active.notAfter);
  assert.deepEqual(reuse(), certs);
  status.revokedKids = [pending[0].kid];
  assert.throws(() => prepare(due), /service certificate/);
  status.revokedKids = [];
  const key = loadServiceKey(records[0].privateKey, 'API_PRIVATE_KEY');
  const jwk = JSON.stringify(key.export({ format: 'jwk' }));
  assert.deepEqual(publicJwk(loadServiceKey(' ' + jwk, 'API_PRIVATE_KEY')), certs[0].publicKey);
  for (const value of [undefined, '', 'not-base64!', '{']) {
    assert.throws(() => loadServiceKey(value, 'API_PRIVATE_KEY'), /API_PRIVATE_KEY/);
  }
  status.revokedKids = [certs[0].kid];
  assert.throws(reuse, /service certificate/);
  status.revokedKids = [];
  status.revokedDelegateIds = [certs[0].delegateKid];
  assert.throws(reuse, /service certificate/);
  status.revokedDelegateIds = [];
  assert.throws(() => serviceState('reuse', { ...settings, network: 'other' }, paths, status), /service network/);
  records[0].privateKey = records[1].privateKey;
  save(paths.state + '.swapped', records);
  assert.throws(() => serviceState('reuse', settings, { ...paths, state: paths.state + '.swapped' }, status),
    /service certificate/);
  save(directory + '/fixture-services.json', settings);
  console.log('Verified service certificates and persisted key reuse');
}
