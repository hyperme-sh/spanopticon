import { generateKeyPairSync, randomUUID, sign } from 'node:crypto';

const routes = [
  ['plane.gateway.index', 'svc-gateway', 'plane'],
  ['acl.squad.lookup', 'svc-plane', 'acl'],
  ['plane.marketplace.listings', 'svc-marketplace', 'plane'],
  ['spanopticon.status.write', 'svc-status-worker', 'spanopticon', 'spanopticon.status.read'],
  ['spanopticon.status.read', 'svc-status-worker', 'spanopticon', 'spanopticon.status.write'],
];

const encode = value => Buffer.from(JSON.stringify(value)).toString('base64url');

// Use only with disposable receivers that trust this fixture's public key.
export function serviceGrantFixture({ tenant, scope, forum, delegationId }) {
  const issuer = 'https://service-fixture.invalid/realms/controlplane';
  const { publicKey, privateKey } = generateKeyPairSync('rsa', { modulusLength: 2048 });
  const kid = randomUUID();
  const jwks = { keys: [{ ...publicKey.export({ format: 'jwk' }), alg: 'RS256', use: 'sig', kid }] };
  const now = Math.floor(Date.now() / 1000);
  const tokens = {};
  for (const [permission, azp, aud, other = 'unrelated'] of routes) {
    const claims = { iss: issuer, sub: 'account-' + azp, azp, aud, scope: permission,
      account_type: 'service', typ: 'Bearer', exp: now + 300 };
    const variants = {
      valid: {}, wrongIssuer: { iss: 'https://other.invalid' }, wrongAudience: { aud: 'other' },
      wrongScope: { scope: other }, wrongClient: { azp: 'svc-other' },
      expired: { exp: now - 120 }, user: { account_type: 'user' },
    };
    tokens[permission] = {};
    for (const [name, changes] of Object.entries(variants)) {
      const input = encode({ alg: 'RS256', typ: 'JWT', kid }) + '.' + encode({ ...claims, ...changes });
      tokens[permission][name] = input + '.' + sign('RSA-SHA256', Buffer.from(input), privateKey).toString('base64url');
    }
  }
  return { issuer, jwks, fixture: { tenant, scope, forum, delegationId, tokens } };
}
