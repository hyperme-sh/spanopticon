// Dispatch-only. No deployed app, wallet, provider credentials or remote scripts.
import { chromium } from "playwright-core";
import { encodeFunctionData, parseAbi } from "viem";
import { mainnet, polygon } from "viem/chains";

const address = "0x0000000000000000000000000000000000000000";
function rpc(to, signature, args) {
  return {
    id: 1, jsonrpc: "2.0", method: "eth_call",
    params: [{ to, data: encodeFunctionData({ abi: parseAbi([signature]), args }) }, "latest"],
  };
}

// Match the static client's first public request for each provider. A readable
// response says nothing about an address owner's identity or current authority.
const checks = [
  ["ENS", mainnet.rpcUrls.default.http[0], rpc(mainnet.contracts.ensUniversalResolver.address,
    "function reverseWithGateways(bytes,uint256,string[]) view returns (string,address,address)",
    [address, 60n, ["x-batch-gateway:true"]])],
  ["UNS", polygon.rpcUrls.default.http[0], rpc("0x91EDd8708062bd4233f4Dd0FCE15A7cb4d500091",
    "function reverseNameOf(address) view returns (string)", [address])],
  ["Farcaster", "https://hub.pinata.cloud/v1/onChainIdRegistryEventByAddress?address=" + address],
  ["Lens", "https://api.lens.xyz/graphql", {
    query: `query AccountsOwned($address: EvmAddress!) {
      accountsAvailable(request: {managedBy: $address, includeOwned: true, hiddenFilter: ALL, pageSize: TEN}) {
        items { __typename ... on AccountOwned { account { address owner username { value localName } } } }
      }
    }`,
    variables: { address },
  }],
  ["RSS3", "https://gi.rss3.io/decentralized/" + address + "?limit=10&action_limit=1"],
  ["MCP", "https://registry.modelcontextprotocol.io/v0.1/servers/" + encodeURIComponent("io.github.modelcontextprotocol/server-everything") + "/versions/latest"],
];

async function lookup([name, url, payload]) {
  const response = await fetch(url, {
    method: payload ? "POST" : "GET", body: JSON.stringify(payload),
    headers: payload ? { "Content-Type": "application/json" } : { Accept: "application/json" },
    credentials: "omit", redirect: "error", referrerPolicy: "no-referrer",
    cache: "no-store", signal: AbortSignal.timeout(8000),
  });
  if (response.status !== 200) {
    await response.body?.cancel();
    return "HTTP " + response.status;
  }
  const reader = response.body.getReader();
  const limit = name === "MCP" ? 262144 : 1048576;
  const bytes = new Uint8Array(limit);
  let offset = 0;
  try {
    while (true) {
      const { value, done } = await reader.read();
      if (done) break;
      if (offset + value.length > limit) return "oversize";
      bytes.set(value, offset);
      offset += value.length;
    }
  } finally {
    await reader.cancel();
  }
  const data = JSON.parse(new TextDecoder().decode(bytes.subarray(0, offset)));
  if (data?.error || data?.errors) return "provider error";
  if (name === "MCP") return data?.server?.name === "io.github.modelcontextprotocol/server-everything" ? "catalog entry" : "unexpected catalog";
  if (name === "ENS" || name === "UNS") return typeof data?.result === "string" ? "RPC result" : "unexpected RPC";
  if (name === "Farcaster") return typeof data?.fid === "number" ? "public record" : "no public record";
  if (name === "Lens") return Array.isArray(data?.data?.accountsAvailable?.items) ? "accounts response" : "unexpected accounts";
  return Array.isArray(data?.data) ? "activity response" : "unexpected activity";
}

async function checkOrigin(browser, origin) {
  const context = await browser.newContext({ serviceWorkers: "block" });
  const page = await context.newPage();
  // Fulfill only the top-level document. Chrome handles cross-origin requests,
  // preflights and provider responses without interception.
  await page.route(origin + "/", route => route.fulfill({ contentType: "text/html", body: "<!doctype html>" }));
  await page.goto(origin);
  const session = await context.newCDPSession(page);
  await session.send("Network.enable");
  const requests = new Map();
  const failures = new Map();
  session.on("Network.requestWillBeSent", event => requests.set(event.requestId, event.request.url));
  session.on("Network.loadingFailed", event => {
    const url = requests.get(event.requestId);
    if (url && (event.corsErrorStatus || !failures.has(url))) {
      failures.set(url, event.corsErrorStatus?.corsError ?? event.errorText);
    }
  });
  try {
    for (const check of checks) {
      let outcome;
      try {
        outcome = await page.evaluate(lookup, check);
      } catch (error) {
        if (!/Failed to fetch|TimeoutError|SyntaxError|AbortError/.test(error.message)) throw error;
        // CDP events can arrive after the page promise rejects. Flush the event
        // stream and associate any transport reason with this exact request.
        await session.send("Runtime.getIsolateId");
        outcome = failures.get(check[1]) ?? "unavailable";
      }
      console.log(origin, check[0], outcome);
    }
  } finally {
    await context.close();
  }
}

const browser = await chromium.launch({ channel: "chrome", headless: true });
try {
  for (const origin of ["https://s3r.ch", "https://www.s3r.ch", "https://test.s3r.ch"]) {
    await checkOrigin(browser, origin);
  }
} finally {
  await browser.close();
}
