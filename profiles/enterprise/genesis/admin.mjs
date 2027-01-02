import { randomUUID, sign } from 'node:crypto';
import { setTimeout as delay } from 'node:timers/promises';
import { read, requireField } from './common.mjs';
import { loadServiceKey } from './service-keys.mjs';
import { registerServices } from './register.mjs';

function encode(value) {
  return Buffer.from(JSON.stringify(value)).toString('base64url');
}

async function send(fetcher, url, options) {
  try {
    const response = await fetcher(url, {
      ...options, redirect: 'error', signal: AbortSignal.timeout(15000),
    });
    if (response.ok) {
      if (response.status === 201 || response.status === 204) return;
      return await response.json();
    }
  } catch {
    // Neither request bodies nor Keycloak responses belong in deployment logs.
  }
  throw new Error('Keycloak request failed');
}

async function authorize(fetcher, origin, admin) {
  const { clientId, kid, keyFile } = admin;
  requireField(typeof clientId === 'string' && clientId && typeof kid === 'string' && kid, 'admin clientId or kid');
  const key = loadServiceKey(read(keyFile), 'reconciler admin private key');
  const url = origin + '/realms/master/protocol/openid-connect/token';
  const now = Math.floor(Date.now() / 1000);
  const header = encode({ alg: 'ES384', typ: 'JWT', kid });
  const payload = encode({ iss: clientId, sub: clientId, aud: url, iat: now, exp: now + 60, jti: randomUUID() });
  const input = header + '.' + payload;
  const signature = sign('sha384', Buffer.from(input), { key, dsaEncoding: 'ieee-p1363' });
  const grant = await send(fetcher, url, {
    method: 'POST',
    body: new URLSearchParams({
      grant_type: 'client_credentials', client_id: clientId,
      client_assertion_type: 'urn:ietf:params:oauth:client-assertion-type:jwt-bearer',
      client_assertion: input + '.' + signature.toString('base64url'),
    }),
  });
  requireField(typeof grant?.access_token === 'string' && grant.access_token, 'reconciler admin token');
  return grant.access_token;
}

// Admin connection settings come from deployment configuration, never discovery.
export async function registerPrivate(settings, paths, revocations, admin, fetcher = fetch, action = 'reuse', rollout) {
  const endpoint = new URL(admin.origin);
  requireField(endpoint.origin === admin.origin && endpoint.protocol === 'https:', 'private Keycloak origin');
  const origin = endpoint.origin;
  let token;
  const request = async (method, path, body) => {
    if (method === 'GET' && path.startsWith('/realms/')) {
      for (let attempt = 0; attempt < 10; attempt++) {
        const result = await send(fetcher, origin + path, { method }).catch(() => null);
        if (result?.issuer === settings.issuer) return result;
        if (attempt < 9) await delay(1000);
      }
      throw new Error('Keycloak discovery issuer unavailable');
    }
    const base = '/admin/realms/' + settings.realm;
    requireField(path.startsWith(base + '/clients') || path === base + '/client-scopes' ||
      path.startsWith(base + '/client-scopes/'), 'admin path');
    token ??= await authorize(fetcher, origin, admin);
    return send(fetcher, origin + path, {
      method, headers: { Authorization: 'Bearer ' + token, 'Content-Type': 'application/json' },
      body: body && JSON.stringify(body),
    });
  };
  return registerServices(request, settings, paths, revocations, action, rollout);
}
