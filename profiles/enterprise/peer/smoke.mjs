import {guardUpgrade} from "./worker.mjs";
// CI only. Each phase uses a new in-memory client and a fresh network connection.
import assert from "node:assert/strict";
import Gun from "gun/gun.js";
import WebSocket from "ws";

const root = "http://s3rch-peer:8080";
const headers = {origin: "https://test.s3r.ch", "x-azure-fdid": process.env.S3RCH_TEST_ORIGIN_ID};
const upstream = new Headers();
const request = new Request(root, {headers:{"cf-connecting-ip":"192.0.2.1"}});
assert.equal(await guardUpgrade(request, upstream, process.env.S3RCH_TEST_ORIGIN_ID,
  {limit:async () => ({success:true})}), null);
Object.assign(headers, Object.fromEntries(upstream));
const snapshot = await fetch(root + "/feed-cache/snapshot.json", {headers, signal: AbortSignal.timeout(5000)});
assert.equal(snapshot.status, 200);
assert.equal(snapshot.headers.get("access-control-allow-origin"), headers.origin);
assert.ok(Array.isArray((await snapshot.json()).items));

class Browser extends WebSocket {
  constructor(url) {
    super(url, {headers});
  }
}

const gun = Gun({WebSocket: Browser, peers: [], localStorage: false, radisk: false});
const connected = new Promise(resolve => gun._.on("hi", function (peer) {
  this.to.next(peer);
  resolve();
}));
let phase = "connect";
setTimeout(() => {
  console.error("Gun smoke timed out during " + phase);
  process.exit(1);
}, 25000);
gun.opt({peers: [root + "/gun"]});
gun._.on("out", {dam: "hi"});
await connected;
phase = process.argv[2];
const id = "stmt_p_" + "a".repeat(192) + "_" + "b".repeat(32);
const record = gun.get("s3rch").get("items").get(id);
if (process.argv[2] === "write") {
  await new Promise((resolve, reject) => record.put({id, value: "retained"}, ack => {
    if (ack.err) reject(Error("Peer rejected write"));
    else resolve();
  }));
} else {
  const retained = await new Promise(resolve => record.get("value").on(value => {
    if (value) resolve(value);
  }));
  assert.equal(retained, "retained");
}
process.exit(0);
