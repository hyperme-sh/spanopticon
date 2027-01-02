import { reconcileGrants, serviceDefaults } from './grants.mjs';
import { requireField } from './common.mjs';
import { retiredCertificates } from './retired.mjs';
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

const auth = { clientAuthenticatorType: 'client-jwt', publicClient: false };

async function lookup(request, clients, clientId) {
  const matches = await request('GET', clients + '?clientId=' + encodeURIComponent(clientId));
  requireField(Array.isArray(matches) && matches.length <= 1, 'client lookup');
  if (!matches.length) return null;
  const [match] = matches;
  requireField(match.clientId === clientId && /^[a-zA-Z0-9_-]+$/.test(match.id) &&
    typeof match.id === 'string', 'client lookup result');
  const path = clients + '/' + match.id;
  const current = await request('GET', path);
  requireField(current.id === match.id && current.clientId === clientId &&
    current.protocol === 'openid-connect' && current.serviceAccountsEnabled === true &&
    current.standardFlowEnabled === false && current.implicitFlowEnabled === false &&
    current.publicClient === false && typeof current.enabled === 'boolean', 'enabled confidential service client');
  requireField(current.clientAuthenticatorType === auth.clientAuthenticatorType, 'existing authenticator');
  const previous = current.attributes ?? {};
  requireField(!Object.keys(previous).some(name => name.startsWith('x509.')), 'X.509 settings');
  // Keycloak gives URL-backed keys priority even when inline keys are present.
  requireField(String(previous['use.jwks.url'] ?? 'false').toLowerCase() === 'false',
    'URL-backed service keys');
  // Uploaded credentials can be active when both JWKS modes are disabled.
  requireField(!Object.keys(previous).some(name =>
    name === 'jwt.credential' || name.startsWith('jwt.credential.')), 'uploaded client credentials');
  return { current, path, previous };
}

async function removeKey(request, clients, { clientId, publicKey }) {
  const found = await lookup(request, clients, clientId);
  if (!found) return;
  const { current, path, previous } = found;
  const { keys } = JSON.parse(previous['jwks.string']);
  requireField(Array.isArray(keys), 'existing public keys');
  // A second kid for the same EC key must not leave the retired key usable.
  const kept = keys.filter(key => key.kty !== publicKey.kty || key.crv !== publicKey.crv ||
    key.x !== publicKey.x || key.y !== publicKey.y);
  if (kept.length === keys.length) return;
  await request('PUT', path, {
    enabled: current.enabled && kept.length > 0,
    authorizationServicesEnabled: current.authorizationServicesEnabled,
    attributes: { ...previous, 'jwks.string': JSON.stringify({ keys: kept }) },
  });
}

async function registerClient(request, clients, certificate, scoped) {
  const { clientId } = certificate;
  const found = await lookup(request, clients, clientId);
  const attributes = desired(certificate);
  if (!found) {
    await request('POST', clients, {
      ...(scoped ? serviceDefaults() : {}),
      clientId, ...auth, attributes, protocol: 'openid-connect', enabled: true,
      serviceAccountsEnabled: true, standardFlowEnabled: false, directAccessGrantsEnabled: false,
      implicitFlowEnabled: false,
    });
    return;
  }
  const { current, path, previous } = found;
  requireField(current.enabled, 'enabled confidential service client');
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
export async function registerServices(request, settings, paths, revocations, action = 'reuse') {
  const { realm, issuer } = settings;
  requireField(typeof realm === 'string' && /^[A-Za-z0-9_-]+$/.test(realm), 'realm');
  const discovery = await request('GET', '/realms/' + realm + '/.well-known/openid-configuration');
  requireField(discovery.issuer === issuer, 'Keycloak issuer');
  const clients = '/admin/realms/' + realm + '/clients';
  let certificates;
  try {
    certificates = serviceState(action, settings, paths, revocations);
  } catch (error) {
    if (action !== 'reuse') throw error;
    const retired = retiredCertificates(settings, paths, revocations);
    const failures = [];
    for (const cert of retired) {
      try { await removeKey(request, clients, cert); }
      catch { failures.push(cert.clientId); }
    }
    requireField(!failures.length, 'Keycloak cleanup for ' + failures.join(', '));
    throw error;
  }
  for (const [index, certificate] of certificates.entries()) {
    const service = settings.services[index];
    const grants = service.grants ?? (service.scope && service.audience ? [service] : undefined);
    await registerClient(request, clients, certificate, grants !== undefined);
    if (grants !== undefined) {
      const found = await lookup(request, clients, certificate.clientId);
      requireField(found && Array.isArray(grants), 'registered service grants');
      await reconcileGrants(request, '/admin/realms/' + realm, found, grants);
    }
  }
  return certificates;
}
