import { spawnSync } from 'node:child_process';
import { X509Certificate } from 'node:crypto';
import { mkdirSync, realpathSync, existsSync } from 'node:fs';
import { resolve, dirname, sep } from 'node:path';
import { p384 } from '@noble/curves/nist.js';
import { canonicalJsonWithoutSig, genesisNetworkIdFromValue } from 'sociacl-ids';
import { generate, privateKey, publicJwk, pem, read, requireField, save } from './common.mjs';
import { verify } from './verify-records.mjs';

function signed(record, key) {
  const body = { ...record, alg: key ? 'ES384' : 'EIP-191' };
  const canonical = canonicalJsonWithoutSig(body);
  if (key) {
    const scalar = Buffer.from(key.export({ format: 'jwk' }).d, 'base64url');
    const signature = p384.sign(Buffer.concat([Buffer.from('hm044-es384-v1\n'), canonical]),
      scalar, { prehash: true, lowS: true, format: 'compact' });
    return { ...body, sig: Buffer.from(signature).toString('base64url') };
  }
  const domain = record.kind === 'hm044-network-genesis'
    ? 'spanopticon-network-genesis/1' : 'spanopticon-network-delegate/1';
  const signer = requireField(process.env.GENESIS_WALLET_SIGNER, 'GENESIS_WALLET_SIGNER');
  const result = spawnSync(signer, [], {
    input: Buffer.concat([Buffer.from(domain + '\n' + record.kind + '\n'), canonical]),
    stdio: ['pipe', 'pipe', 'ignore'], maxBuffer: 4096,
  });
  requireField(result.status === 0, 'wallet signature');
  return { ...body, sig: result.stdout.toString().trim() };
}

function makeRoot(config, backup) {
  const source = config.source ?? 'generated';
  if (source === 'wallet') {
    return { root: { source, address: requireField(config.address, 'address') } };
  }
  requireField(['generated', 'operator'].includes(source), 'source');
  const key = source === 'operator' ? privateKey(requireField(config.pem, 'pem')) : generate();
  const root = { source, publicKey: publicJwk(key) };
  if (source === 'generated') save(backup + '/root.pem', pem(key));
  if (config.chain) {
    requireField(source === 'operator', 'chain source');
    const chain = read(config.chain);
    const blocks = chain.match(/-----BEGIN CERTIFICATE-----[\s\S]+?-----END CERTIFICATE-----/g);
    requireField(blocks?.length && blocks.join('').replace(/\s/g, '') === chain.replace(/\s/g, ''), 'chain');
    const certs = blocks.map(block => new X509Certificate(block));
    requireField(certs[0].checkPrivateKey(key), 'certificate public key');
    for (let i = 1; i < certs.length; ++i) {
      requireField(certs[i].ca && certs[i-1].checkIssued(certs[i])
        && certs[i-1].verify(certs[i].publicKey), 'certificate chain');
    }
    root.certificatePem = chain;
  }
  return { key, root };
}

function create(config, state, pins) {
  const { name, issuer, realm, recoveryMethod } = config;
  requireField(typeof name === 'string' && /^[A-Za-z0-9][A-Za-z0-9._:/-]{0,254}$/.test(name), 'name');
  requireField(typeof realm === 'string' && realm.length, 'realm');
  requireField(typeof issuer === 'string' && issuer.startsWith('https://')
    && issuer.endsWith('/realms/' + realm), 'issuer');
  requireField(['offline-es384', 'freeze-until-out-of-band-proof', 'operator-offline-backup'].includes(recoveryMethod),
    'recoveryMethod');
  const backup = realpathSync(requireField(process.env.GENESIS_BACKUP, 'GENESIS_BACKUP'));
  const recovery = recoveryMethod === 'offline-es384' ? realpathSync(requireField(process.env.GENESIS_RECOVERY_BACKUP, 'GENESIS_RECOVERY_BACKUP')) : null;
  const paths = [resolve(realpathSync(dirname(state)), state.split(sep).at(-1)), backup];
  if (recovery) paths.push(recovery);
  for (const a of paths) for (const b of paths) {
    if (a !== b) requireField(!a.startsWith(b + sep), 'separate custody directories');
  }
  requireField(new Set(paths).size === paths.length, 'separate custody directories');
  requireField(!existsSync(pins) && !existsSync(state), 'fresh state and pin destinations');
  mkdirSync(state, { mode: 0o700 });
  const { key, root } = makeRoot(config, backup);
  const body = { v: 1, kind: 'hm044-network-genesis', name, networkClass: 'spanopticon',
    keycloakIssuer: issuer, realm, recoveryMethod, root };
  if (recovery) {
    const offline = generate();
    save(recovery + '/recovery.pem', pem(offline));
    body.recoveryPublicKey = publicJwk(offline);
  }
  const genesis = signed(body, key);
  const networkId = requireField(genesisNetworkIdFromValue(genesis).value, 'networkId');
  const delegateKey = generate();
  const notBefore = Math.floor(Date.now() / 1000);
  const delegate = signed({ v: 1, kind: 'hm044-network-delegate', networkId,
    spanopticonPrincipal: name, seq: 1, purpose: 'service-certification',
    delegatePublicKey: publicJwk(delegateKey), notBefore, notAfter: notBefore + 730 * 86400,
    revokedDelegateIds: [] }, key);
  mkdirSync(state + '/public', { mode: 0o700 });
  mkdirSync(state + '/reconciler', { mode: 0o700 });
  save(state + '/public/genesis.json', genesis);
  save(state + '/public/delegate.json', delegate);
  save(state + '/reconciler/delegate.pem', pem(delegateKey));
  const pin = { networkId, root, issuer, spanopticonPrincipal: name, delegateSeq: delegate.seq };
  save(backup + '/pins.json', pin);
  verify(state + '/public', backup + '/pins.json', state + '/reconciler/delegate.pem');
  save(pins, pin);
}

process.umask(0o077);
try {
  const [action, settings, state, pins] = process.argv.slice(2);
  requireField(['create', 'reuse'].includes(action) && settings && state && pins, 'create|reuse SETTINGS STATE PINS');
  const deployment = read(settings, true);
  const network = requireField(process.env.GENESIS_NETWORK, 'GENESIS_NETWORK');
  const selected = deployment.networks.filter(row => row.name === network);
  requireField(selected.length === 1, 'GENESIS_NETWORK selection');
  const config = { issuer: deployment.issuer, realm: deployment.realm, ...selected[0] };
  if (action === 'create') create(config, resolve(state), resolve(pins));
  const pin = read(pins, true);
  const genesis = read(state + '/public/genesis.json', true);
  requireField(pin.issuer === config.issuer && pin.spanopticonPrincipal === config.name
    && genesis.realm === config.realm && genesis.recoveryMethod === config.recoveryMethod && genesis.root.source === (config.source ?? 'generated'),
    'deployment settings');
  console.log('Verified network', verify(state + '/public', pins, state + '/reconciler/delegate.pem'));
} catch (error) {
  console.error(error.message);
  process.exitCode = 1;
}
