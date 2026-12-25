import {admission, boundedStore, rateLimit} from "./admission.mjs";
import assert from "node:assert/strict";
import {mkdir, mkdtemp, readFile, rm} from "node:fs/promises";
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
  gunWire(socket, admission(() => true)()).on("message", data => messages.push(data));
  socket.emit("message", Buffer.from('{"dam":"hi"}'), false);
  socket.emit("message", Buffer.from("[]"), true);
  assert.deepEqual(messages, ['{"dam":"hi"}']);
  assert.equal(socket.code, 1003);
});

function write(soul) {
  return {put:{[soul]:{_:{"#":soul, ">":{value:1}}, value:"ok"}}};
}

test("check the entire batch before forwarding writes to Gun", () => {
  const socket = new EventEmitter();
  socket.close = code => {socket.code = code;};
  const received = [];
  gunWire(socket, admission(() => true)()).on("message", data => received.push(data));
  const valid = write("s3rch/rooms/test/chat");
  socket.emit("message", Buffer.from(JSON.stringify(valid)), false);
  socket.emit("message", Buffer.from(JSON.stringify([valid, write("other/rooms")])), false);
  assert.equal(socket.code, 1008);
  assert.deepEqual(received, [JSON.stringify(valid)]);
  const admit = admission(() => true)();
  assert.ok(!admit(Buffer.from(JSON.stringify(write("s3rch/unknown")))));
  assert.ok(!admit(Buffer.from(JSON.stringify({put:{"s3rch/items":{_:{"#":"other"}}}}))));
  assert.ok(admit(Buffer.from(JSON.stringify(write("s3rch/media/part")))));
});

test("rate windows bound frames and bytes across reconnects", () => {
  let now = 0;
  const limit = rateLimit(10, 2, () => now);
  assert.ok(limit(6));
  assert.ok(!limit(5));
  assert.ok(limit(4));
  assert.ok(!limit(0));
  now += 10000;
  assert.ok(limit(10));
  const connect = admission(() => true);
  const data = Buffer.from('{"dam":"hi"}');
  for (let i = 0; i < 8; i++) {
    const admit = connect();
    for (let n = 0; n < 1024; n++) assert.ok(admit(data));
    assert.ok(!admit(data));
  }
  assert.ok(!connect()(data));
});

test("storage budget survives restart and rejects writes before dispatch while allowing reads", async t => {
  const dir = await mkdtemp(join(tmpdir(), "peer-"));
  t.after(() => rm(dir, {recursive:true, force:true}));
  const open = () => boundedStore(dir, 16384);
  const store = open();
  const put = (disk, file) => new Promise((resolve, reject) =>
    disk.put(file, "record", error => error ? reject(error) : resolve()));
  await put(store, "first");
  await put(store, "first");
  await put(store, "second");
  await assert.rejects(put(store, "third"), /quota/);
  const restored = open();
  await assert.rejects(put(restored, "third"), /quota/);
  const admit = admission(restored.hasSpace)();
  assert.ok(!admit(Buffer.from(JSON.stringify(write("s3rch/items/check")))));
  assert.ok(admit(Buffer.from('{"get":{"#":"s3rch/items/check"}}')));
});

test("failed Radisk rename releases the staging file for the next write", async t => {
  const dir = await mkdtemp(join(tmpdir(), "peer-"));
  t.after(() => rm(dir, {recursive:true, force:true}));
  const store = boundedStore(dir, 8192);
  await mkdir(join(dir, "blocked"));
  const persist = file => new Promise((resolve, reject) =>
    store.put(file, "retained", error => error ? reject(error) : resolve()));
  await assert.rejects(persist("blocked"), {code:"EISDIR"});
  await persist("valid");
  assert.equal(await readFile(join(dir, "valid"), "utf8"), "retained");
});
