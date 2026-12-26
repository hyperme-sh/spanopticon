// Production owner supplies four one-use identities over stdin. Never trace login requests.
import { readFileSync } from "node:fs";
import { pathToFileURL } from "node:url";
import { firstEnrollment } from "./sea-first-login.mjs";

const issuer = "https://auth.hyperme.sh/realms/controlplane";
const oidc = issuer + "/protocol/openid-connect";
export const targets = ["https://s3r.ch", "https://www.s3r.ch"].flatMap(site =>
  ["/forum", "/forum/"].map(path => site + path));

export function authorized(url, target) {
  const p = url.searchParams;
  const expected = {client_id: "s3rch-web", redirect_uri: target, response_type: "code", code_challenge_method: "S256"};
  return targets.includes(target) && url.href.startsWith(oidc + "/auth?") &&
    Object.entries(expected).every(([k, v]) => p.getAll(k).length === 1 && p.get(k) === v) &&
    ["code_challenge", "state", "nonce"].every(k => p.getAll(k).length === 1 && p.get(k));
}

export function validateActors(rows) {
  if (!Array.isArray(rows) || rows.length !== targets.length ||
      rows.some(row => !/^sea-canary-[a-f0-9]{32}@example\.invalid$/.test(row.username) ||
        typeof row.password !== "string" || row.password.length < 32) ||
      new Set(rows.map(row => row.username)).size !== targets.length) throw Error("Invalid canaries");
}

async function verify(browser, target, actor) {
  const context = await browser.newContext({serviceWorkers: "block"});
  let stage = "page";
  try {
    const page = await context.newPage();
    page.setDefaultTimeout(20000);
    const response = await page.goto(target, {waitUntil: "domcontentloaded"});
    if (response.status() !== 200 || response.request().redirectedFrom() || page.url() !== target) throw Error();
    stage = "authorization";
    await page.getByRole("button", {name: "Sign in with your account", exact: true}).click();
    await page.waitForURL(url => authorized(url, target));
    const form = page.locator("#kc-form-login");
    const action = new URL(await form.getAttribute("action"), page.url());
    if (!action.href.startsWith(issuer + "/login-actions/authenticate?") ||
        !authorized(new URL(page.url()), target)) throw Error();
    stage = "issuer";
    await form.locator("#username").fill(actor.username);
    await form.locator("#password").fill(actor.password);
    stage = "exchange and first enrollment";
    const [token] = await Promise.all([
      page.waitForResponse(r => r.url() === oidc + "/token" && r.request().method() === "POST"),
      firstEnrollment(page, "https://api.hyperme.sh/auth/sea/"),
      form.locator("#kc-login").click(),
    ]);
    if (token.status() !== 200 || token.headers()["access-control-allow-origin"] !== new URL(target).origin) throw Error();
    stage = "session";
    await page.getByRole("heading", {name: "Your session", exact: true}).waitFor();
    if (page.url() !== target) throw Error();
    console.log("Production PKCE and SEA passed", target);
    return true;
  } catch {
    console.error("Production PKCE and SEA failed", target, stage);
    return false;
  } finally { await context.close(); }
}

async function main() {
  const actors = JSON.parse(readFileSync(0, "utf8"));
  validateActors(actors);
  const {chromium} = await import("playwright-core");
  const browser = await chromium.launch({headless: true});
  try {
    for (const [index, target] of targets.entries()) {
      if (!await verify(browser, target, actors[index])) process.exitCode = 1;
    }
  } finally { await browser.close(); }
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  main().catch(() => { console.error("Production browser setup or cleanup failed"); process.exitCode = 1; });
}
