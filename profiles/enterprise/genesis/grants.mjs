import { requireField } from './common.mjs';

const protocol = 'openid-connect';
const managed = 'hypermesh.service.grant';

function representation({ scope, audience }) {
  return {
    name: scope, protocol,
    attributes: { 'include.in.token.scope': 'true', [managed]: 'true' },
    protocolMappers: [{
      name: audience, protocol, protocolMapper: 'oidc-audience-mapper',
      config: { 'included.custom.audience': audience, 'access.token.claim': 'true', 'id.token.claim': 'false' },
    }],
  };
}

export function serviceDefaults() {
  return {
    fullScopeAllowed: false, defaultClientScopes: ['basic'], optionalClientScopes: [],
    protocolMappers: [{
      name: 'account_type', protocol, protocolMapper: 'oidc-hardcoded-claim-mapper',
      config: { 'claim.name': 'account_type', 'claim.value': 'service', 'jsonType.label': 'String',
        'access.token.claim': 'true', 'id.token.claim': 'false', 'userinfo.token.claim': 'false' },
    }],
  };
}

function matches(observed, expected) {
  return observed?.protocol === protocol && observed.protocolMapper === expected.protocolMapper &&
    Object.entries(expected.config).every(([key, value]) => observed.config?.[key] === value);
}

async function optionalScope(request, path, grant) {
  const expected = representation(grant);
  const find = async () => (await request('GET', path)).find(row => row.name === grant.scope);
  let row = await find();
  if (!row) {
    await request('POST', path, expected);
    row = await find();
  }
  requireField(row?.id && row.name === expected.name, 'registered client scope');
  const current = await request('GET', path + '/' + encodeURIComponent(row.id));
  requireField(current.attributes?.[managed] === "true", "managed service scope " + grant.scope);
  requireField(current.protocol === protocol && current.name === expected.name &&
    current.attributes?.['include.in.token.scope'] === 'true' &&
    current.protocolMappers?.length === 1 && matches(current.protocolMappers[0], expected.protocolMappers[0]),
    'client scope audience for ' + grant.scope);
  return row.id;
}

export async function reconcileGrants(request, realmPath, client, grants) {
  const { current, path } = client;
  requireField(current.fullScopeAllowed === false && current.directAccessGrantsEnabled === false &&
    current.protocolMappers?.some(mapper => matches(mapper, serviceDefaults().protocolMappers[0])),
    'service account classification');
  const defaults = await request('GET', path + '/default-client-scopes');
  requireField(defaults.length === 1 && defaults[0].name === 'basic', 'service default scopes');
  const optional = path + '/optional-client-scopes';
  const assigned = await request('GET', optional);
  const wanted = new Set();
  for (const grant of grants) {
    const id = await optionalScope(request, realmPath + '/client-scopes', grant);
    wanted.add(id);
    if (!assigned.some(row => row.id === id)) await request('PUT', optional + '/' + encodeURIComponent(id));
  }
  for (const row of assigned) {
    if (row.attributes?.[managed] === 'true' && !wanted.has(row.id)) {
      await request('DELETE', optional + '/' + encodeURIComponent(row.id));
    }
  }
  const confirmed = await request('GET', optional);
  requireField([...wanted].every(id => confirmed.some(row => row.id === id)) &&
    confirmed.every(row => row.attributes?.[managed] !== 'true' || wanted.has(row.id)),
    'confirmed client scope links');
}
