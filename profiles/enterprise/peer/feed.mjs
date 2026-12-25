import {readFile, rename, writeFile} from "node:fs/promises";

// Fixed public AppView generator from the static client's public source list.
// The browser and incoming Gun graph cannot select an upstream or seed a snapshot.
const url = new URL("https://public.api.bsky.app/xrpc/app.bsky.feed.getFeed");
url.searchParams.set("feed", "at://did:plc:z72i7hdynmk6r22z27h6tvur/app.bsky.feed.generator/whats-hot");
url.searchParams.set("limit", "20");
export const empty = {items: [], seededAt: null, sourcesOk: 0, sourcesTried: 0, error: null};
const maxBytes = 2 * 1024 * 1024;

export async function restore(path) {
  try {
    const snapshot = JSON.parse(await readFile(path, "utf8"));
    if (!Array.isArray(snapshot.items) || snapshot.items.length > 20) throw Error("Invalid peer cache");
    return snapshot;
  } catch (error) {
    if (error.code === "ENOENT") return empty;
    throw error;
  }
}

function socialPost(post) {
  const id = post?.uri;
  const author = post?.author?.handle;
  const text = post?.record?.text;
  const ts = Math.floor(Date.parse(post?.record?.createdAt) / 1000);
  if (typeof id !== "string" || id.length > 512 || typeof author !== "string"
      || !/^[a-zA-Z0-9.-]{1,253}$/.test(author) || typeof text !== "string"
      || !text.trim() || !Number.isSafeInteger(ts) || ts <= 0) return;
  const parts = /^at:\/\/(did:[a-z]+:[a-zA-Z0-9.:%_-]+)\/app\.bsky\.feed\.post\/([a-zA-Z0-9_-]+)$/.exec(id);
  if (!parts || parts[1] !== post.author.did) return;
  return {id, source: "atproto", kind: "social", author, body: text.slice(0, 320), ts,
    permalink: "https://bsky.app/profile/" + encodeURIComponent(author) + "/post/" + parts[2],
    tags: ["atproto", "bsky", "social"], provenance: "atproto:" + url.href};
}

export async function pull(request = fetch) {
  const response = await request(url.href, {redirect: "error", signal: AbortSignal.timeout(12000)});
  if (!response.ok) {
    await response.body?.cancel();
    throw Error("Public feed unavailable");
  }
  const chunks = [];
  let size = 0;
  for await (const chunk of response.body) {
    size += chunk.length;
    if (size > maxBytes) throw Error("Public feed too large");
    chunks.push(chunk);
  }
  const {feed} = JSON.parse(Buffer.concat(chunks).toString("utf8"));
  if (!Array.isArray(feed) || feed.length > 20) throw Error("Invalid feed window");
  const posts = new Map();
  for (const row of feed) {
    const item = socialPost(row?.post);
    if (item) posts.set(item.id, item);
  }
  if (!posts.size) throw Error("No usable posts");
  return {items: [...posts.values()].sort((a, b) => b.ts - a.ts), seededAt: new Date().toISOString(),
    sourcesOk: 1, sourcesTried: 1, error: null};
}

export function publish(gun, current, previous = empty) {
  if (!current.seededAt) return;
  const root = gun.get("s3rch");
  const item = id => root.get("items").get(id.replace(/[.#$[\]]/g, "_"));
  const {items, seededAt, sourcesOk, sourcesTried} = current;
  const ids = new Set(items.map(post => post.id));
  for (const {id} of previous.items) {
    if (!ids.has(id)) item(id).put({id, unshared: 1, v: 1, ts: Math.floor(Date.now()/1000),
      body: null, source: null, kind: null, author: null, permalink: null, tags: null, provenance: null});
  }
  for (const post of items) item(post.id).put({...post, tags: post.tags.join(","), unshared: null, v: 1});
  root.get("meta").put({seededAt, sourcesOk, sourcesTried, error: ""});
}

export async function refresh(path, gun, previous, request) {
  const snapshot = await pull(request);
  await writeFile(path + ".tmp", JSON.stringify(snapshot), {mode: 0o600, flush: true});
  await rename(path + ".tmp", path);
  publish(gun, snapshot, previous);
  return snapshot;
}
