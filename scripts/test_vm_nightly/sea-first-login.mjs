// Called by the TEST deployment browser driver before submitting the issuer form.
const testBase = "https://api.test.hyperme.sh/auth/sea/";

function response(page, operation, base) {
  return page.waitForResponse(r => r.url() === base + operation && r.request().method() === "POST");
}

function publicProof(sent, initial, required) {
  const keys = Object.keys(sent).sort((a, b) => a.localeCompare(b)).join(",");
  if (keys === "challenge,principal,signature") return !required && !initial.history;
  if (keys !== "challenge,history,principal,signature" || !initial.history || !sent.history) return false;
  const {epub, genesisSig, issuedAt, linkSig} = sent.history;
  return Object.keys(sent.history).sort((a, b) => a.localeCompare(b)).join(",") === "epub,genesisSig,issuedAt,linkSig" &&
    Number.isSafeInteger(issuedAt) && issuedAt === initial.history.issuedAt &&
    typeof epub === "string" && /^[A-Za-z0-9_-]{43}[.][A-Za-z0-9_-]{43}$/.test(epub) &&
    [genesisSig, linkSig].every(sig => typeof sig === "string" && /^[A-Za-z0-9_-]{128}$/.test(sig));
}

export async function firstEnrollment(page, environment = "test", requireHistory = false) {
  if (environment !== "test" && environment !== "production") throw Error("Unexpected SEA environment");
  const base = environment === "production" ? "https://api.hyperme.sh/auth/sea/" : testBase;
  const [start, finish] = await Promise.all([response(page, "challenge", base), response(page, "complete", base)]);
  if (start.status() !== 200 || finish.status() !== 200) throw Error("Enrollment refused");
  const initial = await start.json();
  const result = await finish.json();
  const sent = finish.request().postDataJSON();
  if (initial.principal !== null || !initial.challenge || sent.challenge !== initial.challenge ||
      (environment === "production" ? Object.keys(sent).length !== 3 : !publicProof(sent, initial, requireHistory)) ||
      !sent.signature || !sent.principal || sent.principal !== result.principal ||
      result.currentKey !== result.principal) throw Error("First enrollment contract failed");
  return result.principal;
}
