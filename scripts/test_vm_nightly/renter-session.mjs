// The fixture owner creates and retires the account. Only its private browser
// context carries Portal cookies. Never include a response body in diagnostics.
const portal = "https://portal.test.hyperme.sh";
const edge = "https://api.test.hyperme.sh";

function requireSession(ok) {
  if (!ok) throw Error("TEST renter session unavailable");
}

async function read(response) {
  try {
    requireSession(response.ok());
    return await response.json();
  } finally {
    await response.dispose();
  }
}

export function renterSession(owner, now = Date.now) {
  let subject, tenant, scoped, renewAt;
  const options = { maxRedirects: 0, timeout: 15000 };

  async function renew() {
    requireSession(subject && tenant && owner.config.portal === portal && owner.config.plane === edge);
    const request = owner.page.context().request;
    const session = await read(await request.get(portal + "/api/auth/session", options));
    requireSession(session?.accountSubject === subject && !session.authError &&
      typeof session.accessToken === "string" && session.accessToken.trim());
    const result = await read(await request.post(edge + "/auth/switch-tenant", {
      ...options,
      headers: { Authorization: "Bearer " + session.accessToken, "X-Tenant-ID": tenant },
      data: { tenant_id: tenant },
    }));
    requireSession(typeof result?.access_token === "string" && result.access_token.trim());
    scoped = result.access_token;
    const seconds = Number.isFinite(result.expires_in) ? result.expires_in : 60;
    renewAt = now() + Math.max(0, seconds - 30) * 1000;
  }

  return {
    async verifyRenterSession(actor) {
      requireSession(!subject && typeof actor.accountSubject === "string" && actor.accountSubject.trim() &&
        typeof actor.tenantId === "string" && actor.tenantId.trim());
      subject = actor.accountSubject;
      tenant = actor.tenantId;
      await renew();
      return { accountSubject: subject, tenantId: tenant };
    },
    async plane(method, path) {
      const url = new URL(path, edge);
      requireSession(url.origin === edge && url.pathname.startsWith("/api/v1/hypermesh/"));
      if (!scoped || now() >= renewAt) await renew();
      const response = await owner.page.context().request.fetch(url.href, {
        ...options, method, headers: { Authorization: "Bearer " + scoped, "X-Tenant-ID": tenant },
      });
      if (response.status() === 204) return response.dispose();
      return read(response);
    },
    async cleanupRenter() {
      scoped = subject = tenant = undefined;
      await owner.cleanupRenter();
    },
  };
}
