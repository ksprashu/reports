import assert from "node:assert/strict";
import { onRequest } from "../functions/private/_middleware.js";

const TEAM = "https://example-team.cloudflareaccess.com";
const AUD = "test-audience-tag";
const ENV = { ACCESS_TEAM_DOMAIN: TEAM, ACCESS_AUD: AUD };

function b64url(bytes) {
  return Buffer.from(bytes).toString("base64url");
}

async function keyPair(kid) {
  const pair = await crypto.subtle.generateKey(
    {
      name: "RSASSA-PKCS1-v1_5",
      modulusLength: 2048,
      publicExponent: new Uint8Array([1, 0, 1]),
      hash: "SHA-256",
    },
    true,
    ["sign", "verify"],
  );
  const jwk = await crypto.subtle.exportKey("jwk", pair.publicKey);
  return { ...pair, jwk: { ...jwk, kid, alg: "RS256", use: "sig" } };
}

async function token(pair, claims, kid = pair.jwk.kid) {
  const header = b64url(Buffer.from(JSON.stringify({ alg: "RS256", kid, typ: "JWT" })));
  const body = b64url(Buffer.from(JSON.stringify(claims)));
  const signature = await crypto.subtle.sign(
    "RSASSA-PKCS1-v1_5",
    pair.privateKey,
    new TextEncoder().encode(`${header}.${body}`),
  );
  return `${header}.${body}.${b64url(new Uint8Array(signature))}`;
}

// A clock the tests can move forward, so the key cache and cooldown can be
// exercised without waiting.
const realNow = Date.now;
let clockOffset = 0;
Date.now = () => realNow() + clockOffset;
const PAST_COOLDOWN_MS = 60 * 1000 + 1;
function advance(ms) {
  clockOffset += ms;
}

const good = await keyPair("good-key");
const stranger = await keyPair("good-key");
const rotated = await keyPair("rotated-key");
let published = [good.jwk];
let certsDown = false;
let certFetches = 0;
globalThis.fetch = async (url) => {
  assert.equal(String(url), `${TEAM}/cdn-cgi/access/certs`);
  certFetches += 1;
  if (certsDown) return new Response("unavailable", { status: 503 });
  return new Response(JSON.stringify({ keys: published }), {
    headers: { "content-type": "application/json" },
  });
};

async function call(headers, env = ENV) {
  const request = new Request("https://reports.ksprashu.dev/private/2026-11/note/index.html", {
    headers,
  });
  let continued = false;
  const response = await onRequest({
    request,
    env,
    async next() {
      continued = true;
      return new Response("secret page", { status: 200 });
    },
  });
  const body = await response.text();
  return { response, body, continued };
}

function refused(result) {
  assert.equal(result.response.status, 403);
  assert.equal(result.continued, false);
  assert.equal(result.body, "Forbidden");
  assert.equal(result.response.headers.get("cache-control"), "private, no-store");
  assert.equal(result.response.headers.get("x-robots-tag"), "noindex");
}

function claimsNow() {
  const at = Math.floor(Date.now() / 1000);
  return { iss: TEAM, aud: [AUD], exp: at + 600, iat: at, sub: "someone" };
}
const now = Math.floor(Date.now() / 1000);
const claims = claimsNow();
const valid = await token(good, claims);

refused(await call());
refused(await call({ "Cf-Access-Jwt-Assertion": " \t " }));
refused(await call({ "Cf-Access-Jwt-Assertion": "eyJhbGciOi-not-a-real-assertion" }));
refused(await call({ "Cf-Access-Jwt-Assertion": await token(stranger, claims) }));
refused(await call({ "Cf-Access-Jwt-Assertion": await token(good, { ...claims, aud: ["other"] }) }));
refused(await call({ "Cf-Access-Jwt-Assertion": await token(good, { ...claims, iss: "https://other.cloudflareaccess.com" }) }));
refused(await call({ "Cf-Access-Jwt-Assertion": await token(good, { ...claims, exp: now - 10 }) }));
refused(await call({ "Cf-Access-Jwt-Assertion": await token(good, claims, "unknown-key") }));
refused(await call({ "Cf-Access-Jwt-Assertion": valid }, {}));
refused(await call({ "Cf-Access-Jwt-Assertion": valid }, { ...ENV, ACCESS_TEAM_DOMAIN: "http://example-team.cloudflareaccess.com" }));

const allowed = await call({ "Cf-Access-Jwt-Assertion": valid });
assert.equal(allowed.response.status, 200);
assert.equal(allowed.continued, true);
assert.equal(allowed.body, "secret page");
assert.equal(allowed.body.includes(valid), false);
assert.ok(certFetches >= 1);

const before = certFetches;
for (let i = 0; i < 5; i += 1) {
  refused(await call({ "Cf-Access-Jwt-Assertion": await token(good, claims, `made-up-${i}`) }));
}
assert.equal(certFetches, before, "unknown key ids within the cooldown must not refetch");

// Key rotation just after a scheduled fetch: the first token signed with the
// new key forces a refetch at once, because the cooldown counts only forced
// refetches.
advance(2 * 60 * 60 * 1000);
const scheduled = certFetches;
const fresh = claimsNow();
assert.equal((await call({ "Cf-Access-Jwt-Assertion": await token(good, fresh) })).response.status, 200);
assert.equal(certFetches, scheduled + 1, "an expired cache is refetched");
published = [good.jwk, rotated.jwk];
const afterRotation = await call({ "Cf-Access-Jwt-Assertion": await token(rotated, fresh) });
assert.equal(afterRotation.response.status, 200, "a new key is picked up on first use");
assert.equal(certFetches, scheduled + 2);

// A failed forced refetch is throttled too, and keeps the cached keys.
advance(PAST_COOLDOWN_MS);
certsDown = true;
const failing = certFetches;
refused(await call({ "Cf-Access-Jwt-Assertion": await token(good, fresh, "made-up-a") }));
assert.equal(certFetches, failing + 1);
refused(await call({ "Cf-Access-Jwt-Assertion": await token(good, fresh, "made-up-b") }));
assert.equal(certFetches, failing + 1, "a failed refetch must not be retried within the cooldown");
assert.equal((await call({ "Cf-Access-Jwt-Assertion": await token(rotated, fresh) })).response.status, 200, "cached keys survive a failed refetch");
advance(PAST_COOLDOWN_MS);
refused(await call({ "Cf-Access-Jwt-Assertion": await token(good, fresh, "made-up-c") }));
assert.equal(certFetches, failing + 2, "the cooldown ends");
certsDown = false;

console.log("middleware ok");
