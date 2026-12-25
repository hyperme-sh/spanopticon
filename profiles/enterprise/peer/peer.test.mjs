import assert from "node:assert/strict";
import {mkdtemp, rm} from "node:fs/promises";
import {tmpdir} from "node:os";
import {join} from "node:path";
import {test} from "node:test";
import {EventEmitter} from "node:events";
import {gunWire, policy} from "./peer.mjs";
import {empty, publish, pull, refresh, restore} from "./feed.mjs";

const testId = "a".repeat(36);
const production = "b".repeat(36);
const post = {
  uri: "at://did:plc:example/app.bsky.feed.post/example",
  author: {handle:"example.org", did:"did:plc:example"},
  record: {text:"A public item", createdAt:"2026-01-02T00:00:00Z"}
};

test("tenant Worker credentials and WebSocket origins are both mandatory", () => {
  assert.throws(() => policy({}));
  assert.throws(() => policy({S3RCH_TEST_ORIGIN_ID:testId, S3RCH_PEER_ORIGIN:production}));
  const check = policy({S3RCH_TEST_ORIGIN_ID:testId});
  const headers = {"x-azure-fdid":testId, origin:"https://test.s3r.ch"};
  assert.ok(check(headers, true));
  assert.ok(!check({...headers, origin:"https://s3r.ch"}, true));
  assert.ok(!check({...headers, origin:undefined}, true));
  assert.ok(check({...headers, origin:undefined}, false));
  assert.ok(!check({...headers, "x-azure-fdid":production}, false));
  const prod = policy({S3RCH_PEER_ORIGIN:production});
  for (const origin of ["https://www.s3r.ch", "https://s3r.ch"]) {
    assert.ok(prod({"x-s3rch-peer-origin":production, origin}, true));
  }
  assert.ok(!prod(headers, true));
});

test("refresh persists public items only and retains the previous window on failure", async t => {
  const dir = await mkdtemp(join(tmpdir(), "peer-"));
  t.after(() => rm(dir, {recursive:true, force:true}));
  const path = join(dir, "snapshot.json");
  const puts = [];
  const gun = {get() {return this;}, put(row) {puts.push(row);}};
  assert.deepEqual(await restore(path), empty);
  const result = await refresh(path, gun, empty, async (url, options) => {
    assert.equal(new URL(url).origin, "https://public.api.bsky.app");
    assert.equal(options.redirect, "error");
    return Response.json({feed:[{post}, {post}, {post:{...post, uri:"bogus"}}]});
  });
  assert.equal(result.items.length, 1);
  assert.equal(puts[0].tags, "atproto,bsky,social");
  assert.equal(puts[0].id, post.uri);
  await assert.rejects(refresh(path, gun, result, async () => Response.json({feed:[]})));
  assert.deepEqual(await restore(path), result);
  publish(gun, {...result, items:[]}, result);
  assert.equal(puts[2].unshared, 1);
  assert.equal(puts[2].body, null);
});

test("discard oversized and non-successful responses", async () => {
  await assert.rejects(pull(async () => new Response(new Uint8Array(2097153))), /too large/);
  await assert.rejects(pull(async () => new Response("", {status:503})), /unavailable/);
});

test("Gun wire receives text frames as strings and rejects binary frames", () => {
  const socket = new EventEmitter();
  const messages = [];
  socket.close = code => {socket.code = code;};
  gunWire(socket).on("message", data => messages.push(data));
  socket.emit("message", Buffer.from('{"dam":"hi"}'), false);
  socket.emit("message", Buffer.from("[]"), true);
  assert.deepEqual(messages, ['{"dam":"hi"}']);
  assert.equal(socket.code, 1003);
});
