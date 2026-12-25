// Imported by the Cloudflare Worker with nodejs_compat enabled.
import {createHmac, timingSafeEqual} from "node:crypto";
import {isIP} from "node:net";

const header = "x-s3rch-peer-visitor";

function mac(secret, value) {
  return createHmac("sha256", secret).update(value).digest("hex");
}

// Only the edge reads Cloudflare's managed address. Neither X-Forwarded-For
// nor a browser-supplied visitor label participates in admission.
export async function guardUpgrade(request, outgoing, secret, limiter) {
  outgoing.delete(header);
  const address = request.headers.get("CF-Connecting-IP");
  if (!address || !isIP(address)) return new Response(null, {status:403});
  const id = mac(secret, "gun-client:" + address);
  const {success} = await limiter.limit({key:id});
  if (success !== true) return new Response(null, {status:429});
  const proof = id + "." + Date.now();
  outgoing.set(header, proof + "." + mac(secret, "gun-upgrade:" + proof));
  return null;
}

export function visitor(headers, secret) {
  const value = headers[header];
  if (!/^[a-f0-9]{64}\.\d{13}\.[a-f0-9]{64}$/.test(value)) return null;
  const [id, timestamp, signature] = value.split(".");
  if (Math.abs(Date.now() - Number(timestamp)) > 60000) return null;
  const expected = mac(secret, "gun-upgrade:" + id + "." + timestamp);
  return timingSafeEqual(Buffer.from(signature), Buffer.from(expected)) ? id : null;
}

export async function route(request, env, forward = fetch) {
  const url = new URL(request.url);
  const routes = new Map([
    ["/gun", "/gun"],
    ["/feed-cache/snapshot.json", "/feed-cache/snapshot.json"],
    ["/_peer/api/health", "/api/health"]
  ]);
  const path = routes.get(url.pathname);
  if (!path || !["GET", "HEAD"].includes(request.method)) return new Response(null, {status:404});
  const upgrade = request.headers.get("upgrade")?.toLowerCase() === "websocket";
  if (upgrade && path !== "/gun") return new Response(null, {status:400});
  const target = new URL(env.PEER_ORIGIN_URL);
  if (target.protocol !== "https:" || target.origin !== env.PEER_ORIGIN_URL) {
    return new Response(null, {status:503});
  }
  target.pathname = path;
  const headers = new Headers();
  const test = env.S3RCH_TEST_ORIGIN_ID;
  const secret = test || env.S3RCH_PEER_ORIGIN;
  if (!!test === !!env.S3RCH_PEER_ORIGIN) return new Response(null, {status:503});
  headers.set(test ? "x-azure-fdid" : "x-s3rch-peer-origin", secret);
  if (request.headers.has("origin")) headers.set("origin", request.headers.get("origin"));
  if (upgrade) {
    const denied = await guardUpgrade(request, headers, secret, env.PEER_UPGRADES);
    if (denied) return denied;
    headers.set("upgrade", "websocket");
  }
  return forward(target.href, {method:request.method, headers, redirect:"manual"});
}

export default {fetch:(request, env) => route(request, env)};
