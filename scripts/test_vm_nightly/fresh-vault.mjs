// Executable contract for a disposable enrolled owner. The browser fixture
// owns signing and the authenticated transport. Never receive private keys.
import { createHash, randomBytes } from "node:crypto";

const endpoint = "/api/v1/acl/sociacl/vault";
const hash = data => createHash("sha256").update(data).digest("hex");

export async function verifyFreshVault({ owner, origin, vaultId, sign, post }) {
  async function operation(action, data = null, expected = null, id = vaultId) {
    const issuedAt = Math.floor(Date.now() / 1000);
    const expiresAt = issuedAt + 60;
    const digest = data && hash(data);
    const op = { v: 1, origin, owner, vaultId, action, id, digest, expected, issuedAt, expiresAt };
    const transcript = ["s3rch-vault-operation-v1", origin, owner, vaultId, action, id,
      digest, expected, issuedAt, expiresAt];
    const sig = await sign(Buffer.from(JSON.stringify(transcript)));
    return post(endpoint, { op, sig, bytes: data && data.toString("base64") });
  }

  async function success(response) {
    if (response.status !== 200 || !response.headers.get("cache-control")?.includes("no-store")) {
      throw Error("Expected uncached vault success");
    }
    return response.json();
  }

  if (await success(await operation("read")) !== null) throw Error("Vault must be unused");
  const object = randomBytes(64);
  const id = hash(object);
  if (await success(await operation("getObject", null, null, id)) !== null) throw Error("Unexpected object");
  for (let attempt = 0; attempt < 2; attempt++) {
    const saved = await success(await operation("putObject", object, null, id));
    if (saved.ok !== true) throw Error("Object publication failed");
  }
  const found = await success(await operation("getObject", null, null, id));
  if (found.bytes !== object.toString("base64")) throw Error("Object changed");

  const first = await success(await operation("write", randomBytes(64)));
  if (!/^[a-f0-9]{64}$/.test(first.revision)) throw Error("Missing initial revision");
  const heads = [randomBytes(64), randomBytes(64)];
  const results = await Promise.all(heads.map(data => operation("write", data, first.revision)));
  const winner = results.findIndex(r => r.status === 200);
  if (winner < 0) throw Error("Expected one publication");
  const loser = 1 - winner;
  // A concurrent body may be refused before reaching the publication lock.
  // Retry that contender once against its original revision after the winner.
  if (results[loser].status === 429) {
    results[loser] = await operation("write", heads[loser], first.revision);
  }
  if (results[loser].status !== 409) throw Error("Expected one publication");
  const revision = (await success(results[winner])).revision;
  if (!/^[a-f0-9]{64}$/.test(revision) || revision === first.revision) throw Error("Revision did not advance");
  const current = await success(await operation("read"));
  if (current.revision !== revision || current.bytes !== heads[winner].toString("base64")) {
    throw Error("Read did not return the published candidate");
  }
}
