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
  function record(request, status) {
    const name = names.get(request.url());
    if (name && request.method() === "POST") statuses.set(name, status);
  }
  page.on("request", request => record(request, "pending"));
  page.on("requestfailed", request => record(request, "failed"));
  page.on("response", response => record(response.request(), response.status()));
  return () => Array.from(names.values(), name => name + "=" + (statuses.get(name) ?? "unseen")).join(" ");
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

let stage = "browser setup";
let progress = () => "";
async function check(browser) {
  const actors = JSON.parse(readFileSync(0, "utf8"));
  if (actors.length !== 1 || !actors[0].username || !actors[0].password) throw Error();
  const context = await browser.newContext({ serviceWorkers: "block" });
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
  const [token] = await Promise.all([
    page.waitForResponse(r => r.url() === tokenUrl &&
      r.request().method() === "POST"),
    firstEnrollment(page),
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
  stage = "revision continuity";
  if (page.url() !== site + path || before !== await revision(context)) throw Error();
  console.log("Squad TEST fresh owner SEA registration passed", path, progress());
}

// Browser exceptions may include form data, codes and identity information.
async function main() {
  const { chromium } = await import("playwright-core");
  const browser = await chromium.launch({ headless: true });
  try {
    await check(browser);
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
