type RouteParameters = { params: Promise<{ path: string[] }> };

const allowedEndpoints: Record<string, readonly string[]> = {
  "auth/request-otp": ["POST"],
  "auth/verify-otp": ["POST"],
  "auth/csrf": ["GET"],
  "auth/logout": ["POST"],
  "auth/ws-ticket": ["POST"],
  "contacts": ["GET", "POST"],
  "users/search": ["GET"],
  "users/me": ["GET", "PATCH", "DELETE"],
  "users/me/delete-challenge": ["POST"],
  "users/me/avatar/ticket": ["POST"],
  "conversations": ["GET"],
  "conversations/direct": ["POST"],
  "conversations/groups": ["POST"],
  "conversations/groups/avatar/ticket": ["POST"],
  "conversations/read-all": ["POST"],
};

const forwardedHeaders = [
  "content-type",
  "accept",
  "cookie",
  "origin",
  "x-csrf-token",
] as const;

function errorResponse(status: number, detail: string): Response {
  return Response.json({ detail }, { status, headers: { "Cache-Control": "no-store" } });
}

function backendOrigin(): URL {
  const configured = process.env.BACKEND_API_URL;
  if (!configured) throw new Error("Backend URL is not configured");
  const url = new URL(configured);
  if (
    (url.protocol !== "https:" && url.protocol !== "http:") ||
    (process.env.NODE_ENV === "production" && url.protocol !== "https:") ||
    url.username ||
    url.password ||
    url.pathname !== "/" ||
    url.search ||
    url.hash
  ) {
    throw new Error("Invalid backend URL");
  }
  return url;
}

