import { createHash, createPrivateKey } from 'node:crypto';
import { isDeepStrictEqual as equal } from 'node:util';
import { canonicalJsonWithoutSig, createHm044DelegateState, verifyServiceRecord } from 'sociacl-ids';
import { generate, publicJwk, requireField } from './common.mjs';
import { signEs384 } from './sign.mjs';

function identifier(jwk) {
  return createHash('sha256').update(canonicalJsonWithoutSig(jwk)).digest('hex');
}

export function loadServiceKey(value, setting) {
  try {
    const input = value.trim();
    if (input.startsWith('{')) {
      const jwk = JSON.parse(input);
      requireField(jwk.kty === 'EC' && jwk.crv === 'P-384' && jwk.d, setting);
      return createPrivateKey({ key: jwk, format: 'jwk' });
    }
    const key = Buffer.from(input, 'base64');
    requireField(key.length && key.toString('base64') === input, setting);
    const parsed = createPrivateKey({ key, type: 'pkcs8', format: 'der' });
    requireField(parsed.asymmetricKeyDetails?.namedCurve === 'secp384r1', setting);
    return parsed;
  } catch {
    throw new Error('Missing or invalid ' + setting);
  }
}

export function serviceRecord(context, service, previous, now) {
  const { pins, genesis, delegate, signer, revokedKids, revokedDelegateIds } = context;
  const { clientId, keySetting } = service;
  const key = previous === null ? generate() : loadServiceKey(previous.privateKey, keySetting);
  const publicKey = publicJwk(key);
  const kid = identifier(publicKey);
  const certificate = previous === null ? signEs384({
    v: 1, kind: 'service-key-certificate', networkId: pins.networkId,
    keycloakIssuer: pins.issuer, clientId, kid, publicKey, alg: 'ES384',
    delegateKid: identifier(delegate.delegatePublicKey), notBefore: now,
    notAfter: Math.min(now + 30 * 86400, delegate.notAfter),
  }, signer) : previous.certificate;
  const result = verifyServiceRecord(genesis, delegate, certificate, createHm044DelegateState(), now, {
    network: pins, issuer: pins.issuer, clientId, kid, revokedKids, revokedDelegateIds,
  });
  requireField(result.ok && result.value.kind === 'service-key-certificate'
    && equal(result.value.publicKey, publicKey), 'service certificate for ' + clientId);
  return { certificate, privateKey: key.export({ format: 'der', type: 'pkcs8' }).toString('base64') };
}
