import { deepStrictEqual } from "node:assert/strict";
import { createHash, generateKeyPairSync, randomUUID } from "node:crypto";
import { readFileSync } from "node:fs";
import { pathToFileURL } from "node:url";
import { firstEnrollment } from "./sea-first-login.mjs";

const site = "https://test.s3r.ch";
const path = "/feed/squad";
const issuer = "https://auth.test.hyperme.sh/realms/controlplane";

const tokenUrl = issuer + "/protocol/openid-connect/token";

export function validAuthorization(url) {
  const p = url.searchParams;
  return url.origin + url.pathname === issuer + "/protocol/openid-connect/auth" &&
    p.get("client_id") === "s3rch-web" && p.get("redirect_uri") === site + path &&
    p.get("response_type") === "code" && p.get("code_challenge_method") === "S256" &&
    ["code_challenge", "state", "nonce"].every(key => Boolean(p.get(key)));
}

export function enrollmentProgress(page) {
  const sea = "https://api.test.hyperme.sh/auth/sea/";
  const names = new Map([[tokenUrl, "token"], [sea + "challenge", "challenge"], [sea + "complete", "complete"]]);
  const statuses = new Map();
  let exchanges = 0;
  function record(request, status) {
    const name = names.get(request.url());
    if (name === "token" && request.method() === "POST" && status === "pending") exchanges++;
    if (name && request.method() === "POST") statuses.set(name, status);
  }
  page.on("request", request => record(request, "pending"));
  page.on("requestfailed", request => record(request, "failed"));
  page.on("response", response => record(response.request(), response.status()));
  return () => Array.from(names.values(), name => name + "=" + (statuses.get(name) ?? "unseen")).join(" ") +
    (exchanges > 1 ? " repeat-token-exchange" : "");
}

async function revision(context) {
  const response = await context.request.get(site + "/version.json", {
    headers: { "Cache-Control": "no-cache" }, maxRedirects: 0, timeout: 10000,
  });
  const { revision } = await response.json();
  if (response.status() !== 200 || typeof revision !== "string" || !/^[a-f0-9]{40}$/.test(revision)) {
    throw Error();
  }
  return revision;
}

const collection = "https://api.test.hyperme.sh/api/v1/acl/sociacl/statements/";

export function assertOwnerReadback(owner, creation, read, result) {
  const { forum, rows } = creation;
  const { fence, snapshot } = result;
  if (!owner || !forum || rows.length !== 2 || rows[0].kind !== "owner-rotate" ||
      rows[0].record.seq !== 1 || rows[0].record.principal !== owner ||
      rows[1].kind !== "object" || rows[1].soul !== forum ||
      rows[1].record.owner !== owner || rows[1].record.object !== forum ||
      !Number.isSafeInteger(read.evaluatedAt) || snapshot.completeThrough !== read.evaluatedAt ||
      !/^[a-f0-9]{64}$/.test(fence)) throw Error();
  const accounts = snapshot.history.accounts.filter(a => a.principal === owner);
  const objects = snapshot.rows.filter(r => r.kind === "object" && r.soul === forum);
  if (accounts.length !== 1 || objects.length !== 1 ||
      accounts[0].rotations.length !== 1) throw Error();
  deepStrictEqual(accounts[0].rotations[0], rows[0].record);
  deepStrictEqual(objects[0], rows[1]);
}

// Never log arbitrary error text, headers, credentials or request bodies.
export function refusalStage(detail) {
  switch (detail) {
    case "token tenant required": return "plane-token-tenant";
    case "X-Tenant-ID must match token tenant": return "tenant-mismatch";
    case "Invalid or conflicting token tenant": return "edge-binding";
    case "Browser authority refused": return "acl-browser";
    case "Statement scope required": return "acl-scope";
    case "Invalid TEST squad grant": return "acl-test-grant";
    case "No browser forum binding": return "acl-forum";
    case "Statement source refused": return "acl-binding";
    case "No statement source binding": return "acl-source";
    case "Statement source rejected": return "acl-admission";
    case "Squad browser authority refused": return "plane-browser";
    case "Active unbanned Squad membership required": return "plane-test-membership";
    case "Active subject-bound organization membership required": return "plane-membership";
    case "Self-use membership is blocked by an active ban": return "plane-ban";
    case "Squad owner differs": return "plane-owner";
    case "Account-link challenge binding differs": return "plane-challenge";
    case "Account-link signature differs": return "plane-signature";
    default: return "unclassified";
  }
}

// The revision header signals a Plane response. Absence alone cannot identify a proxy.
export async function refusalEvidence(response) {
  const headers = response.headers();
  const stamp = headers["x-hypermesh-revision"] ? "revision-present" : "revision-absent";
  let bytes;
  try {
    bytes = await response.body();
  } catch {
    return stamp + " body-unavailable";
  }
  if (!bytes.length) return stamp + " empty";
  let body;
  try {
    body = JSON.parse(bytes.toString("utf8"));
  } catch {
    return stamp + (headers["content-type"]?.startsWith("text/html") ? " html" : " non-json");
  }
  if (typeof body?.detail === "string") return stamp + " detail " + refusalStage(body.detail);
  if (typeof body?.error === "string") return stamp + " error " + refusalStage(body.error);
  return stamp + " other-json";
}

