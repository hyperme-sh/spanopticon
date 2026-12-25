import {guardUpgrade, visitor, route} from "./worker.mjs";
import {admission, boundedStore, rateLimit} from "./admission.mjs";
import assert from "node:assert/strict";
import {mkdir, mkdtemp, readFile, rm} from "node:fs/promises";
import {tmpdir} from "node:os";
import {join} from "node:path";
import {test} from "node:test";
import {EventEmitter} from "node:events";
import {gunWire, policy, socketPool} from "./peer.mjs";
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
  gunWire(socket, admission(() => true)("visitor", new EventEmitter())).on("message", data => messages.push(data));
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
  gunWire(socket, admission(() => true)("visitor", new EventEmitter())).on("message", data => received.push(data));
  const valid = write("s3rch/rooms/test/chat");
  socket.emit("message", Buffer.from(JSON.stringify(valid)), false);
  socket.emit("message", Buffer.from(JSON.stringify([valid, write("other/rooms")])), false);
  assert.equal(socket.code, 1008);
  assert.deepEqual(received, [JSON.stringify(valid)]);
  const admit = admission(() => true)("visitor", new EventEmitter());
  assert.ok(!admit(Buffer.from(JSON.stringify(write("s3rch/unknown")))));
  assert.ok(!admit(Buffer.from(JSON.stringify({put:{"s3rch/rooms":{_:{"#":"other"}}}}))));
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
  const connect = admission(() => true, () => now, 2);
  const data = Buffer.from('{"dam":"hi"}');
  for (let i = 0; i < 2; i++) {
    const socket = new EventEmitter();
    const admit = connect("one", socket);
    for (let n = 0; n < 1024; n++) assert.ok(admit(data));
    assert.ok(!admit(data));
    socket.emit("close");
  }
  for (let n = 0; n < 8; n++) assert.ok(!connect("one", new EventEmitter())(data));
  assert.equal(connect("one", new EventEmitter()), null);
  const second = new EventEmitter();
  assert.ok(connect("two", second)(data));
  second.emit("close");
  assert.equal(connect("three", new EventEmitter()), null);
  now += 10000;
  assert.ok(connect("three", new EventEmitter())(data));
});

