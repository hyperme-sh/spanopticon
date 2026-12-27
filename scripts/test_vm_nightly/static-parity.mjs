// Invoked only by the Infra TEST browser job with disposable SEA actors.
// Only the public fixture principal and subscription identifier cross the
// restricted parent pipe. Browser authorization never leaves its context.
import { createHash, randomUUID } from "node:crypto";
import { createInterface } from "node:readline";
import { pathToFileURL } from "node:url";
import { installTestWallet } from "./siwe-test-wallet.mjs";
import { firstEnrollment } from "./sea-first-login.mjs";

const site = "https://test.s3r.ch/forum";
const api = "https://api.test.hyperme.sh/api/v1/";
const issuer = "https://auth.test.hyperme.sh/realms/controlplane";

export function authorization(url) {
  const params = url.searchParams;
  return url.origin + url.pathname === issuer + "/protocol/openid-connect/auth" &&
    params.get("client_id") === "s3rch-web" && params.get("redirect_uri") === site &&
    params.get("response_type") === "code" && params.get("code_challenge_method") === "S256" &&
    ["nonce", "state", "code_challenge"].every(key => Boolean(params.get(key)));
}

function requireOk(condition) {
  if (!condition) throw Error("TEST contract refused");
}

const click = (page, name) => page.getByRole("button", { name, exact: true }).click();

const oracle = "oracles/v0/attest";
const sampleDigest = "sha256:" + createHash("sha256").update("s3rch-test-sample").digest("hex");

export function verifyObservation(value) {
  requireOk(value?.ok === true && value.kind === "public_attestation" &&
    value.subject === "s3rch-test-sample" && value.upstream === "mock" &&
    value.status === "observed" && value.digest === sampleDigest &&
    typeof value.observedAt === "string" && Number.isFinite(Date.parse(value.observedAt)));
}

const operations = new Set([
  oracle,
  "events/room-webhooks/subscribe", "events/room-webhooks/list", "events/room-webhooks/inbox",
  "events/room-webhooks/remove", "events/social/account", "events/social/consent",
  "events/social/post", "events/social/revoke", "payments/v0/intent", "payments/v0/receipt",
]);

export function progress(response) {
  const url = response.url();
  if (!url.startsWith(api) || !operations.has(url.slice(api.length)) ||
      response.request().method() !== "POST") return;
  console.error("TEST", url.slice(api.length), response.status());
}

async function issuerPage(browser, wallet = false) {
  console.error("TEST opening forum");
  const context = await browser.newContext({ serviceWorkers: "block" });
  const page = await context.newPage();
  const signed = wallet ? await installTestWallet(page) : undefined;
  page.on("response", progress);
  page.setDefaultTimeout(25000);
  requireOk((await page.goto(site, { waitUntil: "domcontentloaded" })).ok() && page.url() === site);
  await click(page, "Sign in with your account");
  await page.waitForURL(authorization);
  console.error("TEST issuer login");
  const form = page.locator("#kc-form-login");
  const action = new URL(await form.getAttribute("action"), page.url());
  requireOk(action.href.startsWith(issuer + "/login-actions/authenticate?") &&
    authorization(new URL(page.url())));
  return { page, form, signed };
}

async function signIn(browser, actor) {
  const { page, form } = await issuerPage(browser);
  await form.locator("#username").fill(actor.username);
  await form.locator("#password").fill(actor.password);
  const [principal] = await Promise.all([
    firstEnrollment(page), form.locator("#kc-login").click(),
  ]);
  console.error("TEST enrolled");
  const signedIn = page.getByRole("heading", { name: "Your session", exact: true });
  await signedIn.waitFor();
  // The first token predates enrollment. Use the same browser's issuer SSO
  // for a fresh PKCE exchange after the mapping exists.
  console.error("TEST renewing session");
  await page.reload({ waitUntil: "domcontentloaded" });
  await click(page, "Sign in with your account");
  await signedIn.waitFor();
  requireOk(page.url() === site);
  console.error("TEST opening room controls");
  await page.getByText("Room updates and TEST fixtures", { exact: true }).click();
  return { page, principal };
}

