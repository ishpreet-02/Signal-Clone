import assert from "node:assert/strict";
import { mock, test } from "node:test";

import { GET, PATCH, POST } from "../src/app/api/v1/[...path]/route.ts";

process.env.BACKEND_API_URL = "http://127.0.0.1:8000";
process.env.NODE_ENV = "test";
test.afterEach(() => mock.restoreAll());

function request(path, method = "GET", options = {}) {
  return new Request(`http://frontend.test/api/v1/${path}`, { method, ...options });
}

function context(...path) {
  return { params: Promise.resolve({ path }) };
}

test("OTP request forwards only allowed headers, body, query, and original Origin", async () => {
  const fetchMock = mock.method(globalThis, "fetch", async (url, init) => {
    assert.equal(url.href, "http://127.0.0.1:8000/api/v1/auth/request-otp?test=1");
    assert.equal(init.method, "POST");
    assert.equal(init.headers.get("origin"), "http://frontend.test");
    assert.equal(init.headers.get("x-forwarded-for"), null);
    assert.equal(init.headers.get("authorization"), null);
    assert.equal(new TextDecoder().decode(init.body), '{"phone_number":"+12025550101"}');
    assert.equal(init.cache, "no-store");
    assert.equal(init.redirect, "manual");
    return Response.json({ challenge_id: "test" });
  });
  const response = await POST(
    request("auth/request-otp?test=1", "POST", {
      headers: {
        "Content-Type": "application/json",
        Origin: "http://frontend.test",
        "X-Forwarded-For": "spoofed",
        Authorization: "not-forwarded",
      },
      body: '{"phone_number":"+12025550101"}',
    }),
    context("auth", "request-otp"),
  );
  assert.equal(fetchMock.mock.callCount(), 1);
  assert.equal(response.status, 200);
  assert.equal(response.headers.get("cache-control"), "no-store");
  assert.deepEqual(await response.json(), { challenge_id: "test" });
});

test("verification forwards separate Set-Cookie headers without modifying attributes", async () => {
  mock.method(globalThis, "fetch", async () => {
    const headers = new Headers({ "Content-Type": "application/json" });
    headers.append("Set-Cookie", "signal_session=fake; HttpOnly; Secure; SameSite=Lax; Path=/; Max-Age=10");
    headers.append("Set-Cookie", "another=fake; HttpOnly; Path=/");
    return new Response('{"ok":true}', { status: 200, headers });
  });
  const response = await POST(
    request("auth/verify-otp", "POST", { body: "{}" }),
    context("auth", "verify-otp"),
  );
  assert.equal(response.headers.getSetCookie().length, 2);
  assert.match(response.headers.getSetCookie()[0], /HttpOnly; Secure; SameSite=Lax; Path=\/; Max-Age=10/);
  assert.deepEqual(await response.json(), { ok: true });
});

test("GET forwards cookies and does not fabricate Origin or send a body", async () => {
  mock.method(globalThis, "fetch", async (_url, init) => {
    assert.equal(init.headers.get("cookie"), "signal_session=fake");
    assert.equal(init.headers.get("origin"), null);
    assert.equal(init.body, undefined);
    return Response.json({ csrf_token: "fake" });
  });
  const response = await GET(
    request("auth/csrf", "GET", { headers: { Cookie: "signal_session=fake" } }),
    context("auth", "csrf"),
  );
  assert.equal(response.status, 200);
  assert.equal(response.headers.get("cache-control"), "no-store");
});

for (const status of [401, 403, 422, 429]) {
  test(`preserves upstream ${status} responses and Retry-After`, async () => {
    mock.method(globalThis, "fetch", async (_url, init) => {
      assert.equal(init.headers.get("origin"), "https://untrusted.test");
      assert.equal(init.headers.get("x-csrf-token"), "fake");
      return Response.json({ detail: "rejected" }, { status, headers: { "Retry-After": "30" } });
    });
    const response = await PATCH(
      request("users/me", "PATCH", {
        headers: { Origin: "https://untrusted.test", "X-CSRF-Token": "fake" },
        body: "{}",
      }),
      context("users", "me"),
    );
    assert.equal(response.status, status);
    assert.equal(response.headers.get("retry-after"), "30");
    assert.equal(response.headers.get("cache-control"), "no-store");
    assert.deepEqual(await response.json(), { detail: "rejected" });
  });
}

test("logout preserves a bodyless 204 and cookie deletion", async () => {
  mock.method(globalThis, "fetch", async () => new Response(null, {
    status: 204,
    headers: { "Set-Cookie": "signal_session=; Max-Age=0; HttpOnly; SameSite=Lax; Path=/" },
  }));
  const response = await POST(request("auth/logout", "POST"), context("auth", "logout"));
  assert.equal(response.status, 204);
  assert.equal(await response.text(), "");
  assert.match(response.headers.getSetCookie()[0], /Max-Age=0/);
});

test("unsupported paths and methods never contact backend", async () => {
  const fetchMock = mock.method(globalThis, "fetch", async () => { throw new Error("unexpected"); });
  for (const path of [["admin"], ["auth", "..", "users"], ["auth%2flogout"], ["auth/logout"]]) {
    const response = await GET(request("untrusted"), context(...path));
    assert.equal(response.status, 404);
    assert.equal(response.headers.get("cache-control"), "no-store");
  }
  const response = await GET(request("auth/logout"), context("auth", "logout"));
  assert.equal(response.status, 405);
  assert.equal(fetchMock.mock.callCount(), 0);
});

test("connection and timeout errors do not expose upstream details", async () => {
  mock.method(globalThis, "fetch", async () => { throw new Error("internal details"); });
  let response = await GET(request("users/me"), context("users", "me"));
  assert.equal(response.status, 502);
  assert.doesNotMatch(await response.text(), /internal details/);
  mock.restoreAll();
  mock.method(globalThis, "fetch", async () => { throw new DOMException("private", "TimeoutError"); });
  response = await GET(request("users/me"), context("users", "me"));
  assert.equal(response.status, 504);
  assert.equal(response.headers.get("cache-control"), "no-store");
});

test("unexpected redirects and backend errors are not exposed", async () => {
  mock.method(globalThis, "fetch", async () => new Response(null, {
    status: 302,
    headers: { Location: "http://internal.example/private" },
  }));
  let response = await GET(request("users/me"), context("users", "me"));
  assert.equal(response.status, 502);
  assert.equal(response.headers.get("location"), null);
  mock.restoreAll();
  mock.method(globalThis, "fetch", async () => new Response("private details", { status: 500 }));
  response = await GET(request("users/me"), context("users", "me"));
  assert.equal(response.status, 500);
  assert.doesNotMatch(await response.text(), /private details/);
});

test("invalid backend configuration and production HTTP fail closed", async () => {
  const fetchMock = mock.method(globalThis, "fetch", async () => {
    throw new Error("unexpected");
  });
  try {
    for (const value of ["", "http://user:pass@example.test", "http://example.test/path", "file:///private"]) {
      process.env.BACKEND_API_URL = value;
      const response = await GET(request("users/me"), context("users", "me"));
      assert.equal(response.status, 502);
      assert.equal(response.headers.get("cache-control"), "no-store");
    }
    process.env.BACKEND_API_URL = "http://127.0.0.1:8000";
    process.env.NODE_ENV = "production";
    const response = await GET(request("users/me"), context("users", "me"));
    assert.equal(response.status, 502);
    assert.equal(fetchMock.mock.callCount(), 0);
  } finally {
    process.env.NODE_ENV = "test";
    process.env.BACKEND_API_URL = "http://127.0.0.1:8000";
  }
});
