import assert from "node:assert/strict";
import test from "node:test";
import { verifyFreshVault } from "./fresh-vault.mjs";

function fixture({ busy = false, bothWin = false, wrongHead = false, existing = false } = {}) {
  let head = existing ? {} : null;
  let object = null;
  let version = 0;
  const ok = data => Response.json(data, { headers: { "Cache-Control": "private, no-store" } });
  return {
    owner: "synthetic", origin: "https://site.example", vaultId: "a".repeat(64),
    sign: data => data.toString(),
    post(path, { op, sig, bytes }) {
      assert.equal(path, "/api/v1/acl/sociacl/vault");
      assert.deepEqual(JSON.parse(sig), ["s3rch-vault-operation-v1", op.origin, op.owner, op.vaultId,
        op.action, op.id, op.digest, op.expected, op.issuedAt, op.expiresAt]);
      if (op.action === "read") return ok(wrongHead && head ? { ...head, bytes: "" } : head);
      if (op.action === "getObject") return ok(object);
      if (op.action === "putObject") {
        assert.equal(op.id, op.digest);
        object ??= { bytes };
        return ok({ ok: true });
      }
      assert.equal(op.action, "write");
      if (busy && op.expected) {
        busy = false;
        return new Response(null, { status: 429 });
      }
      if (!bothWin && op.expected !== (head?.revision ?? null)) return new Response(null, { status: 409 });
      head = { bytes, revision: String(++version).repeat(64) };
      return ok({ revision: head.revision });
    },
  };
}

test("fresh vault publication and conditional replacement", async () => {
  await verifyFreshVault(fixture());
  await verifyFreshVault(fixture({ busy: true }));
  await assert.rejects(verifyFreshVault(fixture({ existing: true })), /unused/);
  await assert.rejects(verifyFreshVault(fixture({ bothWin: true })), /one publication/);
  await assert.rejects(verifyFreshVault(fixture({ wrongHead: true })), /published candidate/);
});
