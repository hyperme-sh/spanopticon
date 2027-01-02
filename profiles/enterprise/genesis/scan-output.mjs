// CI only. Match the service wire formats even for keys created inside a Job
// whose inventory never leaves the cluster. Never echo a matching buffer.
import { generateKeyPairSync } from 'node:crypto';

const { privateKey } = generateKeyPairSync('ec', { namedCurve: 'secp384r1' });
const der = privateKey.export({ type: 'pkcs8', format: 'der' });
const wire = der.toString('base64');
const secret = Buffer.from(wire).toString('base64');
// The first 24 DER bytes contain the PKCS#8 version and EC/P-384 identifiers.
// Stop before the private scalar so the marker is independent of the signer.
const header = der.subarray(0, 24);
const encoded = header.toString('base64');
const wrapped = Buffer.from(encoded.slice(0, 30)).toString('base64');
function containsKey(data) {
  if (data.includes(header) || data.includes(encoded) || data.includes(wrapped)) return true;
  const text = data.toString('latin1');
  return /-----BEGIN (?:EC |RSA )?PRIVATE KEY-----\s+[A-Za-z0-9+/]{32}/.test(text) ||
    /"d"\s*:\s*"[A-Za-z0-9_-]{64}"/.test(text);
}

async function scan(stream) {
  let tail = Buffer.alloc(0);
  for await (const chunk of stream) {
    const data = Buffer.concat([tail, chunk]);
    if (containsKey(data)) return false;
    tail = data.subarray(-512);
  }
  return true;
}

for (const sample of [der, wire, secret, privateKey.export({ type: 'pkcs8', format: 'pem' }),
  JSON.stringify(privateKey.export({ format: 'jwk' }))]) {
  const bytes = Buffer.from(sample);
  if (await scan([bytes.subarray(0, 13), bytes.subarray(13)])) {
    throw new Error('Private key detector missed a disposable fixture');
  }
}
if (!await scan(process.stdin)) {
  console.error('Private key detected in disposable deployment output. Content withheld.');
  process.exitCode = 1;
}
