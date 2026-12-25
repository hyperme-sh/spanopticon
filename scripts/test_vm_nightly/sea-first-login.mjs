// Called by the TEST deployment browser driver before submitting the issuer form.
const base = "https://api.test.hyperme.sh/auth/sea/";

function response(page, operation) {
  return page.waitForResponse(r => r.url() === base + operation && r.request().method() === "POST");
}

export async function firstEnrollment(page) {
  const [start, finish] = await Promise.all([response(page, "challenge"), response(page, "complete")]);
  if (start.status() !== 200 || finish.status() !== 200) throw Error("Enrollment refused");
  const initial = await start.json();
  const result = await finish.json();
  const sent = finish.request().postDataJSON();
  if (initial.principal !== null || !initial.challenge || sent.challenge !== initial.challenge ||
      Object.keys(sent).sort().join(",") !== "challenge,principal,signature" ||
      !sent.signature || !sent.principal || sent.principal !== result.principal ||
      result.currentKey !== result.principal) throw Error("First enrollment contract failed");
}
