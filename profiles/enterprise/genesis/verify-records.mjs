import { isDeepStrictEqual as equal } from 'node:util';
import { createHm044DelegateState, verifyHm044Genesis, verifyWalletGenesis, verifyServiceDelegate } from 'sociacl-ids';
import { read, requireField, publicJwk, privateKey } from './common.mjs';

export function verifiedContext(directory, pinFile, keyFile) {
  const pins = read(pinFile, true);
  const genesis = read(directory + '/genesis.json', true);
  const delegate = read(directory + '/delegate.json', true);
  const now = Math.floor(Date.now() / 1000);
  const check = genesis.alg === 'EIP-191' ? verifyWalletGenesis : verifyHm044Genesis;
  const verified = check(genesis, now);
  requireField(verified.ok && verified.value.networkId === pins.networkId, 'genesis.json or networkId');
  requireField(genesis.name === pins.spanopticonPrincipal && genesis.keycloakIssuer === pins.issuer
    && equal(genesis.root, pins.root), 'network pins');
  const admission = verifyServiceDelegate(genesis, delegate, createHm044DelegateState(), now, pins);
  requireField(admission.ok && admission.value.seq === pins.delegateSeq, 'delegate.json');
  if (admission.value.notAfter - now <= 60 * 86400) {
    console.warn('Service certification delegate.json expires within 60 days. Renew delegate.pem and delegate.json.');
  }
  const signer = privateKey(keyFile);
  requireField(equal(publicJwk(signer), admission.value.delegatePublicKey), 'delegate.pem');
  return { pins, genesis, delegate, signer };
}

export function verify(...args) {
  return verifiedContext(...args).pins.networkId;
}
