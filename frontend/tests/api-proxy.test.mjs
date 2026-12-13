import assert from "node:assert/strict";
import { mock, test } from "node:test";

import { DELETE, GET, PATCH, POST } from "../src/app/api/v1/[...path]/route.ts";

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

test("contacts and conversation creation use the restricted allowlist", async () => {
  const seen = [];
  mock.method(globalThis, "fetch", async (url, init) => {
    seen.push({ url: url.href, method: init.method, origin: init.headers.get("origin"), csrf: init.headers.get("x-csrf-token") });
    return Response.json({ id: 12 });
  });
  const contactsResponse = await GET(
    request("contacts?search=Bea"),
    context("contacts"),
  );
  assert.equal(contactsResponse.status, 200);
  const createResponse = await POST(
    request("conversations/direct", "POST", {
      headers: { Origin: "http://frontend.test", "X-CSRF-Token": "token" },
      body: '{"participant_user_id":2}',
    }),
    context("conversations", "direct"),
  );
  assert.equal(createResponse.status, 200);
  assert.deepEqual(seen.map(({ url, method }) => ({ url, method })), [
    { url: "http://127.0.0.1:8000/api/v1/contacts?search=Bea", method: "GET" },
    { url: "http://127.0.0.1:8000/api/v1/conversations/direct", method: "POST" },
  ]);
  assert.equal(seen[1].origin, "http://frontend.test");
  assert.equal(seen[1].csrf, "token");
});

test("conversation IDs allow only positive decimal GET paths", async () => {
  const fetchMock = mock.method(globalThis, "fetch", async () => Response.json({ id: 12 }));
  const response = await GET(request("conversations/12"), context("conversations", "12"));
  assert.equal(response.status, 200);
  assert.equal(fetchMock.mock.calls[0].arguments[0].href, "http://127.0.0.1:8000/api/v1/conversations/12");
  for (const value of ["0", "01", "-1", "1.2", "9007199254740992", "me"]) {
    const rejected = await GET(request("untrusted"), context("conversations", value));
    assert.equal(rejected.status, 404);
  }
  const rejectedMethod = await POST(
    request("conversations/12", "POST", { body: "{}" }),
    context("conversations", "12"),
  );
  assert.equal(rejectedMethod.status, 405);
  assert.equal(fetchMock.mock.callCount(), 1);
});

test("message retrieval and submission paths plus WS ticket have explicit methods", async () => {
  const seen = [];
  mock.method(globalThis, "fetch", async (url, init) => {
    seen.push({ url: url.href, method: init.method, csrf: init.headers.get("x-csrf-token") });
    return Response.json({ ok: true });
  });
  const history = await GET(request("conversations/12/messages?limit=25"), context("conversations", "12", "messages"));
  const send = await POST(request("conversations/12/messages", "POST", {
    headers: { Origin: "http://frontend.test", "X-CSRF-Token": "token" }, body: "{}",
  }), context("conversations", "12", "messages"));
  const ticket = await POST(request("auth/ws-ticket", "POST", {
    headers: { Origin: "http://frontend.test", "X-CSRF-Token": "token" }, body: "{}",
  }), context("auth", "ws-ticket"));
  const receipt = await POST(request("conversations/12/receipts", "POST", {
    headers: { Origin: "http://frontend.test", "X-CSRF-Token": "token" }, body: "{}",
  }), context("conversations", "12", "receipts"));
  assert.equal(history.status, 200);
  assert.equal(send.status, 200);
  assert.equal(ticket.status, 200);
  assert.equal(receipt.status, 200);
  assert.deepEqual(seen.map(({ url, method }) => ({ url, method })), [
    { url: "http://127.0.0.1:8000/api/v1/conversations/12/messages?limit=25", method: "GET" },
    { url: "http://127.0.0.1:8000/api/v1/conversations/12/messages", method: "POST" },
    { url: "http://127.0.0.1:8000/api/v1/auth/ws-ticket", method: "POST" },
    { url: "http://127.0.0.1:8000/api/v1/conversations/12/receipts", method: "POST" },
  ]);
  assert.equal(seen[1].csrf, "token");
  assert.equal(seen[2].csrf, "token");
  const rejected = await POST(request("conversations/12/messages/admin", "POST", { body: "{}" }), context("conversations", "12", "messages", "admin"));
  assert.equal(rejected.status, 404);
});

