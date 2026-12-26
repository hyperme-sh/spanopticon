// TEST VM fixture harness only. No production transport or provider fallback.
import assert from "node:assert/strict";
import { randomUUID } from "node:crypto";

export async function staticParity({ sandbox, owner, other, deliver, room, accounts, captures }) {
  assert.equal(sandbox, "test-vm-synthetic");
  const rooms = "/api/v1/events/room-webhooks/";
  const social = "/api/v1/events/social/";
  const paid = "/api/v1/payments/v0/";
  const { subscription } = await owner(rooms + "subscribe", { room });
  try {
    const id = randomUUID();
    await deliver({ subscription, room, id });
    await deliver({ subscription, room, id });
    const inbox = { subscription, room, after: 0 };
    const { events } = await owner(rooms + "inbox", inbox);
    assert.equal(events.filter(event => event.eventId === id).length, 1);
    await assert.rejects(other(rooms + "inbox", inbox), error => [403, 404].includes(error.status));
  } finally {
    await owner(rooms + "remove", { subscription, room });
  }
  for (const destination of ["farcaster", "atproto", "nostr"]) {
    const binding = { destination, account: accounts[destination], grant: randomUUID() };
    const post = { ...binding, text: randomUUID() };
    await owner(social + "consent", { ...binding, expires: Math.floor(Date.now()/1000)+300 });
    try {
      await assert.rejects(other(social + "post", post), { status: 403 });
      await owner(social + "post", post);
    } finally {
      await owner(social + "revoke", binding);
    }
    await assert.rejects(owner(social + "post", post), { status: 403 });
    assert.equal(await captures(destination, post.text), 1);
  }
  const resource = "fixture:" + randomUUID();
  const { intent } = await owner(paid + "intent", { resource });
  const receipt = { resource, intent };
  await assert.rejects(other(paid + "receipt", receipt), { status: 403 });
  const entitlement = await owner(paid + "receipt", receipt);
  assert.equal(entitlement.sandbox, true);
  assert.equal(entitlement.resource, resource);
  assert.deepEqual(await owner(paid + "receipt", receipt), entitlement);
}
