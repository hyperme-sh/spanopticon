// Generate references only. Compose reads env_file before starting dependencies.
import { read, requireField } from './common.mjs';

const [file, keycloak] = process.argv.slice(2);
const valid = name => typeof name === 'string' && /^[a-zA-Z0-9][a-zA-Z0-9._-]*$/.test(name);
const job = 'service-reconciler';
requireField(file?.trim(), 'SERVICE_CONFIG/services.json');
requireField(valid(keycloak) && keycloak !== job, 'KEYCLOAK_SERVICE');
const declarations = read(file, true).services;
requireField(Array.isArray(declarations) && declarations.length, 'services');
const services = Object.create(null);
services[job] = {
  command: ['reuse'],
  depends_on: { [keycloak]: { condition: 'service_started' } },
};
for (const [index, service] of declarations.entries()) {
  const name = service?.name;
  requireField(valid(name) && name !== keycloak && !Object.hasOwn(services, name), 'services[' + index + '].name');
  services[name] = {
    env_file: ['${SERVICE_DELIVERY:?service env directory}/' + name + '.env'],
    depends_on: { [job]: { condition: 'service_completed_successfully' } },
  };
}
console.log(JSON.stringify({ services }, null, 2));
