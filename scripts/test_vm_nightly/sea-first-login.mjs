// Called by the TEST deployment browser driver before submitting the issuer form.
const base = "https://api.test.hyperme.sh/auth/sea/";

function response(page, operation) {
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

export async function firstEnrollment(page, requireHistory = false) {
  const [start, finish] = await Promise.all([response(page, "challenge"), response(page, "complete")]);
  if (start.status() !== 200 || finish.status() !== 200) throw Error("Enrollment refused");
  const initial = await start.json();
  const result = await finish.json();
  const sent = finish.request().postDataJSON();
  if (initial.principal !== null || !initial.challenge || sent.challenge !== initial.challenge ||
      !publicProof(sent, initial, requireHistory) ||
      !sent.signature || !sent.principal || sent.principal !== result.principal ||
      result.currentKey !== result.principal) throw Error("First enrollment contract failed");
  return result.principal;
}
