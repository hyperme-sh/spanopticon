import {timingSafeEqual} from "node:crypto";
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

export function createPeer(env, snapshot) {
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
  const sockets = new WebSocketServer({noServer: true, perMessageDeflate: false, maxPayload: 1024 * 1024});
  server.on("upgrade", (req, socket, head) => {
    if (req.method !== "GET" || req.url.split("?")[0] !== "/gun" || !allowed(req.headers, true)) {
      return socket.end("HTTP/1.1 403 Forbidden\r\nConnection: close\r\n\r\n");
    }
    if (sockets.clients.size >= 256) return socket.destroy();
    sockets.handleUpgrade(req, socket, head, wire => {
      // Gun records upgrade headers on its peer object. Never forward the
      // Worker credential, browser cookies or bearer headers to the mesh.
      sockets.emit("connection", wire, {headers: {origin: req.headers.origin}});
    });
  });
  return {server, sockets};
}