test("message request actions allow only accept and block POST paths", async () => {
  const seen = [];
  mock.method(globalThis, "fetch", async (url, init) => {
    seen.push({ url: url.href, method: init.method });
    return Response.json({ message_request_status: "accepted" });
  });
  const accepted = await POST(request("conversations/12/request/accept", "POST", {
    headers: { Origin: "http://frontend.test", "X-CSRF-Token": "token" },
  }), context("conversations", "12", "request", "accept"));
  const blocked = await POST(request("conversations/12/request/block", "POST", {
    headers: { Origin: "http://frontend.test", "X-CSRF-Token": "token" },
  }), context("conversations", "12", "request", "block"));
  const unblocked = await POST(request("conversations/12/unblock", "POST", {
    headers: { Origin: "http://frontend.test", "X-CSRF-Token": "token" },
  }), context("conversations", "12", "unblock"));
  assert.equal(accepted.status, 200);
  assert.equal(blocked.status, 200);
  assert.equal(unblocked.status, 200);
  assert.deepEqual(seen, [
    { url: "http://127.0.0.1:8000/api/v1/conversations/12/request/accept", method: "POST" },
    { url: "http://127.0.0.1:8000/api/v1/conversations/12/request/block", method: "POST" },
    { url: "http://127.0.0.1:8000/api/v1/conversations/12/unblock", method: "POST" },
  ]);
  const invalidAction = await POST(request("untrusted", "POST"), context("conversations", "12", "request", "report"));
  const wrongMethod = await GET(request("untrusted"), context("conversations", "12", "request", "accept"));
  const wrongUnblockMethod = await GET(request("untrusted"), context("conversations", "12", "unblock"));
  assert.equal(invalidAction.status, 404);
  assert.equal(wrongMethod.status, 405);
  assert.equal(wrongUnblockMethod.status, 405);
});

