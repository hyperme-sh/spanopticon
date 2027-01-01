// Disposable CI signer and checks. This file is never copied into the verifier image.
import { checkServices } from './service-fixture.mjs';
import { randomBytes } from 'node:crypto';
import { mkdirSync, readFileSync, cpSync, renameSync, chmodSync, writeFileSync } from 'node:fs';
import { spawnSync } from 'node:child_process';
import { join, dirname } from 'node:path';
import { fileURLToPath } from 'node:url';
import { secp256k1 } from '@noble/curves/secp256k1.js';
import { keccak_256 } from '@noble/hashes/sha3.js';
import { generate, pem, publicJwk, privateKey, save, read } from './common.mjs';
import assert from 'node:assert/strict';

const thisFile = fileURLToPath(import.meta.url);
const [dir, source] = process.argv.slice(2);
const backup = join(dir, 'offline');
const recovery = join(dir, 'recovery');
const pins = join(dir, 'pins.json');
const state = join(dir, 'state');
const settings = join(dir, 'settings.json');
const wallet = join(dir, 'wallet.bin');

if (source === 'sign') {
  const message = readFileSync(0);
  const header = Buffer.from('\x19Ethereum Signed Message:\n' + message.length);
  const sig = secp256k1.sign(keccak_256(Buffer.concat([header, message])), readFileSync(wallet),
    { prehash: false, format: 'recovered' });
  process.stdout.write('0x' + Buffer.from([...sig.slice(1), 27 + sig[0]]).toString('hex'));
} else if (source === 'check') {
  const row = read(settings, true).networks[0];
  const run = (action, directory = state, pinFile = pins) => spawnSync(process.execPath,
    [join(dirname(thisFile), 'bootstrap.mjs'), action, settings, directory, pinFile], { encoding: 'utf8' });
  const record = read(state + '/public/genesis.json', true);
  await checkServices(state, pins, record);
  assert.equal(record.root.source, row.source ?? "generated");
  assert.equal(record.recoveryMethod, row.recoveryMethod);
  if (sourceIsGenerated(row)) assert.deepEqual(publicJwk(privateKey(backup + '/root.pem')), record.root.publicKey);
  if (row.recoveryMethod === 'offline-es384') {
    assert.deepEqual(publicJwk(privateKey(recovery + '/recovery.pem')), record.recoveryPublicKey);
    assert.notDeepEqual(record.recoveryPublicKey, record.root.publicKey);
  } else assert.equal('recoveryPublicKey' in record, false);
  assert.equal(run('create').status, 1);
  const restored = join(dir, 'restored');
  cpSync(state, restored, { recursive: true });
  renameSync(backup, backup + '-detached');
  assert.equal(run('reuse').status, 0);
  assert.equal(run('reuse', restored, backup + '-detached/pins.json').status, 0);
  const other = join(dir, 'other.json');
  save(other, { ...read(pins, true), networkId: 'net:' + '0'.repeat(64) });
  assert.equal(run('reuse', restored, other).status, 1);
  for (const file of ['public/genesis.json', 'public/delegate.json', 'reconciler/delegate.pem']) {
    const path = join(restored, file);
    renameSync(path, path + '.saved');
    const failure = run('reuse', restored);
    assert.equal(failure.status, 1);
    assert.ok(failure.stderr.includes(file));
    renameSync(path + '.saved', path);
  }
  assert.equal(JSON.stringify([record, read(pins, true), read(state + '/public/delegate.json', true)]).includes('PRIVATE KEY'), false);
} else {
  mkdirSync(backup);
  mkdirSync(recovery);
  const row = { name: process.env.GENESIS_NETWORK, source: ["generated", "frozen"].includes(source) ? undefined : source,
    recoveryMethod: source === 'generated' ? 'offline-es384' : 'freeze-until-out-of-band-proof' };
  if (source === 'operator') {
    row.pem = join(dir, 'operator.pem');
    save(row.pem, pem(generate()));
    row.chain = join(dir, 'operator.crt');
    assert.equal(spawnSync('/usr/bin/openssl', ['req', '-new', '-x509', '-sha384', '-key', row.pem,
      '-subj', '/CN=disposable', '-out', row.chain]).status, 0);
  }
  if (source === 'wallet') {
    const key = randomBytes(32);
    writeFileSync(wallet, key, { mode: 0o600, flag: 'wx' });
    const raw = secp256k1.getPublicKey(key, false);
    const lower = Buffer.from(keccak_256(raw.slice(1))).toString('hex').slice(-40);
    const checksum = Buffer.from(keccak_256(Buffer.from(lower))).toString('hex');
    row.address = '0x' + [...lower].map((c,i) => Number.parseInt(checksum[i],16) >= 8 ? c.toUpperCase() : c).join('');
    const signer = join(dir, 'sign');
    save(signer, '#!/bin/sh\nexec node "$GENESIS_FIXTURE" "$(dirname "$0")" sign\n');
    chmodSync(signer, 0o700);
  }
  save(settings, { realm: 'fixture', issuer: 'https://issuer.test/realms/fixture', networks: [row] });
}
function sourceIsGenerated(row) { return (row.source ?? "generated") === 'generated'; }
