import { randomUUID } from 'node:crypto';
import { lstatSync, renameSync, unlinkSync } from 'node:fs';
import { read, requireField, save } from './common.mjs';
import { serviceRecord } from './service-keys.mjs';
import { verifiedContext } from './verify-records.mjs';

const day = 86400;

export function renewalTime(certificate) {
  // The random service key gives each certificate a stable offset across restarts.
  const jitter = Number.parseInt(certificate.kid.slice(0, 8), 16) % day;
  return certificate.notAfter - 10 * day - jitter;
}

function pendingRecord(path, context, service, current, now, existingOnly = false) {
  const info = lstatSync(path, { throwIfNoEntry: false });
  if (info) {
    requireField(info.isFile() && (info.mode & 0o777) === 0o600, 'pending key permissions');
    const stored = requireField(read(path, true), 'pending key');
    requireField(stored.previousKid === current.kid && stored.name === service.name, 'pending key owner');
    const record = serviceRecord(context, service, stored, now);
    requireField(record.certificate.kid !== current.kid &&
      record.certificate.notAfter > current.notAfter, 'pending certificate');
    return record;
  }
  requireField(!existingOnly, 'existing pending certificate');
  const record = serviceRecord(context, service, null, now);
  requireField(record.certificate.notAfter > current.notAfter, 'delegate.json renewal');
  const temp = path + '.' + randomUUID();
  try {
    save(temp, { name: service.name, previousKid: current.kid, ...record });
    renameSync(temp, path);
  } finally {
    if (lstatSync(temp, { throwIfNoEntry: false })) unlinkSync(temp);
  }
  return record;
}

// Called under the Compose network lock after successful issuer and client checks.
// Return only public certificates. Delivery rechecks the private key against the registered kid.
export function prepareRenewals(settings, paths, revocations, records, now = Math.floor(Date.now() / 1000)) {
  const context = verifiedContext(paths.directory, paths.pins, paths.key);
  requireField(settings.network === context.pins.spanopticonPrincipal &&
    settings.issuer === context.pins.issuer && settings.realm === context.genesis.realm, 'renewal network');
  context.revokedKids = revocations.revokedKids;
  context.revokedDelegateIds = revocations.revokedDelegateIds;
  const pending = [];
  for (const service of settings.services) {
    const stored = requireField(records.find(row => row.name === service.name), 'active service');
    const { certificate } = serviceRecord(context, service, stored, now);
    if (now < renewalTime(certificate)) continue;
    // A short-lived delegate cannot issue a longer replacement.
    if (context.delegate.notAfter <= certificate.notAfter) continue;
    const path = paths.state + '.' + certificate.kid + '.pending';
    pending.push(pendingRecord(path, context, service, certificate, now).certificate);
  }
  return pending;
}

// Called only with a reverified pending certificate under the network lock.
export function replacement(paths, current, pending) {
  const path = paths.state + '.' + current.kid + '.pending';
  const record = read(path, true);
  requireField(record.previousKid === current.kid && record.certificate.kid === pending.kid,
    'pending key changed');
  return { name: record.name, privateKey: record.privateKey, certificate: pending };
}

export function promote(paths, current, pending) {
  const records = read(paths.state, true);
  const index = records.findIndex(row => row.certificate.kid === current.kid);
  requireField(index >= 0, 'active key changed');
  records[index] = replacement(paths, current, pending);
  const temp = paths.state + '.' + randomUUID();
  save(temp, records);
  renameSync(temp, paths.state);
  unlinkSync(paths.state + '.' + current.kid + '.pending');
}

// Recovery never generates a key or admits an expired certificate for use.
// Verify the old association historically and the successor at the current time.
export function expiredSuccessors(settings, paths, revocations, rollout) {
  const records = read(paths.state, true);
  const now = Math.floor(Date.now() / 1000);
  const recover = [];
  for (const service of settings.services) {
    const row = records.find(item => item.name === service.name);
    const old = row?.certificate;
    if (!old || old.notAfter > now || !rollout[service.name]) continue;
    const context = verifiedContext(paths.directory, paths.pins, paths.key);
    requireField(settings.network === context.pins.spanopticonPrincipal &&
      settings.issuer === context.pins.issuer && settings.realm === context.genesis.realm, 'renewal network');
    context.revokedKids = revocations.revokedKids;
    context.revokedDelegateIds = revocations.revokedDelegateIds;
    serviceRecord(context, service, row, old.notBefore);
    const path = paths.state + '.' + old.kid + '.pending';
    if (!lstatSync(path, { throwIfNoEntry: false })) continue;
    const pending = pendingRecord(path, context, service, old, now, true).certificate;
    if (rollout[service.name] === pending.kid) recover.push({ old, pending });
  }
  return recover;
}
