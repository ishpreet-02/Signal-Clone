import assert from "node:assert/strict";
import { test } from "node:test";

import {
  ALLOWED_ATTACHMENT_EXTENSIONS,
  formatFileSize,
  getBackendHttpOrigin,
  getFileExtension,
  MAX_ATTACHMENT_BYTES,
} from "../src/app/chats/backend-origin.ts";
import { insertTextAtSelection } from "../src/app/chats/emoji-data.ts";

test("insertTextAtSelection preserves existing text, cursor, and emojis", () => {
  const first = insertTextAtSelection("Hello world", 5, 5, " 👋");
  assert.equal(first.nextText, "Hello 👋 world");
  assert.equal(first.nextCursor, 8);

  const emojiOnly = insertTextAtSelection("", 0, 0, "🎉");
  assert.equal(emojiOnly.nextText, "🎉");
  assert.equal(emojiOnly.nextCursor, 2);

  const combined = insertTextAtSelection("🎉", 2, 2, "🚀");
  assert.equal(combined.nextText, "🎉🚀");
  assert.equal(combined.nextCursor, 4);

  const capped = insertTextAtSelection("a".repeat(10000), 5, 5, "😀", 10000);
  assert.equal(capped.nextText.length, 10000);
});

test("attachment helper validates 10 MB limit, extensions, and production HTTPS", () => {
  assert.equal(MAX_ATTACHMENT_BYTES, 10 * 1024 * 1024);
  assert.equal(ALLOWED_ATTACHMENT_EXTENSIONS.has(".png"), true);
  assert.equal(ALLOWED_ATTACHMENT_EXTENSIONS.has(".pdf"), true);
  assert.equal(ALLOWED_ATTACHMENT_EXTENSIONS.has(".exe"), false);
  assert.equal(ALLOWED_ATTACHMENT_EXTENSIONS.has(".svg"), false);
  assert.equal(getFileExtension("C:\\fakepath\\Report.PDF"), ".pdf");
  assert.equal(formatFileSize(1536), "1.5 KB");

  const prevWs = process.env.NEXT_PUBLIC_BACKEND_WS_URL;
  const prevApi = process.env.NEXT_PUBLIC_BACKEND_API_URL;
  const prevEnv = process.env.NODE_ENV;
  try {
    delete process.env.NEXT_PUBLIC_BACKEND_API_URL;
    process.env.NEXT_PUBLIC_BACKEND_WS_URL = "wss://api.example.test/ws";
    process.env.NODE_ENV = "production";
    assert.equal(getBackendHttpOrigin(), "https://api.example.test");

    process.env.NEXT_PUBLIC_BACKEND_WS_URL = "ws://127.0.0.1:8000/ws";
    assert.equal(getBackendHttpOrigin(), null);

    process.env.NODE_ENV = "test";
    assert.equal(getBackendHttpOrigin(), "http://127.0.0.1:8000");
  } finally {
    process.env.NODE_ENV = prevEnv;
    if (prevWs === undefined) delete process.env.NEXT_PUBLIC_BACKEND_WS_URL;
    else process.env.NEXT_PUBLIC_BACKEND_WS_URL = prevWs;
    if (prevApi === undefined) delete process.env.NEXT_PUBLIC_BACKEND_API_URL;
    else process.env.NEXT_PUBLIC_BACKEND_API_URL = prevApi;
  }
});
