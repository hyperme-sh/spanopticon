import { lstatSync } from 'node:fs';
import { isDeepStrictEqual as equal } from 'node:util';
import { createHm044DelegateState, verifyServiceRecord } from 'sociacl-ids';
import { read, requireField } from './common.mjs';

// Historical verification authorizes removal only. It must never admit a key.
export function retiredCertificates(settings, paths, revocations) {
  const pins = read(paths.pins, true);
  const genesis = read(paths.directory + '/genesis.json', true);
  const delegate = read(paths.directory + '/delegate.json', true);
  requireField(settings.network === pins.spanopticonPrincipal && settings.issuer === pins.issuer &&
    settings.realm === genesis.realm && genesis.name === settings.network &&
    equal(genesis.root, pins.root) && delegate.seq === pins.delegateSeq, 'cleanup network pins');
  const now = Math.floor(Date.now() / 1000);
  const records = read(paths.state, true);
  const retired = [];
  function check(cert, clientId) {
    if (cert?.kind !== 'service-key-certificate' || !Number.isSafeInteger(cert.notBefore) || cert.notBefore > now) return;
    if (cert.notAfter > now && !revocations.revokedKids.includes(cert.kid) &&
        !revocations.revokedDelegateIds.includes(cert.delegateKid)) return;
    const result = verifyServiceRecord(genesis, delegate, cert, createHm044DelegateState(), cert.notBefore, {
      network: pins, issuer: pins.issuer, clientId, kid: cert.kid, revokedKids: [], revokedDelegateIds: [],
    });
    if (result.ok) retired.push({ clientId, publicKey: result.value.publicKey });
  }
  for (const { name, clientId } of settings.services) {
    const active = records.find(item => item?.name === name && item.certificate?.clientId === clientId)?.certificate;
    check(active, clientId);
    if (!/^[a-f0-9]{64}$/.test(active?.kid)) continue;
    const path = paths.state + '.' + active.kid + '.pending';
    if (lstatSync(path, { throwIfNoEntry: false })?.isFile()) {
      const stored = read(path, true);
      if (stored.name === name && stored.previousKid === active.kid) check(stored.certificate, clientId);
    }
  }
  return retired;
}
