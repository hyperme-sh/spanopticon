import test from "node:test";
import assert from "node:assert/strict";
import {firstEnrollment} from "./sea-first-login.mjs";

function fixture(principal, extra = {}, history) {
  return {waitForResponse(match) {
    for (const op of ["challenge", "complete"]) {
      const r = {
        url: () => "https://api.test.hyperme.sh/auth/sea/" + op,
        status: () => 200,
        request: () => ({method: () => "POST", postDataJSON: () => ({
          challenge: "nonce", signature: "proof", principal: "key", ...extra,
        })}),
        json: () => op === "challenge" ? {principal, challenge: "nonce", history} :
          {principal: "key", currentKey: "key"},
      };
      if (match(r)) return r;
    }
    throw Error("No match");
  }};
}

test("first enrollment excludes returning users and private fields", async () => {
  await firstEnrollment(fixture(null));
  await assert.rejects(firstEnrollment(fixture(null), "production.example"), /Unexpected SEA environment/);
  await assert.rejects(firstEnrollment(fixture("key")));
  await assert.rejects(firstEnrollment(fixture(null, {priv: "fixture"})));
  await assert.rejects(firstEnrollment(fixture(null, {challenge: "different"})));
});

test("fresh creation requires both public history proofs and no private fields", async () => {
  const context = {issuedAt: 42};
  const history = {issuedAt: 42, epub: "a".repeat(43) + "." + "b".repeat(43),
    genesisSig: "c".repeat(128), linkSig: "d".repeat(128)};
  await firstEnrollment(fixture(null, {history}, context), "test", true);
  await assert.rejects(firstEnrollment(fixture(null), "test", true));
  await assert.rejects(firstEnrollment(fixture(null, {history: {...history, priv: "secret"}}, context), "test", true));
});
