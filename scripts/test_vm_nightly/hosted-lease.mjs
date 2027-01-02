import { setTimeout as sleep } from "node:timers/promises";

function requireResult(value) {
  if (!value) throw Error("Lease journey contract mismatch");
}

export function admit(catalog, hosts, target) {
  const entry = catalog.find(row => row.id === target.model);
  const host = hosts.find(row => row.device_id === target.hostId);
  requireResult(entry?.certified === true && host?.online === true &&
    host.certified === true && ["selling", "n/a"].includes(host.sell_state) &&
    host.certified_catalog_ids.includes(entry.id));
  return { model: entry.id, hostId: host.device_id, admitted: true, enrolled: true };
}

export function checkQuote(quote, offer) {
  requireResult(offer.status === "offered" && offer.billing_record_id &&
    offer.billing_record_id === quote.billing_record_id && quote.currency === "usd" &&
    /^pk_test_[A-Za-z0-9]+$/.test(quote.publishable_key) &&
    /^pi_[A-Za-z0-9]+$/.test(quote.payment_intent_id) &&
    quote.client_secret?.startsWith(quote.payment_intent_id + "_secret_") &&
    Number.isSafeInteger(quote.amount_cents) && quote.amount_cents > 0 &&
    quote.amount_cents === offer.gross_cents && Number.isSafeInteger(quote.tax_cents) &&
    Number.isSafeInteger(quote.platform_fee_cents) && quote.platform_fee_cents >= 0 &&
    quote.tax_cents >= 0 && Number.isSafeInteger(quote.total_cents) &&
    quote.total_cents === offer.gross_cents + quote.platform_fee_cents + quote.tax_cents);
  return quote.total_cents;
}

async function submit(page, button, url) {
  const [response] = await Promise.all([
    page.waitForResponse(r => r.url() === url && r.request().method() === "POST"),
    page.getByRole("button", { name: button, exact: true }).click(),
  ]);
  requireResult(response.ok());
  return response.json();
}

export async function selectModelHost(page, config, model) {
  const { portal, plane, payment } = config;
  requireResult(portal === "https://portal.test.hyperme.sh" &&
    [plane, payment].every(origin => /^https:\/\/[a-z0-9-]+\.test\.hyperme\.sh$/.test(origin)) &&
    /^[a-f0-9-]{36}$/.test(model.hostId) && /^[a-zA-Z0-9_-][a-zA-Z0-9._-]*$/.test(model.model));
  const path = portal + "/dashboard/hypermesh/renter/checkout/" + model.model;
  await page.goto(path);
  requireResult(page.url().split("?")[0].replace(/\/$/, "") === path);
  const review = page.getByRole("button", { name: "Review USD lease", exact: true });
  const hardware = page.getByText("USD checkout is currently available for hardware reservations.");
  const quota = page.getByRole("button", { name: "Reserve lease", exact: true });
  await review.or(hardware).or(quota).first().waitFor();
  requireResult(await review.isVisible() && !await hardware.isVisible() && !await quota.isVisible());
  const host = page.locator('tr[data-certified-match="true"] input[name="hm-renter-host"][value="' +
    model.hostId + '"]');
  await host.check();
  requireResult(await host.isChecked());
}

export async function trackModelOffer(offer, model, track) {
  requireResult(offer.id && offer.device_id === model.hostId && offer.catalog_id === model.model);
  // Keep the run-owned cleanup handle even if the payment terms are wrong.
  await track(offer);
  requireResult(offer.kind === "p2_loaded_model" && offer.self_use === false &&
    offer.reserved_hours === 1 && offer.billing_record_id && offer.status === "offered" &&
    offer.payment_currency === "usd" && offer.payment_status === "pending");
}

export async function checkout(page, config, model, track) {
  const { plane, payment, address } = config;
  const offer = await submit(page, "Review USD lease", plane + "/api/v1/hypermesh/leases");
  await trackModelOffer(offer, model, track);
  const panel = page.getByRole("region", { name: "Lease payment", exact: true });
  for (const name of ["line1", "city", "state", "postal_code"]) {
    await panel.locator('input[name="' + name + '"]').fill(address[name]);
  }
  const quote = await submit(page, "Review payment", payment +
    "/api/v1/payments/usd/lease-payments/" + encodeURIComponent(offer.billing_record_id) + "/card-payment");
  const expectedMinor = checkQuote(quote, offer);
  const frame = panel.frameLocator('iframe[src^="https://js.stripe.com/"]');
  await frame.locator('input[name="cardnumber"]').fill("4242424242424242");
  await frame.locator('input[name="exp-date"]').fill("1235");
  await frame.locator('input[name="cvc"]').fill("123");
  await panel.getByRole("button", {
    name: "Pay USD " + (expectedMinor / 100).toFixed(2), exact: true,
  }).click();
  await panel.getByRole("status").filter({ hasText: /^Paid$/ }).waitFor();
  return { ...model, id: offer.id, paymentIntent: quote.payment_intent_id,
    billingId: offer.billing_record_id, renterId: offer.renter_user_id, tenantId: offer.tenant_id,
    currency: quote.currency, expectedMinor };
}

export async function waitForLease(read, lease, status, attempts, delay = sleep) {
  for (let i = 0; i < attempts; ++i) {
    const row = await read(lease.id);
    requireResult(row.id === lease.id && row.catalog_id === lease.model &&
      row.device_id === lease.hostId && !["failed", "refunded", "cancelled"].includes(row.status));
    if (row.status === status) return true;
    if (i + 1 < attempts) await delay(10000);
  }
  return false;
}

