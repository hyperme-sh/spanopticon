// Called by the TEST deployment browser driver before submitting the issuer form.
const testBase = "https://api.test.hyperme.sh/auth/sea/";

function response(page, operation, base) {
  return page.waitForResponse(r => r.url() === base + operation && r.request().method() === "POST");
}

export async function firstEnrollment(page, environment = "test") {
  if (environment !== "test" && environment !== "production") throw Error("Unexpected SEA environment");
  const base = environment === "production" ? "https://api.hyperme.sh/auth/sea/" : testBase;
  const [start, finish] = await Promise.all([response(page, "challenge", base), response(page, "complete", base)]);
  if (start.status() !== 200 || finish.status() !== 200) throw Error("Enrollment refused");
  const initial = await start.json();
  const result = await finish.json();
  const sent = finish.request().postDataJSON();
  if (initial.principal !== null || !initial.challenge || sent.challenge !== initial.challenge ||
      Object.keys(sent).length !== 3 ||
      !sent.signature || !sent.principal || sent.principal !== result.principal ||
      result.currentKey !== result.principal) throw Error("First enrollment contract failed");
}
