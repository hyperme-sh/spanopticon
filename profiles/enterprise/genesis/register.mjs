import { requireField } from './common.mjs';
import { serviceState } from './service-state.mjs';

function desired(certificate) {
  const { kty, crv, x, y, alg, use } = certificate.publicKey;
  const jwk = { kty, crv, kid: certificate.kid, alg, use, x, y };
  return {
    'use.jwks.url': 'false',
    'use.jwks.string': 'true',
    'token.endpoint.auth.signing.alg': 'ES384',
    'jwks.string': JSON.stringify({ keys: [jwk] }),
  };
}

async function registerClient(request, clients, certificate) {
  const { clientId } = certificate;
  const matches = await request('GET', clients + '?clientId=' + encodeURIComponent(clientId));
  requireField(Array.isArray(matches) && matches.length <= 1, 'client lookup');
  const attributes = desired(certificate);
  const auth = { clientAuthenticatorType: 'client-jwt', publicClient: false };
  if (!matches.length) {
    await request('POST', clients, {
      clientId, ...auth, attributes, protocol: 'openid-connect', enabled: true,
      serviceAccountsEnabled: true, standardFlowEnabled: false, directAccessGrantsEnabled: false,
      implicitFlowEnabled: false,
    });
    return;
  }
  const [match] = matches;
  requireField(match.clientId === clientId && /^[a-zA-Z0-9_-]+$/.test(match.id) &&
    typeof match.id === 'string', 'client lookup result');
  const path = clients + '/' + match.id;
  const current = await request('GET', path);
  requireField(current.id === match.id && current.clientId === clientId &&
    current.protocol === 'openid-connect' && current.serviceAccountsEnabled === true &&
    current.standardFlowEnabled === false && current.implicitFlowEnabled === false &&
    current.publicClient === false && current.enabled === true, 'enabled confidential service client');
  requireField(current.clientAuthenticatorType === auth.clientAuthenticatorType, 'existing authenticator');
  const previous = current.attributes ?? {};
  requireField(!Object.keys(previous).some(name => name.startsWith('x509.')), 'X.509 settings');
  // Keycloak gives URL-backed keys priority even when inline keys are present.
  requireField(String(previous['use.jwks.url'] ?? 'false').toLowerCase() === 'false',
    'URL-backed service keys');
  // Uploaded credentials can be active when both JWKS modes are disabled.
  requireField(!Object.keys(previous).some(name =>
    name === 'jwt.credential' || name.startsWith('jwt.credential.')), 'uploaded client credentials');
  if (Object.entries(attributes).every(([k, v]) => previous[k] === v)) return;
  // A different key set needs the rotation/revocation workflow, not bootstrap.
  requireField(previous['jwks.string'], 'existing inline service key');
  let keys;
  try { keys = JSON.parse(previous['jwks.string']).keys; }
  catch { throw new Error('Invalid existing public key set'); }
  const [wanted] = JSON.parse(attributes['jwks.string']).keys;
  requireField(Array.isArray(keys) && keys.length === 1 &&
    Object.entries(wanted).every(([k, v]) => keys[0]?.[k] === v), 'existing service key');
  await request('PUT', path, {
    ...auth, attributes: { ...previous, ...attributes },
    // Keycloak treats omission on PUT as disabling the authorization resource server.
    authorizationServicesEnabled: current.authorizationServicesEnabled,
  });
}

// request is bound to one private Keycloak origin and rejects non-success responses.
export async function registerServices(request, settings, paths, revocations) {
  const { realm, issuer } = settings;
  requireField(typeof realm === 'string' && /^[A-Za-z0-9_-]+$/.test(realm), 'realm');
  const discovery = await request('GET', '/realms/' + realm + '/.well-known/openid-configuration');
  requireField(discovery.issuer === issuer, 'Keycloak issuer');
  const certificates = serviceState('reuse', settings, paths, revocations);
  const clients = '/admin/realms/' + realm + '/clients';
  for (const certificate of certificates) await registerClient(request, clients, certificate);
}