test("group creation and administration proxy only approved methods", async () => {
  const seen = [];
  mock.method(globalThis, "fetch", async (url, init) => {
    seen.push({ url: url.href, method: init.method });
    return Response.json({ ok: true });
  });
  const responses = [];
  responses.push(await POST(request("conversations/groups", "POST", { body: "{}" }), context("conversations", "groups")));
  responses.push(await GET(request("conversations/12/members"), context("conversations", "12", "members")));
  responses.push(await POST(request("conversations/12/members", "POST", { body: "{}" }), context("conversations", "12", "members")));
  responses.push(await DELETE(request("conversations/12/members/3", "DELETE"), context("conversations", "12", "members", "3")));
  responses.push(await POST(request("conversations/12/leave", "POST", { body: "{}" }), context("conversations", "12", "leave")));
  responses.push(await POST(request("conversations/12/clear", "POST", { body: "{}" }), context("conversations", "12", "clear")));
  responses.push(await PATCH(request("conversations/12", "PATCH", { body: "{}" }), context("conversations", "12")));
  assert.ok(responses.every((response) => response.status === 200));
  assert.deepEqual(seen, [
    { url: "http://127.0.0.1:8000/api/v1/conversations/groups", method: "POST" },
    { url: "http://127.0.0.1:8000/api/v1/conversations/12/members", method: "GET" },
    { url: "http://127.0.0.1:8000/api/v1/conversations/12/members", method: "POST" },
    { url: "http://127.0.0.1:8000/api/v1/conversations/12/members/3", method: "DELETE" },
    { url: "http://127.0.0.1:8000/api/v1/conversations/12/leave", method: "POST" },
    { url: "http://127.0.0.1:8000/api/v1/conversations/12/clear", method: "POST" },
    { url: "http://127.0.0.1:8000/api/v1/conversations/12", method: "PATCH" },
  ]);
  const rejected = await POST(request("conversations/12/members/3", "POST"), context("conversations", "12", "members", "3"));
  assert.equal(rejected.status, 405);
  const rejectedClear = await GET(request("conversations/12/clear"), context("conversations", "12", "clear"));
  assert.equal(rejectedClear.status, 405);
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

test("account deletion challenge and DELETE users/me proxy securely", async () => {
  const seen = [];
  mock.method(globalThis, "fetch", async (url, init) => {
    seen.push({
      url: url.href,
      method: init.method,
      csrf: init.headers.get("x-csrf-token"),
      body: init.body ? new TextDecoder().decode(init.body) : null,
    });
    if (url.pathname.endsWith("/delete-challenge")) {
      return Response.json({ challenge_id: "c-1", expires_in: 300 });
    }
    return new Response(null, {
      status: 204,
      headers: { "Set-Cookie": "signal_session=; Path=/; Max-Age=0; HttpOnly; SameSite=Lax" },
    });
  });

  const ch = await POST(
    request("users/me/delete-challenge", "POST", {
      headers: { Origin: "http://frontend.test", "X-CSRF-Token": "tok" },
    }),
    context("users", "me", "delete-challenge"),
  );
  assert.equal(ch.status, 200);

  const del = await DELETE(
    request("users/me", "DELETE", {
      headers: {
        Origin: "http://frontend.test",
        "Content-Type": "application/json",
        "X-CSRF-Token": "tok",
      },
      body: JSON.stringify({ confirmation: "DELETE", challenge_id: "c-1", otp: "123456" }),
    }),
    context("users", "me"),
  );
  assert.equal(del.status, 204);
  assert.match(del.headers.get("set-cookie") ?? "", /Max-Age=0/);
  assert.deepEqual(seen, [
    {
      url: "http://127.0.0.1:8000/api/v1/users/me/delete-challenge",
      method: "POST",
      csrf: "tok",
      body: "",
    },
    {
      url: "http://127.0.0.1:8000/api/v1/users/me",
      method: "DELETE",
      csrf: "tok",
      body: '{"confirmation":"DELETE","challenge_id":"c-1","otp":"123456"}',
    },
  ]);

  const badMethod = await GET(request("users/me/delete-challenge"), context("users", "me", "delete-challenge"));
  assert.equal(badMethod.status, 405);
});

test("attachment upload and download ticket paths allow only POST", async () => {
  const seen = [];
  mock.method(globalThis, "fetch", async (url, init) => {
    seen.push({ url: url.href, method: init.method });
    return Response.json({ ok: true });
  });

  const up = await POST(
    request("conversations/12/attachments/ticket", "POST", {
      headers: { Origin: "http://frontend.test", "X-CSRF-Token": "tok" },
      body: "{}",
    }),
    context("conversations", "12", "attachments", "ticket"),
  );
  const down = await POST(
    request("attachments/99/ticket", "POST", {
      headers: { Origin: "http://frontend.test", "X-CSRF-Token": "tok" },
    }),
    context("attachments", "99", "ticket"),
  );
  assert.equal(up.status, 200);
  assert.equal(down.status, 200);
  assert.deepEqual(seen, [
    { url: "http://127.0.0.1:8000/api/v1/conversations/12/attachments/ticket", method: "POST" },
    { url: "http://127.0.0.1:8000/api/v1/attachments/99/ticket", method: "POST" },
  ]);

  assert.equal(
    (await GET(request("conversations/12/attachments/ticket"), context("conversations", "12", "attachments", "ticket"))).status,
    405,
  );
  assert.equal(
    (await GET(request("attachments/99/ticket"), context("attachments", "99", "ticket"))).status,
    405,
  );
});

test("custom avatar ticket, custom avatar image GET, and read-all routes enforce proxy allowlist", async () => {
  const seen = [];
  const validHex = "a".repeat(32);
  mock.method(globalThis, "fetch", async (url, init) => {
    seen.push({ url: url.href, method: init.method });
    if (url.pathname.endsWith(`/avatars/${validHex}`)) {
      return new Response(new Uint8Array([1, 2, 3]), {
        status: 200,
        headers: {
          "Content-Type": "image/webp",
          "Cache-Control": "private, max-age=31536000, immutable",
          "X-Content-Type-Options": "nosniff",
        },
      });
    }
    return Response.json({ ok: true });
  });

  const ticketRes = await POST(
    request("users/me/avatar/ticket", "POST", {
      headers: { Origin: "http://frontend.test", "X-CSRF-Token": "tok" },
      body: '{"content_type":"image/png","size_bytes":100}',
    }),
    context("users", "me", "avatar", "ticket"),
  );
  assert.equal(ticketRes.status, 200);

  const avatarRes = await GET(
    request(`users/avatars/${validHex}`),
    context("users", "avatars", validHex),
  );
  assert.equal(avatarRes.status, 200);
  assert.equal(avatarRes.headers.get("content-type"), "image/webp");
  assert.equal(avatarRes.headers.get("cache-control"), "private, max-age=31536000, immutable");
  assert.equal(avatarRes.headers.get("x-content-type-options"), "nosniff");

  const readAllRes = await POST(
    request("conversations/read-all", "POST", {
      headers: { Origin: "http://frontend.test", "X-CSRF-Token": "tok" },
    }),
    context("conversations", "read-all"),
  );
  assert.equal(readAllRes.status, 200);

  assert.deepEqual(seen, [
    { url: "http://127.0.0.1:8000/api/v1/users/me/avatar/ticket", method: "POST" },
    { url: `http://127.0.0.1:8000/api/v1/users/avatars/${validHex}`, method: "GET" },
    { url: "http://127.0.0.1:8000/api/v1/conversations/read-all", method: "POST" },
  ]);

  assert.equal(
    (await GET(request("users/me/avatar/ticket"), context("users", "me", "avatar", "ticket"))).status,
    405,
  );
  assert.equal(
    (await POST(request(`users/avatars/${validHex}`, "POST"), context("users", "avatars", validHex))).status,
    405,
  );
  assert.equal(
    (await GET(request("users/avatars/not-valid-hex"), context("users", "avatars", "not-valid-hex"))).status,
    404,
  );
  assert.equal(
    (await GET(request("conversations/read-all"), context("conversations", "read-all"))).status,
    405,
  );
});

test("custom group avatar ticket and image GET routes enforce proxy allowlist", async () => {
  const seen = [];
  const validHex = "b".repeat(32);
  mock.method(globalThis, "fetch", async (url, init) => {
    seen.push({ url: url.href, method: init.method });
    if (url.pathname.endsWith(`/conversations/avatars/${validHex}`)) {
      return new Response(new Uint8Array([1, 2, 3]), {
        status: 200,
        headers: {
          "Content-Type": "image/webp",
          "Cache-Control": "private, max-age=31536000, immutable",
          "X-Content-Type-Options": "nosniff",
        },
      });
    }
    return Response.json({ ok: true });
  });

  assert.equal(
    (
      await POST(
        request("conversations/groups/avatar/ticket", "POST", {
          headers: { Origin: "http://frontend.test", "X-CSRF-Token": "tok" },
          body: '{"content_type":"image/png","size_bytes":100}',
        }),
        context("conversations", "groups", "avatar", "ticket"),
      )
    ).status,
    200,
  );
  assert.equal(
    (
      await POST(
        request("conversations/7/avatar/ticket", "POST", {
          headers: { Origin: "http://frontend.test", "X-CSRF-Token": "tok" },
          body: '{"content_type":"image/webp","size_bytes":200}',
        }),
        context("conversations", "7", "avatar", "ticket"),
      )
    ).status,
    200,
  );
  const groupImg = await GET(
    request(`conversations/avatars/${validHex}`),
    context("conversations", "avatars", validHex),
  );
  assert.equal(groupImg.status, 200);
  assert.equal(groupImg.headers.get("cache-control"), "private, max-age=31536000, immutable");
  assert.equal(groupImg.headers.get("x-content-type-options"), "nosniff");

  assert.deepEqual(seen, [
    { url: "http://127.0.0.1:8000/api/v1/conversations/groups/avatar/ticket", method: "POST" },
    { url: "http://127.0.0.1:8000/api/v1/conversations/7/avatar/ticket", method: "POST" },
    { url: `http://127.0.0.1:8000/api/v1/conversations/avatars/${validHex}`, method: "GET" },
  ]);

  assert.equal(
    (await GET(request("conversations/groups/avatar/ticket"), context("conversations", "groups", "avatar", "ticket"))).status,
    405,
  );
  assert.equal(
    (await GET(request("conversations/7/avatar/ticket"), context("conversations", "7", "avatar", "ticket"))).status,
    405,
  );
  assert.equal(
    (await POST(request(`conversations/avatars/${validHex}`, "POST"), context("conversations", "avatars", validHex))).status,
    405,
  );
  assert.equal(
    (await GET(request("conversations/avatars/not-valid-hex"), context("conversations", "avatars", "not-valid-hex"))).status,
    404,
  );
});
