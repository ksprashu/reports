// Refuse /private/ unless Cloudflare Access has already attached its
// assertion header. The header is only checked for presence. Validating
// the token is Cloudflare Access's job, configured in the dashboard.
// Do not log or echo the header.

export async function onRequest(context) {
  const assertion = context.request.headers.get("Cf-Access-Jwt-Assertion");
  if (!assertion || !assertion.trim()) {
    return new Response("Forbidden", {
      status: 403,
      headers: {
        "cache-control": "private, no-store",
        "content-type": "text/plain; charset=utf-8",
        "x-robots-tag": "noindex",
      },
    });
  }
  return context.next();
}
