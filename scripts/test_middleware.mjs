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

const good = await keyPair("good-key");
const stranger = await keyPair("good-key");
let certFetches = 0;
globalThis.fetch = async (url) => {
  assert.equal(String(url), `${TEAM}/cdn-cgi/access/certs`);
  certFetches += 1;
  return new Response(JSON.stringify({ keys: [good.jwk] }), {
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

const now = Math.floor(Date.now() / 1000);
const claims = { iss: TEAM, aud: [AUD], exp: now + 600, iat: now, sub: "someone" };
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

console.log("middleware ok");