async function requireSuccess(response) {
  if (response?.status() === 200) return;
  if (response?.status() === 403) {
    stage += " " + await refusalEvidence(response);
  }
  throw Error();
}

// Same length-prefixed signing payload as Plane squad_sociacl.delegation_id.
export function delegationId(record) {
  const { v, principal, agent, audience, scopes, nonce, issuedAt, expiresAt } = record;
  const hash = createHash("sha256");
  for (const value of ["sociacl-agent-delegation-v1", String(v), principal, agent, audience,
    String(scopes.length), ...scopes, nonce, String(issuedAt), String(expiresAt)]) {
    const bytes = Buffer.from(value, "utf8");
    const length = Buffer.alloc(4);
    length.writeUInt32LE(bytes.length);
    hash.update(length).update(bytes);
  }
  return hash.digest("hex");
}

export function assertDelegationChange(owner, agent, grant, snapshot, append) {
  const { rows, audience, completeThrough } = snapshot.snapshot;
  if (audience !== site || completeThrough !== append.evaluatedAt ||
      !/^[a-f0-9]{64}$/.test(snapshot.fence) || snapshot.fence !== append.fence ||
      append.rows.length !== 1) throw Error();
  const row = append.rows[0];
  if (row.record.principal !== owner || !row.record.sig) throw Error();
  if (grant) {
    deepStrictEqual(rows, [grant]);
    if (row.kind !== "revocation" || row.record.delegationId !== delegationId(grant.record)) throw Error();
  } else if (rows.length || row.kind !== "delegation" || row.record.agent !== agent ||
             row.record.audience !== site) throw Error();
  return row;
}

export function verifyAccountLink(owner, issued, sent, receipt) {
  if (!owner || issued.version !== 1 || typeof issued.challenge !== "string" || !issued.challenge ||
      sent.version !== 1 || sent.challenge !== issued.challenge || sent.sea_pubkey !== owner ||
      typeof sent.signature !== "string" || !sent.signature || receipt.version !== 1 ||
      !/^[a-f0-9]{8}-(?:[a-f0-9]{4}-){3}[a-f0-9]{12}$/.test(receipt.link_id)) {
    throw Error("Squad account link mismatch");
  }
}

export async function linkOwnerAccount(page, panel, owner, api) {
  const endpoint = api + "/api/v1/hypermesh/squad/account-link/";
  const wait = path => page.waitForResponse(r =>
    r.request().method() === "POST" && r.url() === endpoint + path);
  stage = "Squad account link challenge";
  const challenge = wait("challenge");
  const submitted = wait("submit");
  const responses = Promise.all([challenge, submitted]);
  responses.catch(() => {});
  await panel.getByRole("button", { name: "Link account", exact: true }).click();
  const issued = await challenge;
  stage += " HTTP " + issued.status();
  await requireSuccess(issued);
  stage = "Squad account link submission";
  const [, saved] = await responses;
  stage += " HTTP " + saved.status();
  await requireSuccess(saved);
  verifyAccountLink(owner, await issued.json(), saved.request().postDataJSON(), await saved.json());
  await panel.getByText("Account linked.", { exact: true }).waitFor();
  return true;
}

export async function changeGrant(page, panel, owner, agent, url, grant) {
  const action = grant ? "Revoke agent" : "Approve agent";
  const wait = endpoint => page.waitForResponse(r => r.request().method() === "POST" && r.url() === endpoint);
  stage = action + " snapshot";
  const read = wait(url);
  const write = wait(url.replace(/snapshot$/, "append"));
  // Observe both requests before clicking, including a fast append.
  const results = Promise.all([read, write]);
  results.catch(() => {});
  await panel.getByRole("button", { name: action, exact: true }).click();
  const snapshot = await read;
  stage += " HTTP " + snapshot.status();
  await requireSuccess(snapshot);
  stage = action + " append";
  const [, append] = await results;
  stage += " HTTP " + append.status();
  await requireSuccess(append);
  if ((await append.json()).ok !== true) throw Error();
  const row = assertDelegationChange(owner, agent, grant, await snapshot.json(), append.request().postDataJSON());
  await panel.getByText(action === "Approve agent" ? "Agent approved." : "Agent access revoked.",
    { exact: true }).waitFor();
  return row;
}

async function exerciseDelegation(page, owner, target) {
  const { publicKey } = generateKeyPairSync("ec", { namedCurve: "secp384r1" });
  const { x, y } = publicKey.export({ format: "jwk" });
  const agent = x + "." + y;
  const panel = page.getByRole("region", { name: "Agent access" });
  await linkOwnerAccount(page, panel, owner, new URL(target).origin);
  console.log("Squad TEST signed owner account link passed");
  stage = "Squad agent controls";
  await panel.getByLabel("Agent SEA public key").fill(agent);
  const url = target.replace("/statements/", "/delegations/");
  const grant = await changeGrant(page, panel, owner, agent, url);
  await changeGrant(page, panel, owner, agent, url, grant);
  console.log("Squad TEST delegation approval, signed grant readback and revocation passed");
}