test("Worker derives a stable visitor key and overwrites untrusted headers", async () => {
  const keys = [];
  const limiter = {limit:async ({key}) => ({success:keys.push(key) <= 2})};
  const headers = new Headers({"x-s3rch-peer-visitor":"untrusted", "x-forwarded-for":"192.0.2.2"});
  assert.equal((await guardUpgrade({headers}, headers, testId, limiter)).status, 403);
  headers.set("cf-connecting-ip", "192.0.2.1");
  assert.equal(await guardUpgrade({headers}, headers, testId, limiter), null);
  assert.equal(visitor(Object.fromEntries(headers), testId), keys[0]);
  assert.equal(visitor(Object.fromEntries(headers), production), null);
  headers.set("x-forwarded-for", "192.0.2.3");
  assert.equal(await guardUpgrade({headers}, headers, testId, limiter), null);
  assert.equal(keys[0], keys[1]);
  assert.equal((await guardUpgrade({headers}, headers, testId, limiter)).status, 429);
  assert.equal(visitor(Object.fromEntries(headers), testId), null);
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
  const admit = admission(restored.hasSpace)("visitor", new EventEmitter());
  assert.ok(!admit(Buffer.from(JSON.stringify(write("s3rch/rooms/check")))));
  assert.ok(admit(Buffer.from('{"get":{"#":"s3rch/rooms/check"}}')));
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

test("Worker routes only peer paths with authenticated upgrades and no browser secrets", async () => {
  const env = {PEER_ORIGIN_URL:"https://peer.example.org", S3RCH_TEST_ORIGIN_ID:testId,
    PEER_UPGRADES:{limit:async () => ({success:true})}};
  const headers = new Headers({upgrade:"websocket", origin:"https://test.s3r.ch",
    "cf-connecting-ip":"192.0.2.1", cookie:"private", "x-s3rch-peer-visitor":"client"});
  const request = {method:"GET", url:"https://test.s3r.ch/gun", headers};
  const forward = (url, init) => ({url, headers:Object.fromEntries(init.headers)});
  const result = await route(request, env, forward);
  assert.equal(result.url, env.PEER_ORIGIN_URL + "/gun");
  assert.equal(result.headers.cookie, undefined);
  assert.ok(policy(env)(result.headers, true));
  assert.ok(visitor(result.headers, testId));
  headers.delete("upgrade");
  request.url = "https://test.s3r.ch/feed-cache/snapshot.json";
  assert.equal((await route(request, env, forward)).url, env.PEER_ORIGIN_URL + "/feed-cache/snapshot.json");
  request.url = "https://test.s3r.ch/api/seed";
  assert.equal((await route(request, env, forward)).status, 404);
});

test("evict idle leases before checking global and visitor capacity", () => {
  let now = 0;
  const pool = socketPool(admission(() => true, () => now), () => now, 9);
  function socket() {
    const wire = new EventEmitter();
    wire.destroy = () => {wire.destroyed = true;};
    return wire;
  }
  const idle = Array.from({length:8}, socket);
  for (const wire of idle) assert.ok(pool.reserve("idle", wire));
  const active = socket();
  const admit = pool.reserve("active", active);
  assert.equal(pool.reserve("third", socket()), null);
  now = 90000;
  assert.ok(admit(Buffer.from('{"dam":"hi"}')));
  now = 120000;
  assert.ok(pool.reserve("idle", socket()));
  assert.ok(idle.every(wire => wire.destroyed));
  assert.ok(!active.destroyed);
  for (const wire of idle) wire.emit("close");
  now = 210000;
  pool.sweep();
  assert.ok(active.destroyed);
});

test("remote seed and metadata are read-only, including root links and batched replies", () => {
  const admit = admission(() => true)("visitor", new EventEmitter());
  const accepted = message => admit(Buffer.from(JSON.stringify(message)));
  const change = (soul, key, value) => ({put:{[soul]:{_:{"#":soul, ">":{[key]:1}}, [key]:value}}});
  const room = write("s3rch/rooms/room/chat");
  for (const key of ["items", "meta"]) {
    const soul = "s3rch/" + key;
    assert.ok(accepted({get:{"#":soul}}));
    assert.ok(!accepted(write(soul)));
    assert.ok(!accepted([room, {"@":"read", ...write(soul + "/entry")}]));
    assert.ok(!accepted(change("s3rch", key, null)));
    assert.ok(!accepted(change("s3rch", key, {"#":"s3rch/rooms"})));
    assert.ok(!accepted(change("s3rch", "rooms", {"#":soul})));
    assert.ok(!accepted(change("s3rch/media", "alias", {"#":soul + "/entry"})));
  }
  assert.ok(accepted([change("s3rch", "rooms", {"#":"s3rch/rooms"}), room, write("s3rch/media/part")]));
});

test("bot and Visor statements use exact links without acquiring seed write access", () => {
  const admit = admission(() => true)("reporter", new EventEmitter());
  const accepted = message => admit(Buffer.from(JSON.stringify(message)));
  const items = "s3rch/items";
  const seed = post.uri.replace(/[.#$[\]]/g, "_");
  const change = (soul, key, value) => ({put:{[soul]:{_:{"#":soul, ">":{[key]:1}}, [key]:value}}});
  const link = (id, target = id) => change(items, id, {"#":items + "/" + target});
  const root = change("s3rch", "items", {"#":items});
  const bot = "stmt_p_" + "a".repeat(128) + "_" + "b".repeat(32);
  const visor = "stmt_p_" + "1".repeat(128) + "_" + "2".repeat(32);
  for (const id of [bot, visor]) {
    const soul = items + "/" + id;
    assert.ok(accepted([root, link(id), change(soul, "id", id), change(soul, "sig", "signed")]));
    assert.ok(!accepted(change(soul, "id", post.uri)));
    assert.ok(!accepted(change(soul, "body", {"#":items + "/" + seed})));
    assert.ok(!accepted(link(id, seed)));
    assert.ok(!accepted(link(seed, id)));
    assert.ok(!accepted(write(soul + "/nested")));
  }
  assert.ok(!accepted(link(bot, visor)));
  assert.ok(!accepted(link(bot.slice(1))));
  assert.ok(!accepted(link(seed)));
  assert.ok(!accepted(change(items, seed, null)));
  assert.ok(!accepted([link(bot), write(items + "/" + seed)]));
  assert.ok(!accepted(change("s3rch", "items", {"#":items, extra:true})));
});

test("bound Gun state timestamps and require one state per field before mesh dispatch", () => {
  const socket = new EventEmitter();
  socket.close = code => {socket.code = code;};
  const messages = [];
  gunWire(socket, admission(() => true)("visitor", socket)).on("message", data => messages.push(data));
  const soul = "s3rch/rooms/test/chat";
  const row = states => ({put:{[soul]:{_:{"#":soul, ">":states}, value:"ok"}}});
  const send = data => socket.emit("message", Buffer.from(JSON.stringify(data)), false);
  send(row({value:Date.now() + 0.5}));
  for (const states of [undefined, {}, {other:1}, {value:1, unused:1}, {value:-1}, {value:"1"}, {value:null}]) {
    send(row(states));
  }
  send([write(soul), row({value:Date.now() + 60000})]);
  socket.emit("message", Buffer.from(JSON.stringify(row({value:"overflow"})).replace('"overflow"', "1e400")), false);
  assert.equal(socket.code, 1008);
  assert.equal(messages.length, 1);
});

test("field budget covers all nodes and batched graphs", () => {
  const admit = admission(() => true)("visitor", new EventEmitter());
  const accepted = message => admit(Buffer.from(JSON.stringify(message)));
  function graph(soul, count) {
    const fields = Object.fromEntries(Array.from({length:count}, (_, i) => ["k" + i, 1]));
    return {[soul]:{_:{"#":soul, ">":fields}, ...fields}};
  }
  const first = graph("s3rch/rooms/one", 2048);
  const second = graph("s3rch/rooms/two", 1);
  assert.ok(accepted({put:first}));
  assert.ok(!accepted({put:{...first, ...second}}));
  assert.ok(!accepted([{put:first}, {put:second}]));
});
