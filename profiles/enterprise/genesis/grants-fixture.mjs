import assert from 'node:assert/strict';
import { reconcileGrants, serviceDefaults } from './grants.mjs';

export async function checkGrants() {
  const scopes = new Map();
  const others = { id: 'another', name: 'unrelated' };
  const links = new Map([[others.id, others]]);
  const client = { path: '/clients/worker', current: { ...serviceDefaults(), directAccessGrantsEnabled: false } };
  let writes = 0;
  const request = async (method, path, body) => {
    const id = path.split('/').at(-1);
    if (method === 'GET') {
      if (path === '/realm/client-scopes') return [...scopes.values()];
      if (path.startsWith('/realm/client-scopes/')) return scopes.get(id);
      if (path === client.path + '/default-client-scopes') return [{ name: 'basic' }];
      assert.equal(path, client.path + '/optional-client-scopes');
      return [...links.values()];
    }
    writes++;
    if (method === 'POST') {
      assert.equal(path, '/realm/client-scopes');
      const key = 'id-' + body.name;
      scopes.set(key, { ...body, id: key });
    } else {
      assert.equal(path, client.path + '/optional-client-scopes/' + id);
      if (method === 'PUT') links.set(id, scopes.get(id));
      else if (method === 'DELETE') links.delete(id);
      else assert.fail('unexpected method');
    }
  };
  const grants = ['read', 'write'].map(op => ({ scope: 'spanopticon.status.' + op, audience: 'spanopticon' }));
  const apply = rows => reconcileGrants(request, '/realm', client, rows);
  await apply(grants);
  await apply(grants);
  assert.equal(writes, 4);
  assert.equal(links.size, 3);
  await assert.rejects(apply([{ ...grants[0], audience: 'plane' }]), /audience/);
  await apply(grants.slice(0, 1));
  assert.deepEqual([...links.values()].map(row => row.name), ['unrelated', grants[0].scope]);
  const existing = scopes.get("id-" + grants[1].scope);
  delete existing.attributes["hypermesh.service.grant"];
  await assert.rejects(apply(grants), /managed service scope/);
  assert.equal(links.has(existing.id), false);
  await apply([]);
  assert.deepEqual([...links.keys()], [others.id]);
}
