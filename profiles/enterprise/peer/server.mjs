import Gun from "gun";
import {createPeer} from "./peer.mjs";
import {publish, refresh, restore} from "./feed.mjs";

const path = "/data/snapshot.json";
let snapshot = await restore(path);
const {server, sockets} = createPeer(process.env, () => snapshot);
const gun = Gun({
  file: "/data/radata", peers: [], multicast: false, axe: false, stats: false, faith: false,
  ws: {noServer: true, web: sockets}
});
publish(gun, snapshot);
server.listen(8080, "0.0.0.0");

async function seed() {
  try {
    snapshot = await refresh(path, gun, snapshot);
  } catch {
    console.warn("Public feed refresh failed. Retaining the previous snapshot.");
  } finally {
    setTimeout(seed, 2 * 60 * 60 * 1000);
  }
}
void seed();
