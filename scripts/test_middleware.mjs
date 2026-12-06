import assert from "node:assert/strict";
import { onRequest } from "../functions/private/_middleware.js";

const SECRET = "eyJhbGciOi-not-a-real-assertion";

async function call(headers) {
  const request = new Request("https://reports.ksprashu.dev/private/2026-11/note/index.html", {
    headers,
  });
  let continued = false;
  const response = await onRequest({
    request,
    async next() {
      continued = true;
      return new Response("secret page", { status: 200 });
    },
  });
  const body = await response.text();
  return { response, body, continued };
}

const missing = await call();
assert.equal(missing.response.status, 403);
assert.equal(missing.continued, false);
assert.equal(missing.body, "Forbidden");
assert.equal(missing.body.includes("secret page"), false);
assert.equal(missing.response.headers.get("cache-control"), "private, no-store");
assert.equal(missing.response.headers.get("x-robots-tag"), "noindex");

const blank = await call({ "Cf-Access-Jwt-Assertion": " \t " });
assert.equal(blank.response.status, 403);
assert.equal(blank.continued, false);
assert.equal(blank.body, "Forbidden");
assert.equal(blank.body.includes(SECRET), false);

const allowed = await call({ "Cf-Access-Jwt-Assertion": SECRET });
assert.equal(allowed.response.status, 200);
assert.equal(allowed.continued, true);
assert.equal(allowed.body, "secret page");
assert.equal(allowed.body.includes(SECRET), false);

console.log("middleware ok");
