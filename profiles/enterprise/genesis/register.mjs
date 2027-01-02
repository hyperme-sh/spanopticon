import { reconcileGrants, serviceDefaults } from './grants.mjs';
import { expiredSuccessors, prepareRenewals, promote, renewalTime } from './renewal.mjs';
import { read, requireField } from './common.mjs';
import { retiredCertificates } from './retired.mjs';
import { serviceState } from './service-state.mjs';

function publicEntry(certificate) {
  const { kty, crv, x, y, alg, use } = certificate.publicKey;
  return { kty, crv, kid: certificate.kid, alg, use, x, y };
}

function desired(certificates) {
  return {
    'use.jwks.url': 'false',
    'use.jwks.string': 'true',
    'token.endpoint.auth.signing.alg': 'ES384',
    'jwks.string': JSON.stringify({ keys: certificates.map(publicEntry) }),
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

async function registerClient(request, clients, certificate, scoped, rotation) {
  const { clientId } = certificate;
  const found = await lookup(request, clients, clientId);
  const { pending, switched } = rotation;
  const target = pending ? [certificate, pending] : [certificate];
  const attributes = desired(switched ? [pending] : target);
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
  // Admit only the active key or this exact verified overlap. A retry after
  // remote retirement may already have the new singleton.
  const matches = (key, cert) => Object.entries(publicEntry(cert)).every(([k, v]) => key?.[k] === v);
  requireField(Array.isArray(keys) && (
    (keys.length === 1 && (matches(keys[0], certificate) || (switched && matches(keys[0], pending)))) ||
    (pending && keys.length === 2 && target.every(cert => keys.some(key => matches(key, cert))))
  ), 'existing service key');
  await request('PUT', path, {
    ...auth, attributes: { ...previous, ...attributes },
    // Keycloak treats omission on PUT as disabling the authorization resource server.
    authorizationServicesEnabled: current.authorizationServicesEnabled,
  });
}

// request is bound to one private Keycloak origin and rejects non-success responses.
export async function registerServices(request, settings, paths, revocations, action = 'reuse', rollout) {
  const { realm, issuer } = settings;
  requireField(typeof realm === 'string' && /^[A-Za-z0-9_-]+$/.test(realm), 'realm');
  const discovery = await request('GET', '/realms/' + realm + '/.well-known/openid-configuration');
  requireField(discovery.issuer === issuer, 'Keycloak issuer');
  const clients = '/admin/realms/' + realm + '/clients';
  let certificates;
  let renewals = [];
  try {
    if (action === 'reuse' && rollout) {
      for (const { old, pending } of expiredSuccessors(settings, paths, revocations, rollout)) {
        await removeKey(request, clients, old);
        const found = await lookup(request, clients, pending.clientId);
        const expected = desired([pending]);
        requireField(found?.current.enabled && Object.entries(expected).every(([k, v]) =>
          found.previous[k] === v), 'registered successor');
        promote(paths, old, pending);
      }
    }
    certificates = serviceState(action, settings, paths, revocations);
    if (rollout && action === 'reuse' && certificates.some(cert => Date.now() / 1000 >= renewalTime(cert))) {
      // Establish admin availability before generating any replacement.
      for (const cert of certificates) await lookup(request, clients, cert.clientId);
      renewals = prepareRenewals(settings, paths, revocations, read(paths.state, true));
    }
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
    const pending = renewals.find(cert => cert.clientId === certificate.clientId);
    const switched = pending && rollout[service.name] === pending.kid;
    await registerClient(request, clients, certificate, grants !== undefined, { pending, switched });
    if (pending) {
      const found = await lookup(request, clients, certificate.clientId);
      const expected = desired(switched ? [pending] : [certificate, pending]);
      requireField(found?.current.enabled && Object.entries(expected).every(([k, v]) =>
        found.previous[k] === v), 'registered renewal keys');
      if (switched) promote(paths, certificate, pending);
      certificates[index] = pending;
    }
    if (grants !== undefined) {
      const found = await lookup(request, clients, certificate.clientId);
      requireField(found && Array.isArray(grants), 'registered service grants');
      await reconcileGrants(request, '/admin/realms/' + realm, found, grants);
    }
  }
  return certificates;
}
