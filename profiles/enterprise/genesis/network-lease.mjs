import { spawnSync } from 'node:child_process';
import { createHash, randomUUID } from 'node:crypto';
import { requireField } from './common.mjs';

function command(kubectl, namespace, args, input) {
  const result = spawnSync(kubectl, ['--namespace', namespace, ...args, '-o', 'json'], {
    input: input && JSON.stringify(input), encoding: 'utf8', timeout: 30000,
    stdio: ['pipe', 'pipe', 'ignore'],
  });
  requireField(result.status === 0, 'network Lease ' + args[0]);
  return result.stdout.trim() ? JSON.parse(result.stdout) : null;
}

// Use the pinned network ID, never a release or replica name, as the lock key.
export async function withNetworkLease(options, operation) {
  const { kubectl, namespace, networkId, pod } = options;
  requireField(typeof networkId === 'string' && networkId, 'networkId');
  requireField(/^\/[a-zA-Z0-9_./-]+$/.test(kubectl), 'absolute kubectl path');
  requireField(/^[a-z0-9][-a-z0-9]*$/.test(namespace), 'namespace');
  requireField(typeof pod?.name === 'string' && pod.name.trim(), 'POD_NAME');
  requireField(typeof pod.uid === 'string' && pod.uid.trim(), 'POD_UID');
  const hash = createHash('sha256').update(networkId).digest('hex');
  const name = 'service-keys-' + hash.slice(0, 48);
  const current = command(kubectl, namespace, ['get', 'lease', name, '--ignore-not-found']);
  requireField(!current?.metadata.deletionTimestamp && !current?.spec?.holderIdentity,
    'network Lease already held');
  const metadata = { name, namespace };
  if (current) metadata.resourceVersion = current.metadata.resourceVersion;
  metadata.ownerReferences = [{ apiVersion: 'v1', kind: 'Pod', name: pod.name, uid: pod.uid }];
  const lease = { apiVersion: 'coordination.k8s.io/v1', kind: 'Lease', metadata,
    spec: { holderIdentity: randomUUID() } };
  // Create or compare-and-swap. A racing writer must fail before any key operation.
  const held = command(kubectl, namespace, [current ? 'replace' : 'create', '-f', '-'], lease);
  try {
    return await operation();
  } finally {
    // Release only the version we acquired. Never delete another holder's Lease.
    command(kubectl, namespace, ['replace', '-f', '-'], {
      apiVersion: lease.apiVersion, kind: lease.kind,
      metadata: { name, namespace, resourceVersion: held.metadata.resourceVersion },
      spec: {},
    });
  }
}
