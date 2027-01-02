import assert from 'node:assert/strict';
import { createPublicKey, randomUUID, verify } from 'node:crypto';
import { spawnSync } from 'node:child_process';
import test from 'node:test';
import { serviceGrantFixture } from './service-grant-fixture.mjs';

test('signed matrix isolates each denial and covers every runner scope', () => {
  const { issuer, jwks, fixture } = serviceGrantFixture({
    tenant: randomUUID(), scope: 'journal', forum: 'forum', delegationId: 'a'.repeat(64),
  });
  const [jwk] = jwks.keys;
  assert.ok(!('d' in jwk));
  const key = createPublicKey({ key: jwk, format: 'jwk' });
  const decode = part => JSON.parse(Buffer.from(part, 'base64url'));
  const changes = { wrongIssuer: 'iss', wrongAudience: 'aud', wrongScope: 'scope',
    wrongClient: 'azp', expired: 'exp', user: 'account_type' };
  for (const [scope, cases] of Object.entries(fixture.tokens)) {
    const valid = decode(cases.valid.split('.')[1]);
    assert.equal(valid.iss, issuer);
    assert.equal(valid.scope, scope);
    assert.equal(valid.account_type, 'service');
    assert.ok(valid.exp > Date.now() / 1000);
    for (const [name, token] of Object.entries(cases)) {
      const [header, body, sig] = token.split('.');
      assert.equal(decode(header).kid, jwk.kid);
      assert.ok(verify('RSA-SHA256', Buffer.from(header + '.' + body), key, Buffer.from(sig, 'base64url')));
      const claims = decode(body);
      const diff = Object.keys(valid).filter(k => claims[k] !== valid[k]);
      assert.deepEqual(diff, name === 'valid' ? [] : [changes[name]]);
      if (name === 'expired') assert.ok(claims.exp < Date.now() / 1000 - 30);
      if (name === 'wrongScope' && scope.startsWith('spanopticon.status.')) {
        assert.equal(claims.scope, 'spanopticon.status.' + (scope.endsWith('.read') ? 'write' : 'read'));
      }
    }
  }
  const result = spawnSync('python3', ['-c', `
import json, sys
from scripts.service_grants import exercise, scenarios
fixture = json.load(sys.stdin)
assert set(fixture["tokens"]) == {row[0] for row in scenarios(fixture)}
valid = {(host, path, body is None): "Bearer " + fixture["tokens"][scope]["valid"]
         for scope, host, path, _, body, _ in scenarios(fixture)}
def send(host, path, headers, body):
    if (headers.get("Authorization") == valid[host, path, body is None] and
            headers.get("X-Tenant-ID", fixture["tenant"]) == fixture["tenant"]):
        return 200, {row[-1]: True for row in scenarios(fixture)}
    return 403, None
exercise(fixture, send)
`], { input: JSON.stringify(fixture), encoding: 'utf8' });
  assert.equal(result.status, 0, result.stderr);
});
