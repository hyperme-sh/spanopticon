import { p384 } from '@noble/curves/nist.js';
import { canonicalJsonWithoutSig } from 'sociacl-ids';

export function signEs384(body, key) {
  const canonical = canonicalJsonWithoutSig(body);
  const scalar = Buffer.from(key.export({ format: 'jwk' }).d, 'base64url');
  const signature = p384.sign(Buffer.concat([Buffer.from('hm044-es384-v1\n'), canonical]),
    scalar, { prehash: true, lowS: true, format: 'compact' });
  return { ...body, sig: Buffer.from(signature).toString('base64url') };
}