async function createAndRead(page, owner) {
  stage = "Squad creation form";
  const label = "TEST Squad " + randomUUID();
  await page.locator("#squad-label").fill(label);
  stage = "Squad creation";
  const [created] = await Promise.all([
    page.waitForResponse(r => r.request().method() === "POST" && r.url().startsWith(collection) &&
      /^[a-zA-Z0-9_-]{1,128}\/create$/.test(r.url().slice(collection.length))),
    page.getByRole("button", { name: "Create squad", exact: true }).click(),
  ]);
  stage = "Squad creation HTTP " + created.status();
  await requireSuccess(created);
  if ((await created.json()).ok !== true) throw Error();
  const creation = created.request().postDataJSON();
  stage = "Squad roster request";
  const target = created.url().replace(/create$/, "snapshot");
  const [request] = await Promise.all([
    page.waitForRequest(r => r.method() === "POST" && r.url() === target),
    page.getByRole("button", { name: "Refresh roster", exact: true }).click(),
  ]);
  const response = await request.response();
  stage = "Squad roster HTTP " + response?.status();
  await requireSuccess(response);
  stage = "Squad roster owner";
  assertOwnerReadback(owner, creation, request.postDataJSON(), await response.json());
  const roster = page.getByRole("region", { name: "Squad roster", exact: true });
  await roster.getByText("Owner", { exact: true }).waitFor();
  await page.getByRole("heading", { name: label, exact: true }).waitFor();
  if (process.argv[2] === "--delegate") await exerciseDelegation(page, owner, target);
  console.log("Squad TEST creation and owner roster passed create=200 snapshot=200");
  return { owner, forum: creation.forum, label, grantUrl: target.replace("/statements/", "/delegations/") };
}

const createSquad = ["--create-and-read", "--delegate"].includes(process.argv[2]);
let stage = "browser setup";
let progress = () => "";
export async function ownerRoster(context, actors, create = true) {
  if (actors.length !== 1 || !actors[0].username || !actors[0].password) throw Error();
  const page = await context.newPage();
  page.setDefaultTimeout(20000);
  stage = "served revision";
  const before = await revision(context);
  console.log("Squad TEST revision", before);
  stage = "Squad page";
  const response = await page.goto(site + path, { waitUntil: "domcontentloaded" });
  if (response.status() !== 200 || page.url() !== site + path) throw Error();
  stage = "S256 authorization";
  await page.getByRole("button", { name: "Sign in with your account", exact: true }).click();
  await page.waitForURL(validAuthorization);
  stage = "issuer login";
  const form = page.locator("#kc-form-login");
  const action = new URL(await form.getAttribute("action"), page.url());
  if (!action.href.startsWith(issuer + "/login-actions/authenticate?") ||
      !validAuthorization(new URL(page.url()))) throw Error();
  await form.locator("#username").fill(actors[0].username);
  await form.locator("#password").fill(actors[0].password);
  stage = "first SEA enrollment";
  progress = enrollmentProgress(page);
  const [token, owner] = await Promise.all([
    page.waitForResponse(r => r.url() === tokenUrl &&
      r.request().method() === "POST"),
    firstEnrollment(page, "test", create),
    form.locator("#kc-login").click(),
  ]);
  if (token.status() !== 200 || token.headers()["access-control-allow-origin"] !== site) throw Error();
  stage = "Squad owner session and signer";
  await page.waitForURL(site + path);
  // Squad renders the board only with a session and unmounts IdentityBar
  // only when its unlocked signer matches the session's current key.
  await page.waitForFunction(() => {
    const section = document.querySelector('[data-testid="squad-unset"]')?.closest("section");
    return section?.querySelector("h1")?.textContent.trim() === "Squad" &&
      !Array.from(section.querySelectorAll("h2")).some(h =>
        ["Your session", "Sign in to s3r.ch"].includes(h.textContent.trim()));
  });
  const scope = create ? await createAndRead(page, owner) : null;
  stage = "revision continuity";
  const destination = new URL(page.url());
  if (destination.origin + destination.pathname !== site + path ||
      (!create && page.url() !== site + path) ||
      before !== await revision(context)) throw Error();
  console.log("Squad TEST fresh owner SEA registration passed", path, progress());
  return { page, scope };
}

// Browser exceptions may include form data, codes and identity information.
async function main() {
  if (process.argv.length > 2 && (process.argv.length !== 3 || !createSquad)) {
    throw Error();
  }
  const { chromium } = await import("playwright-core");
  const browser = await chromium.launch({ headless: true });
  try {
    const context = await browser.newContext({ serviceWorkers: "block" });
    await ownerRoster(context, JSON.parse(readFileSync(0, "utf8")), createSquad);
    stage = "browser cleanup";
  } finally {
    await browser.close();
  }
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  main().catch(() => {
    console.error("Squad TEST failed", stage, progress());
    process.exitCode = 1;
  });
}
