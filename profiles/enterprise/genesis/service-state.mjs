import { read, requireField, save } from './common.mjs';
import { serviceRecord } from './service-keys.mjs';
import { verifiedContext } from './verify-records.mjs';

// The caller owns the network lock and selects creation explicitly on first install.
export function serviceState(action, settings, paths, revocations) {
  const { directory, pins, key, state } = paths;
  const context = verifiedContext(directory, pins, key);
  requireField(settings.network === context.pins.spanopticonPrincipal &&
    settings.issuer === context.pins.issuer && settings.realm === context.genesis.realm, 'service network');
  requireField(action === 'create' || action === 'reuse', 'service action');
  requireField(Array.isArray(settings.services) && settings.services.length, 'services');
  requireField(Array.isArray(revocations?.revokedKids) &&
    Array.isArray(revocations.revokedDelegateIds), 'revocation state');
  context.revokedKids = revocations.revokedKids;
  context.revokedDelegateIds = revocations.revokedDelegateIds;
  const prior = action === 'create' ? [] : read(state, true);
  requireField(Array.isArray(prior) && (action === 'create' ||
    prior.length === settings.services.length), 'service inventory');
  const clients = new Set();
  const names = new Set();
  const now = Math.floor(Date.now() / 1000);
  const records = settings.services.map(service => {
    const { name, clientId, keySetting } = service;
    requireField(typeof name === 'string' && name && typeof clientId === 'string' && clientId &&
      typeof keySetting === 'string' && /^[A-Z_][A-Z0-9_]*$/.test(keySetting) &&
      !clients.has(clientId) && !names.has(name), 'service declaration');
    clients.add(clientId);
    names.add(name);
    const previous = action === 'create' ? null : requireField(prior.find(entry =>
      entry?.name === name && entry.certificate?.clientId === clientId), keySetting);
    return { name, ...serviceRecord(context, service, previous, now) };
  });
  if (action === 'create') save(state, records);
  return records.map(record => record.certificate);
}