async function proxy(request: Request, context: RouteParameters): Promise<Response> {
  const { path } = await context.params;
  const requestUrl = new URL(request.url);
  if (
    !Array.isArray(path) ||
    path.some((segment) => !/^[a-z0-9-]+$/.test(segment)) ||
    requestUrl.pathname.includes("%") ||
    requestUrl.pathname.includes("\\")
  ) {
    return errorResponse(404, "Endpoint not found.");
  }

  const endpoint = path.join("/");
  const conversationIdPath = path.length === 2 && path[0] === "conversations" &&
    /^[1-9][0-9]*$/.test(path[1]) && Number.isSafeInteger(Number(path[1]));
  const messagePath = path.length === 3 && path[0] === "conversations" &&
    /^[1-9][0-9]*$/.test(path[1]) && Number.isSafeInteger(Number(path[1])) &&
    path[2] === "messages";
  const receiptPath = path.length === 3 && path[0] === "conversations" &&
    /^[1-9][0-9]*$/.test(path[1]) && Number.isSafeInteger(Number(path[1])) &&
    path[2] === "receipts";
  const messageRequestPath = path.length === 4 && path[0] === "conversations" &&
    /^[1-9][0-9]*$/.test(path[1]) && Number.isSafeInteger(Number(path[1])) &&
    path[2] === "request" && ["accept", "block"].includes(path[3]);
  const unblockPath = path.length === 3 && path[0] === "conversations" &&
    /^[1-9][0-9]*$/.test(path[1]) && Number.isSafeInteger(Number(path[1])) &&
    path[2] === "unblock";
  const clearPath = path.length === 3 && path[0] === "conversations" &&
    /^[1-9][0-9]*$/.test(path[1]) && Number.isSafeInteger(Number(path[1])) &&
    path[2] === "clear";
  const attachmentUploadTicketPath = path.length === 4 && path[0] === "conversations" &&
    /^[1-9][0-9]*$/.test(path[1]) && Number.isSafeInteger(Number(path[1])) &&
    path[2] === "attachments" && path[3] === "ticket";
  const attachmentDownloadTicketPath = path.length === 3 && path[0] === "attachments" &&
    /^[1-9][0-9]*$/.test(path[1]) && Number.isSafeInteger(Number(path[1])) &&
    path[2] === "ticket";
  const customAvatarPath = path.length === 3 && path[0] === "users" &&
    path[1] === "avatars" && /^[0-9a-f]{32}$/.test(path[2]);
  const groupAvatarTicketPath = path.length === 4 && path[0] === "conversations" &&
    /^[1-9][0-9]*$/.test(path[1]) && Number.isSafeInteger(Number(path[1])) &&
    path[2] === "avatar" && path[3] === "ticket";
  const customGroupAvatarPath = path.length === 3 && path[0] === "conversations" &&
    path[1] === "avatars" && /^[0-9a-f]{32}$/.test(path[2]);
  const groupMembersPath = path.length === 3 && path[0] === "conversations" &&
    /^[1-9][0-9]*$/.test(path[1]) && Number.isSafeInteger(Number(path[1])) &&
    path[2] === "members";
  const groupMemberPath = path.length === 4 && path[0] === "conversations" &&
    /^[1-9][0-9]*$/.test(path[1]) && Number.isSafeInteger(Number(path[1])) &&
    path[2] === "members" && /^[1-9][0-9]*$/.test(path[3]) &&
    Number.isSafeInteger(Number(path[3]));
  const groupLeavePath = path.length === 3 && path[0] === "conversations" &&
    /^[1-9][0-9]*$/.test(path[1]) && Number.isSafeInteger(Number(path[1])) &&
    path[2] === "leave";
  const allowedMethods = Object.hasOwn(allowedEndpoints, endpoint)
    ? allowedEndpoints[endpoint]
    : conversationIdPath ? ["GET", "PATCH"] : messagePath ? ["GET", "POST"]
      : receiptPath || messageRequestPath || unblockPath || clearPath || attachmentUploadTicketPath || attachmentDownloadTicketPath || groupAvatarTicketPath ? ["POST"] : undefined;
  const methods = allowedMethods ?? (groupMembersPath ? ["GET", "POST"] : groupMemberPath ? ["DELETE"] : groupLeavePath ? ["POST"] : customAvatarPath || customGroupAvatarPath ? ["GET"] : undefined);
  if (!methods) return errorResponse(404, "Endpoint not found.");
  if (!methods.includes(request.method)) {
    return errorResponse(405, "Method not allowed.");
  }

  let origin: URL;
  try {
    origin = backendOrigin();
  } catch {
    return errorResponse(502, "Backend service unavailable.");
  }
  const upstreamUrl = new URL(`/api/v1/${endpoint}`, origin);
  upstreamUrl.search = requestUrl.search;
  if (upstreamUrl.origin !== origin.origin) {
    return errorResponse(404, "Endpoint not found.");
  }

  const headers = new Headers();
  for (const name of forwardedHeaders) {
    const value = request.headers.get(name);
    if (value !== null) headers.set(name, value);
  }

  const signal = AbortSignal.timeout(10_000);
  try {
    const upstream = await fetch(upstreamUrl, {
      method: request.method,
      headers,
      body: request.method === "GET" ? undefined : await request.arrayBuffer(),
      cache: "no-store",
      redirect: "manual",
      signal,
    });

    if (upstream.status >= 300 && upstream.status < 400) {
      return errorResponse(502, "Backend service returned an unexpected redirect.");
    }
    if (upstream.status >= 500) {
      return errorResponse(upstream.status, "Backend service unavailable.");
    }

    const responseHeaders = new Headers({
      "Cache-Control":
        (customAvatarPath || customGroupAvatarPath) && upstream.ok
          ? (upstream.headers.get("cache-control") ?? "private, max-age=31536000, immutable")
          : "no-store",
    });
    for (const name of ["content-type", "retry-after", "x-content-type-options"]) {
      const value = upstream.headers.get(name);
      if (value !== null) responseHeaders.set(name, value);
    }
    if (typeof upstream.headers.getSetCookie !== "function") {
      if (upstream.headers.has("set-cookie")) {
        return errorResponse(502, "Backend service unavailable.");
      }
    } else {
      for (const cookie of upstream.headers.getSetCookie()) {
        responseHeaders.append("Set-Cookie", cookie);
      }
    }

    const body = upstream.status === 204 || upstream.status === 205
      ? null
      : await upstream.arrayBuffer();
    return new Response(body, { status: upstream.status, headers: responseHeaders });
  } catch (error) {
    if (
      (error instanceof Error && error.name === "TimeoutError") ||
      (signal.aborted && signal.reason?.name === "TimeoutError")
    ) {
      return errorResponse(504, "Backend service timed out.");
    }
    return errorResponse(502, "Backend service unavailable.");
  }
}

export const GET = proxy;
export const POST = proxy;
export const PATCH = proxy;
export const PUT = proxy;
export const DELETE = proxy;
export const HEAD = proxy;
export const OPTIONS = proxy;
