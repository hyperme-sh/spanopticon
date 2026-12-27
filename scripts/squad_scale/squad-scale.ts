import { readFileSync } from "node:fs";
import { createSeaPair } from "./lib/identity/sea";
import { historyProof, prove } from "./lib/identity/browser-enrollment";
import { prepareSquad, verifiedOwner } from "./lib/squad-owner-journal";
import { hkdfSync } from "node:crypto";
import { grantSoul, postSoul } from "sociacl-ids";
import { ownerRotateId, signOwnerSeeGrant, signOwnerPostGrant } from "sociacl-ids/owner-chain";

async function main() {
  const input = JSON.parse(readFileSync(0, "utf8"));
  if (input.result) {
    console.log(verifiedOwner(input.squad, input.at, input.result, input.at));
    return;
  }
  process.env.NEXT_PUBLIC_MEDIA_TENANT_ID = input.tenant;
  Date.now = () => input.at * 1000;
  const proofs = [];
  let squad, grants;
  for (const start of input.starts) {
    const pair = await createSeaPair();
    const { iss, sub } = start.history;
    proofs.push({ ...await prove(start, pair), ...await historyProof(start, pair, iss, sub) });
    if (proofs.length !== 65) continue;
    squad = await prepareSquad(pair);
    const key = new Uint8Array(hkdfSync("sha384", Buffer.from(pair.priv, "base64url"),
      squad.forum, "s3rch-squad-owner-v1", 48));
    const at = input.at;
    const record = { object: squad.forum, owner: squad.principal, accessor: proofs[0].principal,
      stated: 1, issuedAt: at, hamState: at, from: at, until: at + 86400 };
    grants = ["see", "post"].map(kind => {
      const signed = (kind === "see" ? signOwnerSeeGrant : signOwnerPostGrant)(record, key, squad.rotation.nextKey);
      if (!signed.ok) throw Error("grant signing failed");
      return { kind, record: signed.value,
        soul: (kind === "see" ? grantSoul : postSoul)(record.owner, record.object, record.accessor) };
    });
    key.fill(0);
  }
  if (!squad) throw Error("missing owner 65");
  const { rotation, ownership, forum } = squad;
  console.log(JSON.stringify({ proofs, squad, grants, rows: [
    { kind: "owner-rotate", soul: ownerRotateId(rotation), record: rotation },
    { kind: "object", soul: forum, record: ownership },
  ] }));
}
void main();