async function operation(page, label, path, status = 200) {
  console.error("TEST requesting", path);
  const [response] = await Promise.all([
    page.waitForResponse(r => r.url() === api + path && r.request().method() === "POST"),
    click(page, label),
  ]);
  requireOk(response.status() === status);
  if (status === 200) return response.json();
}

async function observeSample(page) {
  verifyObservation(await operation(page, "Check sample attestation", oracle));
  await page.getByText("Sample attestation observed.", { exact: true }).waitFor();
}

async function walletParity(browser) {
  const { page, signed } = await issuerPage(browser, true);
  console.error("TEST issuer SIWE");
  const [principal] = await Promise.all([
    firstEnrollment(page), click(page, "Sign in with Ethereum"),
  ]);
  await page.getByRole("heading", { name: "Your session", exact: true }).waitFor();
  requireOk(signed() && principal && page.url() === site);
  // The initial token has no SEA mapping. The app only adopts a refreshed
  // access token after verifying both principal and currentKey match enrollment.
  // Oracles requires the mapped session and rejects the original token.
  await page.getByText("Room updates and TEST fixtures", { exact: true }).click();
  await observeSample(page);
  console.error("TEST SIWE enrolled and mapped");
}

export async function staticParity(browser, actors, fixture) {
  requireOk(actors.length === 2 && actors[0].username !== actors[1].username);
  const owner = await signIn(browser, actors[0]);
  const other = await signIn(browser, actors[1]);
  requireOk(owner.principal && other.principal && owner.principal !== other.principal);
  const page = owner.page;
  const rooms = "events/room-webhooks/";
  const social = "events/social/";
  await fixture({ operation: "member", principal: owner.principal });
  const { subscription } = await operation(page, "Subscribe", rooms + "subscribe");
  try {
    await operation(other.page, "Subscribe", rooms + "subscribe", 403);
    const id = randomUUID();
    await fixture({ operation: "duplicate", subscription, id, principal: owner.principal });
    const { events } = await operation(page, "Check updates", rooms + "inbox");
    requireOk(events.filter(row => row.eventId === id).length === 1);
  } finally {
    await operation(page, "Unsubscribe", rooms + "remove");
  }
  for (const [destination, name] of [["farcaster", "Farcaster"], ["atproto", "Bluesky (AT Protocol)"], ["nostr", "Nostr"]]) {
    await page.getByLabel("Destination").selectOption(destination);
    await page.getByLabel("Sample social post").fill("Synthetic TEST sample " + randomUUID());
    const binding = await operation(page, "Allow " + name + " simulation", social + "consent");
    requireOk(binding.grant);
    try {
      const captured = await operation(page, "Capture sample", social + "post");
      requireOk(captured.captured === true);
    } finally {
      const revoked = await operation(page, "Revoke permission", social + "revoke");
      requireOk(revoked.ok === true);
    }
    await page.getByRole("button", { name: "Capture sample" }).waitFor({ state: "hidden" });
  }
  await observeSample(page);
  const access = await operation(page, "Simulate access without payment", "payments/v0/receipt");
  requireOk(access.sandbox === true && access.resource.startsWith("fixture:") && access.expires * 1000 > Date.now());
  await walletParity(browser);
}

async function main() {
  const lines = createInterface({ input: process.stdin });
  const input = lines[Symbol.asyncIterator]();
  const actors = JSON.parse((await input.next()).value);
  const { chromium } = await import("playwright-core");
  const browser = await chromium.launch({ headless: true });
  try {
    await staticParity(browser, actors, async command => {
      process.stdout.write(JSON.stringify(command) + "\n");
      requireOk((await input.next()).value === "ok");
    });
    process.stdout.write("passed\n");
  } finally {
    lines.close();
    await browser.close();
  }
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  main().catch(() => { console.error("Static TEST fixture check failed"); process.exit(1); });
}
