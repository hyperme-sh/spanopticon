import {visitor} from "./worker.mjs";
import {admission} from "./admission.mjs";
import {timingSafeEqual} from "node:crypto";
import {EventEmitter} from "node:events";
import {createServer} from "node:http";
import {WebSocketServer} from "ws";

const testOrigins = ["https://test.s3r.ch"];
const productionOrigins = ["https://s3r.ch", "https://www.s3r.ch"];

export function policy(env) {
  const test = env.S3RCH_TEST_ORIGIN_ID;
  const production = env.S3RCH_PEER_ORIGIN;
  if (!!production === !!test || !/^[!-~]{32,256}$/.test(test || production)) {
    throw Error("Configure exactly one s3r.ch origin credential");
  }
  const accepted = test ? testOrigins : productionOrigins;
  const header = test ? "x-azure-fdid" : "x-s3rch-peer-origin";
  const expected = Buffer.from(test || production);
  return (headers, upgrade) => {
    const actual = Buffer.from(headers[header] ?? "");
    return actual.length === expected.length && timingSafeEqual(actual, expected)
      && ((!upgrade && headers.origin === undefined) || accepted.includes(headers.origin));
  };
}

// ws 8 delivers even text frames as Buffer objects. Gun dispatches on the
// first character of a string, so expose only decoded text to its wire API.
export function gunWire(socket, admit) {
  const wire = new EventEmitter();
  wire.send = data => {
    if (socket.bufferedAmount > 4 * 1024 * 1024) return socket.terminate();
    socket.send(data);
  };
  socket.on("message", (data, binary) => {
    if (binary) return socket.close(1003);
    if (!admit(data)) return socket.close(1008);
    wire.emit("message", data.toString("utf8"));
  });
  socket.on("close", () => wire.emit("close"));
  socket.on("error", () => socket.terminate());
  return wire;
}

// Count only accepted Gun traffic as activity. Ping/pong control frames
// cannot keep an otherwise idle socket indefinitely.
export function socketPool(connect, clock = () => performance.now(), capacity = 256) {
  const active = new Map();
  function release(socket) {
    const entry = active.get(socket);
    if (active.delete(socket)) entry.lease.emit("close");
  }
  function sweep() {
    const now = clock();
    for (const [socket, entry] of active) {
      if (entry.expires > now) continue;
      release(socket);
      socket.destroy();
    }
  }
  function reserve(id, socket) {
    sweep();
    if (active.size >= capacity) return null;
    const lease = new EventEmitter();
    const admit = connect(id, lease);
    if (!admit) return null;
    const entry = {lease, expires:clock() + 120000};
    active.set(socket, entry);
    socket.once("close", () => release(socket));
    return data => {
      if (!active.has(socket) || !admit(data)) return false;
      entry.expires = clock() + 120000;
      return true;
    };
  }
  return {reserve, sweep};
}

export function createPeer(env, snapshot, hasSpace) {
  const pool = socketPool(admission(hasSpace));
  const allowed = policy(env);
  const server = createServer({headersTimeout: 10000, requestTimeout: 15000}, (req, res) => {
    res.setHeader("Cache-Control", "no-store");
    res.setHeader("X-Content-Type-Options", "nosniff");
    res.setHeader("Vary", "Origin");
    if (!["GET", "HEAD"].includes(req.method)) return res.writeHead(405).end();
    if (req.url === "/health/ready") return res.writeHead(200).end("ok");
    if (!allowed(req.headers, false)) return res.writeHead(403).end();
    const origin = [...testOrigins, ...productionOrigins].find(trusted => trusted === req.headers.origin);
    if (origin) res.setHeader("Access-Control-Allow-Origin", origin);
    res.setHeader("Content-Type", "application/json");
    switch (req.url.split("?")[0]) {
      case "/feed-cache/snapshot.json":
        return res.end(JSON.stringify(snapshot()));
      case "/api/health":
        return res.end(JSON.stringify({status:"ok", dependencies:{gun:{status:"ok"}}}));
      case "/gun":
        return res.writeHead(426, {Upgrade: "websocket"}).end();
      default:
        return res.writeHead(404).end();
    }
  });
  server.maxConnections = 512;
  const cleanup = setInterval(pool.sweep, 30000);
  cleanup.unref();
  server.once("close", () => clearInterval(cleanup));
  const sockets = new WebSocketServer({noServer: true, perMessageDeflate: false, maxPayload: 1024 * 1024});
  const mesh = new EventEmitter();
  server.on("upgrade", (req, socket, head) => {
    if (req.method !== "GET" || req.url.split("?")[0] !== "/gun" || !allowed(req.headers, true)) {
      return socket.end("HTTP/1.1 403 Forbidden\r\nConnection: close\r\n\r\n");
    }
    const id = visitor(req.headers, env.S3RCH_TEST_ORIGIN_ID || env.S3RCH_PEER_ORIGIN);
    if (!id) return socket.end("HTTP/1.1 403 Forbidden\r\nConnection: close\r\n\r\n");
    const admit = pool.reserve(id, socket);
    if (!admit) return socket.end("HTTP/1.1 429 Too Many Requests\r\nConnection: close\r\n\r\n");
    sockets.handleUpgrade(req, socket, head, wire => {
      // Gun records upgrade headers on its peer object. Never forward the
      // Worker credential, browser cookies or bearer headers to the mesh.
      mesh.emit("connection", gunWire(wire, admit), {headers: {origin: req.headers.origin}});
    });
  });
  return {server, mesh};
}