export async function gatewayResponse(request, lease) {
  const listing = await request("GET", "/v1/models");
  requireResult(listing.data.some(item => item.id === lease.model));
  const reply = await request("POST", "/v1/chat/completions", {
    model: lease.model, messages: [{ role: "user", content: "What is two plus two?" }],
    max_tokens: 32, stream: false,
  });
  const message = reply.choices?.[0]?.message;
  requireResult(reply.object === "chat.completion" && reply.model === lease.model &&
    typeof reply.id === "string" && reply.id.trim() && message?.role === "assistant" &&
    typeof message.content === "string" && message.content.trim());
  const usage = reply.usage;
  requireResult(Number.isSafeInteger(usage.prompt_tokens) && usage.prompt_tokens > 0 &&
    Number.isSafeInteger(usage.completion_tokens) && usage.completion_tokens > 0 &&
    usage.total_tokens === usage.prompt_tokens + usage.completion_tokens);
  return { requestId: reply.id, model: reply.model, text: message.content,
    units: usage.total_tokens };
}

// The owner keeps run-scoped cleanup handles, including interrupted checkouts.
export function leaseRun(owner, session = owner) {
  const path = "/api/v1/hypermesh/";
  const read = id => session.plane("GET", path + "leases/" + encodeURIComponent(id));
  return {
    async signInFreshRenter() {
      const actor = await owner.createFreshRenter();
      if (actor.signupComplete === true) {
        requireResult(owner.config.portal === testPortal &&
          new URL(owner.page.url()).origin === testPortal);
      } else {
        await portalLogin(owner.page, owner.config.portal, actor);
      }
      return session.verifyRenterSession(actor);
    },
    async findModel(renter, target = owner.config.target) {
      const catalog = await session.plane("GET", path + "catalog");
      const hosts = await session.plane("GET", path + "renter/hosts?catalog_id=" +
        encodeURIComponent(target.model));
      requireResult(await owner.enrolledLabHost(renter, target.hostId) === true);
      const entry = admit(catalog, hosts, target);
      if (target.revisionId) {
        const revision = await owner.catalogRevision(entry);
        requireResult(revision === target.revisionId);
        entry.revisionId = revision;
      }
      return entry;
    },
    selectModelHost: model => selectModelHost(owner.page, owner.config, model),
    confirmPaymentIntent: (_, model) => checkout(owner.page, owner.config, model,
      offer => owner.trackOffer(offer)),
    active: lease => waitForLease(read, lease, "active", 30),
    infer: lease => gatewayResponse((...args) => owner.gateway(...args), lease),
    async end(lease) {
      // A renter cannot close a paid reservation early. Wait out its window.
      for (let i = 0; i < 390; ++i) {
        const row = await read(lease.id);
        requireResult(row.id === lease.id && row.device_id === lease.hostId &&
          row.catalog_id === lease.model && row.reserved_hours === 1);
        if (row.status === "ended") return true;
        requireResult(row.status === "active" && Number.isFinite(Date.parse(row.activated_at)));
        if (Date.now() >= Date.parse(row.activated_at) + 3600000) {
          await session.plane("POST", path + "leases/" + encodeURIComponent(lease.id) + "/complete");
          return waitForLease(read, lease, "ended", 12);
        }
        await sleep(10000);
      }
      return false;
    },
    currentCertification: entry => owner.currentCertification(entry),
    gatewayAdmission: lease => owner.gatewayAdmission(lease),
    hostExecution: (leaseId, requestId) => owner.hostExecution(leaseId, requestId),
    async records(lease, response) {
      const row = await session.plane("GET", path + "leases/" + encodeURIComponent(lease.id) + "/payment");
      requireResult(lease.billingId && lease.renterId && lease.tenantId &&
        row.billing_record_id === lease.billingId && row.renter_user_id === lease.renterId &&
        row.tenant_id === lease.tenantId && row.id === lease.id && row.device_id === lease.hostId &&
        row.catalog_id === lease.model && row.kind === "p2_loaded_model" && row.self_use === false &&
        row.reserved_hours === 1 && row.status === "ended" && row.payment_currency === "usd" &&
        row.payment_status === "paid");
      return owner.records(lease, response);
    },
    cleanupLease: () => owner.cleanupLease(),
    cleanupRenter: () => session.cleanupRenter(),
  };
}

const issuer = "https://auth.test.hyperme.sh/realms/controlplane";
const testPortal = "https://portal.test.hyperme.sh";

export function portalAuthorization(url) {
  const query = url.searchParams;
  return url.origin + url.pathname === issuer + "/protocol/openid-connect/auth" &&
    query.get("client_id") === "controlplane-frontend" &&
    query.get("redirect_uri") === testPortal + "/api/auth/callback/keycloak" &&
    query.get("response_type") === "code" && query.get("code_challenge_method") === "S256" &&
    Boolean(query.get("code_challenge"));
}

async function portalLogin(page, portal, actor) {
  requireResult(portal === testPortal && actor.username && actor.password);
  await page.goto(portal + "/login?callbackUrl=%2Fdashboard", { waitUntil: "domcontentloaded" });
  await page.waitForURL(portalAuthorization);
  const form = page.locator("#kc-form-login");
  const [method, url] = await form.evaluate(node => [node.method, node.action]);
  const action = new URL(url);
  requireResult(method === "post" && action.origin + action.pathname === issuer +
    "/login-actions/authenticate" && portalAuthorization(new URL(page.url())));
  await form.locator("#username").fill(actor.username);
  await form.locator("#password").fill(actor.password);
  await Promise.all([
    page.waitForURL(url => url.origin + url.pathname === portal + "/dashboard/hypermesh"),
    form.locator("#kc-login").click(),
  ]);
}
