// Refuse /private/ unless the request carries a valid Cloudflare Access token.
//
// Cloudflare Access signs every request it lets through with a JWT in the
// Cf-Access-Jwt-Assertion header. This checks that token's signature against
// the team's published keys, and checks its issuer, audience and expiry, so a
// request that reaches the site some other way (for example the *.pages.dev
// address) cannot get in by sending a made-up header.
//
// Two environment variables, set on the Pages project:
//   ACCESS_TEAM_DOMAIN  https://<team>.cloudflareaccess.com
//   ACCESS_AUD          the Application Audience (AUD) tag of the Access app
// If either is missing, every /private/ request is refused.
//
// Do not log or echo the header.

const KEY_TTL_MS = 60 * 60 * 1000;
// A token whose key id is not in the cache forces a refetch, because Access
// rotates its signing key. Forced refetches are counted from the last forced
// attempt, not from the last scheduled fetch, so a key that appears just
// after a scheduled fetch is still picked up on its first use. They happen at
// most this often, whether they succeed or fail, so a stream of made-up
// tokens cannot turn into a stream of requests to Access.
const REFRESH_COOLDOWN_MS = 60 * 1000;
let keyCache = { url: "", keys: [], until: 0 };
let lastForcedAt = -Infinity;
let inFlight = null;

function forbidden() {
  return new Response("Forbidden", {
    status: 403,
    headers: {
      "cache-control": "private, no-store",
      "content-type": "text/plain; charset=utf-8",
      "x-robots-tag": "noindex",
    },
  });
}

function decodePart(part) {
  const base64 = part.replace(/-/g, "+").replace(/_/g, "/");
  const padded = base64 + "=".repeat((4 - (base64.length % 4)) % 4);
  const text = atob(padded);
  const bytes = new Uint8Array(text.length);
  for (let i = 0; i < text.length; i += 1) bytes[i] = text.charCodeAt(i);
  return bytes;
}

function decodeJson(part) {
  return JSON.parse(new TextDecoder().decode(decodePart(part)));
}

function teamOrigin(value) {
  if (!value) return "";
  let url;
  try {
    url = new URL(value.trim());
  } catch {
    return "";
  }
  if (url.protocol !== "https:") return "";
  return url.origin;
}

function loadKeys(url) {
  // One fetch at a time per team; callers that arrive meanwhile share it.
  if (inFlight && inFlight.url === url) return inFlight.promise;
  const promise = (async () => {
    const response = await fetch(url);
    if (!response.ok) throw new Error("could not load Access keys");
    const body = await response.json();
    const keys = Array.isArray(body.keys) ? body.keys : [];
    keyCache = { url, keys, until: Date.now() + KEY_TTL_MS };
    return keys;
  })();
  inFlight = { url, promise };
  promise.catch(() => {}).finally(() => {
    if (inFlight && inFlight.promise === promise) inFlight = null;
  });
  return promise;
}

async function accessKeys(team, refresh) {
  const url = `${team}/cdn-cgi/access/certs`;
  const now = Date.now();
  const fresh = keyCache.url === url && now < keyCache.until;
  if (!refresh) {
    return fresh ? keyCache.keys : loadKeys(url);
  }
  if (inFlight && inFlight.url === url) return inFlight.promise.catch(() => keyCache.keys);
  if (now - lastForcedAt < REFRESH_COOLDOWN_MS) return fresh ? keyCache.keys : [];
  lastForcedAt = now;
  // A failed forced refetch keeps the cached keys and their expiry.
  return loadKeys(url).catch(() => (fresh ? keyCache.keys : []));
}

async function verify(token, team, audience) {
  const parts = token.split(".");
  if (parts.length !== 3) return false;
  const header = decodeJson(parts[0]);
  if (header.alg !== "RS256" || !header.kid) return false;

  let jwk = (await accessKeys(team, false)).find((key) => key.kid === header.kid);
  if (!jwk) {
    // Access rotates its keys, so look once more before refusing.
    jwk = (await accessKeys(team, true)).find((key) => key.kid === header.kid);
  }
  if (!jwk) return false;

  const key = await crypto.subtle.importKey(
    "jwk",
    jwk,
    { name: "RSASSA-PKCS1-v1_5", hash: "SHA-256" },
    false,
    ["verify"],
  );
  const signed = new TextEncoder().encode(`${parts[0]}.${parts[1]}`);
  const valid = await crypto.subtle.verify("RSASSA-PKCS1-v1_5", key, decodePart(parts[2]), signed);
  if (!valid) return false;

  const claims = decodeJson(parts[1]);
  const now = Date.now() / 1000;
  if (typeof claims.exp !== "number" || claims.exp <= now) return false;
  if (typeof claims.nbf === "number" && claims.nbf > now + 60) return false;
  if (claims.iss !== team) return false;
  const audiences = Array.isArray(claims.aud) ? claims.aud : [claims.aud];
  return audiences.includes(audience);
}

export async function onRequest(context) {
  const env = context.env || {};
  const team = teamOrigin(env.ACCESS_TEAM_DOMAIN);
  const audience = (env.ACCESS_AUD || "").trim();
  const token = (context.request.headers.get("Cf-Access-Jwt-Assertion") || "").trim();
  if (!team || !audience || !token) return forbidden();
  try {
    if (!(await verify(token, team, audience))) return forbidden();
  } catch {
    return forbidden();
  }
  return context.next();
}
