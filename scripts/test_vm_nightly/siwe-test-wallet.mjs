// The static TEST job creates one disposable, unfunded EOA per browser.
// Only the account address and one signature enter the issuer page.
const issuer = "https://auth.test.hyperme.sh/realms/controlplane";

export function testIssuer(url) {
  const target = new URL(url);
  const path = target.origin + target.pathname;
  return path === issuer + "/protocol/openid-connect/auth" ||
    path === issuer + "/login-actions/authenticate";
}

export function testChallenge(message, address, now) {
  const fields = message.split("\n");
  const issued = Date.parse(fields[9]?.slice("Issued At: ".length));
  const expires = Date.parse(fields[10]?.slice("Expiration Time: ".length));
  return fields.length === 11 && issued <= now + 5000 && expires > now && expires - issued === 120000 &&
    fields[0] === "auth.test.hyperme.sh wants you to sign in with your Ethereum account:" &&
    fields[1] === address && fields[2] === "" && fields[3] === "Sign in to s3r.ch." && fields[4] === "" &&
    fields[5] === "URI: " + issuer && fields[6] === "Version: 1" && fields[7] === "Chain ID: 1" &&
    /^Nonce: [a-zA-Z0-9]{8,}$/.test(fields[8]) &&
    fields[9] === "Issued At: " + new Date(issued).toISOString().replace(".000Z", "Z") &&
    fields[10] === "Expiration Time: " + new Date(expires).toISOString().replace(".000Z", "Z");
}

export async function installTestWallet(page) {
  const { Wallet, toUtf8String } = await import("ethers");
  const wallet = Wallet.createRandom();
  let signed = false;
  await page.exposeBinding("signTestChallenge", async ({ frame }, data, account) => {
    if (signed || frame !== page.mainFrame() || !testIssuer(frame.url()) ||
        account !== wallet.address || typeof data !== "string" || data.length > 4096 ||
        !/^0x(?:[0-9a-fA-F]{2})+$/.test(data)) throw Error("Unexpected TEST signing request");
    const message = toUtf8String(data);
    if (!testChallenge(message, wallet.address, Date.now())) throw Error("Unexpected TEST challenge");
    signed = true;
    return wallet.signMessage(message);
  });
  await page.addInitScript(address => {
    if (window !== window.top || location.origin !== "https://auth.test.hyperme.sh") return;
    window.ethereum = {
      async request({ method, params }) {
        if (method === "eth_requestAccounts") return [address];
        if (method === "eth_chainId") return "0x1";
        if (method === "personal_sign") return window.signTestChallenge(...params);
        throw Error("Unsupported TEST wallet operation");
      },
    };
  }, wallet.address);
  return () => signed;
}
