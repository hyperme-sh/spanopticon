import test from "node:test";
import assert from "node:assert/strict";
import { renterSession } from "./renter-session.mjs";

const edge = "https://api.test.hyperme.sh";
const portal = "https://portal.test.hyperme.sh";
const actor = { accountSubject: "buyer", tenantId: "lab" };
const path = "/api/v1/hypermesh/catalog";

function fixture() {
  const state = { now: 0, subject: "buyer", calls: [], switches: 0, disposed: 0 };
  function response(body) {
    return { ok: () => true, status: () => 200, json: () => body,
      dispose() { state.disposed++; } };
  }
  const request = {
    get(url, options) {
      assert.equal(url, portal + "/api/auth/session");
      assert.equal(options.maxRedirects, 0);
      return response({ accountSubject: state.subject, accessToken: "source" });
    },
    post(url, options) {
      assert.equal(url, edge + "/auth/switch-tenant");
      assert.equal(options.maxRedirects, 0);
      assert.equal(options.headers.Authorization, "Bearer source");
      assert.equal(options.headers["X-Tenant-ID"], "lab");
      assert.deepEqual(options.data, { tenant_id: "lab" });
      return response({ access_token: "scope" + ++state.switches, expires_in: 90 });
    },
    fetch(url, options) {
      assert.equal(url, edge + path);
      assert.equal(options.maxRedirects, 0);
      assert.equal(options.headers["X-Tenant-ID"], "lab");
      state.calls.push(options.headers.Authorization);
      return response([]);
    },
  };
  state.session = renterSession({ config: { plane: edge, portal },
    page: { context: () => ({ request }) },
    cleanupRenter() { state.cleaned = true; },
  }, () => state.now);
  return state;
}

test("one renter session renews during the lease and clears on retirement", async () => {
  const state = fixture();
  const session = state.session;
  await assert.rejects(session.plane("GET", path));
  assert.deepEqual(await session.verifyRenterSession(actor), actor);
  await session.plane("GET", path);
  state.now = 60000;
  await session.plane("GET", path);
  assert.deepEqual(state.calls, ["Bearer scope1", "Bearer scope2"]);
  assert.equal(state.disposed, 6);
  await session.cleanupRenter();
  assert.equal(state.cleaned, true);
  await assert.rejects(session.plane("GET", path));
});

test("a mismatched Portal subject cannot acquire or renew the renter session", async () => {
  const state = fixture();
  await assert.rejects(state.session.verifyRenterSession({ ...actor, accountSubject: "other" }));
  assert.equal(state.switches, 0);
  const fresh = fixture();
  await fresh.session.verifyRenterSession(actor);
  await assert.rejects(fresh.session.plane("GET", "//example.org" + path));
  fresh.subject = "other";
  fresh.now = 61000;
  await assert.rejects(fresh.session.plane("GET", path));
  assert.equal(fresh.switches, 1);
  assert.deepEqual(fresh.calls, []);
});
