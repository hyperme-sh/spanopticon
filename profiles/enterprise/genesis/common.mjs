import { createPrivateKey, createPublicKey, generateKeyPairSync } from 'node:crypto';
import { readFileSync, writeFileSync } from 'node:fs';

export function requireField(value, field) {
  if (!value) throw new Error('Missing or invalid ' + field);
  return value;
}
export function read(file, json = false) {
  try {
    const text = readFileSync(file, 'utf8');
    return json ? JSON.parse(text) : text;
  } catch {
    throw new Error('Missing or invalid ' + file);
  }
}
export function save(file, value) {
  writeFileSync(file, typeof value === 'string' ? value : JSON.stringify(value) + '\n',
    { mode: 0o600, flag: 'wx', flush: true });
}
export function generate() {
  return generateKeyPairSync('ec', { namedCurve: 'secp384r1' }).privateKey;
}
export function pem(key) {
  return key.export({ format: 'pem', type: 'pkcs8' });
}
export function publicJwk(key) {
  const { kty, crv, x, y } = createPublicKey(key).export({ format: 'jwk' });
  requireField(kty === 'EC' && crv === 'P-384', 'ES384 signing key');
  return { kty, crv, x, y, use: 'sig', alg: 'ES384', key_ops: ['verify'] };
}
export function privateKey(file) {
  const text = read(file);
  try { return createPrivateKey(text); }
  catch { throw new Error('Missing or invalid ' + file); }
}
