import Gun from "gun";
import "gun/sea.js";
import {boundedStore} from "./admission.mjs";
import {createPeer} from "./peer.mjs";
import {publish, refresh, restore} from "./feed.mjs";

const path = "/data/snapshot.json";
let snapshot = await restore(path);
const store = boundedStore("/data/radata");
const {server, mesh} = createPeer(process.env, () => snapshot, store.hasSpace);
const gun = Gun({
  file: "/data/radata", store, rfs: false, peers: [], multicast: false, axe: false, stats: false, faith: false,
  ws: {noServer: true, web: mesh}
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
