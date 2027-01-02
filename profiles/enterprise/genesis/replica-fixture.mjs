// Disposable Kind only. Become ready only after proving possession against the
// public JWK registered for this fixture client, without printing key material.
import { createPrivateKey, createPublicKey, randomBytes, sign, verify } from 'node:crypto';
import { createServer } from 'node:http';

try {
  const response = await fetch('https://fixture:8080/clients?clientId=alpha-api', {
    headers: { authorization: 'Bearer disposable' }, redirect: 'error',
    signal: AbortSignal.timeout(10000),
  });
  const clients = await response.json();
  if (clients.length !== 1 || clients[0].clientId !== 'alpha-api') throw new Error();
  const { keys } = JSON.parse(clients[0].attributes['jwks.string']);
  if (keys.length !== 1 || keys[0].kid !== process.env.KEYCLOAK_CLIENT_KEY_ID ||
      keys[0].alg !== 'ES384') throw new Error();
  const key = createPrivateKey({ key: Buffer.from(process.env.SERVICE_KEY, 'base64'),
    format: 'der', type: 'pkcs8' });
  const challenge = randomBytes(32);
  const registered = createPublicKey({ key: keys[0], format: 'jwk' });
  if (!verify('sha384', challenge, registered, sign('sha384', challenge, key))) throw new Error();
  createServer((req, res) => res.end('ready')).listen(8080);
} catch {
  console.error('Replica failed registered key check');
  process.exitCode = 1;
}
