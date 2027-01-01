import { verify } from './verify-records.mjs';
try { console.log('Verified network', verify(...process.argv.slice(2))); }
catch (error) { console.error(error.message); process.exitCode = 1; }
