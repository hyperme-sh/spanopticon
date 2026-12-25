import {lstatSync, mkdirSync, readFile, readdirSync, renameSync, rmSync, writeFileSync} from "node:fs";
import {join} from "node:path";

const MiB = 1024 * 1024;
const collections = new Set(["items", "rooms", "users", "granted", "acl", "meta", "media"]);

function allowedSoul(name) {
  if (typeof name !== "string") return false;
  const [root, collection] = name.split("/", 2);
  if (root === "s3rch") return name === root || collections.has(collection);
  // SEA verifies signatures in the user's own graph.
  return /^~[\w-]{43}\.[\w-]{43}$/.test(root);
}

function record(value) {
  return value !== null && typeof value === "object" && !Array.isArray(value);
}

function allowedGraph(graph) {
  if (!record(graph)) return false;
  const nodes = Object.entries(graph);
  if (!nodes.length || nodes.length > 512) return false;
  for (const [soul, node] of nodes) {
    if (!allowedSoul(soul) || node?._?.["#"] !== soul) return false;
    for (const [key, value] of Object.entries(node)) {
      if (key === "_") continue;
      if (soul === "s3rch" && !collections.has(key)) return false;
      if (record(value) && !allowedSoul(value["#"])) return false;
    }
  }
  return true;
}

export function rateLimit(maxBytes, maxFrames, clock = () => performance.now()) {
  let end = 0, bytes = 0, frames = 0;
  return size => {
    const now = clock();
    if (now >= end) {
      end = now + 10000;
      bytes = frames = 0;
    }
    if (frames >= maxFrames || bytes + size > maxBytes) return false;
    frames++;
    bytes += size;
    return true;
  };
}

export function admission(hasSpace, clock = () => performance.now(), capacity = 4096) {
  const tenant = rateLimit(32 * MiB, 8192, clock);
  const clients = new Map();
  return (id, socket) => {
    if (!id) return null;
    if (clients.size >= capacity && !clients.has(id)) {
      const now = clock();
      for (const [key, entry] of clients) {
        if (!entry.active && now >= entry.expires) clients.delete(key);
      }
      if (clients.size >= capacity) return null;
    }
    const client = clients.get(id) ?? {active:0, limit:rateLimit(8 * MiB, 2048, clock)};
    if (client.active >= 8) return null;
    clients.set(id, client);
    client.active++;
    socket.once("close", () => {
      client.active--;
      client.expires = clock() + 10000;
    });
    const connection = rateLimit(4 * MiB, 1024, clock);
    return data => {
      if (!connection(data.length) || !client.limit(data.length) || !tenant(data.length)) return false;
      let frame;
      try {
        frame = JSON.parse(data.toString("utf8"));
      } catch {
        return false;
      }
      const messages = Array.isArray(frame) ? frame : [frame];
      if (messages.length > 512) return false;
      return messages.every(message => record(message) &&
        (!Object.hasOwn(message, "put") || (hasSpace(data.length) && allowedGraph(message.put))));
    };
  };
}

// A single writer serializes replacement and accounting. Charge both the old
// and staged files until rename, including block rounding and inode overhead.
export function boundedStore(directory, limit = 512 * MiB) {
  const staging = ".peer-staging";
  const temporary = join(directory, staging);
  function path(file) {
    if (!file || [".", "..", staging].includes(file) || /[/\\\0]/.test(file)) {
      throw Error("Invalid Radisk file");
    }
    return join(directory, file);
  }
  const charge = bytes => 4096 * (1 + Math.ceil(bytes / 4096));
  const sizes = new Map();
  let used = 0;
  mkdirSync(directory, {recursive:true});
  rmSync(temporary, {force:true});
  for (const file of readdirSync(directory)) {
    const stat = lstatSync(path(file));
    if (!stat.isFile()) throw Error("Invalid Radisk entry");
    sizes.set(file, charge(stat.size));
    used += charge(stat.size);
  }
  function hasSpace(bytes) {
    return used + charge(bytes) <= limit && sizes.size < 8192;
  }
  return {
    hasSpace,
    put(file, data, callback) {
      try {
        const target = path(file);
        const bytes = Buffer.byteLength(data);
        if (!hasSpace(bytes)) throw Error("Peer storage quota exceeded");
        writeFileSync(temporary, data, {flag:"wx", mode:0o600});
        renameSync(temporary, target);
        used += charge(bytes) - (sizes.get(file) ?? 0);
        sizes.set(file, charge(bytes));
      } catch (error) {
        // A partial write or failed rename must not block the next wx open.
        try {
          rmSync(temporary, {force:true});
        } catch (cleanupError) {
          return setImmediate(callback, new AggregateError([error, cleanupError], "Radisk staging cleanup failed"));
        }
        return setImmediate(callback, error);
      }
      setImmediate(callback, null, true);
    },
    get(file, callback) {
      if (!sizes.has(file)) return setImmediate(callback);
      readFile(path(file), callback);
    },
    list(callback) {
      for (const file of sizes.keys()) callback(file);
      callback();
    }
  };
}
