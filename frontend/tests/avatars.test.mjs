import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import test from "node:test";
import {
  DEFAULT_GROUP_AVATAR,
  GROUP_AVATARS,
  LEGACY_USER_AVATAR_MAP,
  RETIRED_USER_AVATAR_FALLBACKS,
  USER_AVATARS,
  isCustomGroupAvatarUrl,
  isCustomUserAvatarUrl,
  isSelectableUserAvatar,
  resolveUserAvatarUrl,
} from "../src/app/avatars.ts";

test("avatar catalog provides 19 active realistic portraits with local files and preserves 8 group SVGs", () => {
  assert.equal(USER_AVATARS.length, 19);
  assert.equal(new Set(USER_AVATARS).size, 19);
  for (const retired of [14, 15, 16, 22, 24]) {
    assert.equal(USER_AVATARS.includes(`/avatars/avatar-${retired}.webp`), false);
  }
  assert.equal(GROUP_AVATARS.length, 8);
  assert.equal(DEFAULT_GROUP_AVATAR, "/avatars/group-default.svg");

  const avatarsDir = path.resolve(import.meta.dirname, "../public/avatars");
  for (const avatar of USER_AVATARS) {
    assert.match(avatar, /^\/avatars\/avatar-(0[1-9]|1[0-3]|1[7-9]|20|21|23)\.webp$/);
    const filePath = path.join(avatarsDir, path.basename(avatar));
    assert.equal(fs.existsSync(filePath), true, `Missing local asset ${filePath}`);
    assert.ok(fs.statSync(filePath).size > 1024, `Asset too small: ${filePath}`);
  }
  for (const groupAvatar of [...GROUP_AVATARS, DEFAULT_GROUP_AVATAR]) {
    const filePath = path.join(avatarsDir, path.basename(groupAvatar));
    assert.equal(fs.existsSync(filePath), true, `Missing group asset ${filePath}`);
  }
});

test("resolveUserAvatarUrl maps legacy SVG and retired WebP avatars cleanly without altering active or custom URLs", () => {
  for (let i = 1; i <= 8; i += 1) {
    const padded = String(i).padStart(2, "0");
    assert.equal(
      resolveUserAvatarUrl(`/avatars/avatar-${padded}.svg`),
      `/avatars/avatar-${padded}.webp`,
    );
    assert.equal(LEGACY_USER_AVATAR_MAP[`/avatars/avatar-${padded}.svg`], `/avatars/avatar-${padded}.webp`);
    assert.equal(isSelectableUserAvatar(`/avatars/avatar-${padded}.svg`), true);
  }
  for (const retired of [14, 15, 16, 22, 24]) {
    const retiredPath = `/avatars/avatar-${retired}.webp`;
    const resolved = resolveUserAvatarUrl(retiredPath);
    assert.equal(resolved, RETIRED_USER_AVATAR_FALLBACKS[retiredPath]);
    assert.equal(USER_AVATARS.includes(resolved), true);
    assert.equal(isSelectableUserAvatar(retiredPath), true);
  }
  assert.equal(resolveUserAvatarUrl("/avatars/avatar-19.webp"), "/avatars/avatar-19.webp");
  assert.equal(resolveUserAvatarUrl("https://cdn.example.test/custom.jpg"), "https://cdn.example.test/custom.jpg");
  assert.equal(isSelectableUserAvatar("https://cdn.example.test/custom.jpg"), false);
  assert.equal(resolveUserAvatarUrl(null), null);
  assert.equal(resolveUserAvatarUrl("   "), null);

  const customUrl = `/api/v1/users/avatars/${"f".repeat(32)}`;
  assert.equal(isCustomUserAvatarUrl(customUrl), true);
  assert.equal(resolveUserAvatarUrl(customUrl), customUrl);
  assert.equal(isCustomUserAvatarUrl("/api/v1/users/avatars/bad-id"), false);
  assert.equal(isCustomUserAvatarUrl("https://evil.test/avatar.webp"), false);

  const customGroupUrl = `/api/v1/conversations/avatars/${"a".repeat(32)}`;
  assert.equal(isCustomGroupAvatarUrl(customGroupUrl), true);
  assert.equal(isCustomGroupAvatarUrl("/api/v1/conversations/avatars/bad-id"), false);
  assert.equal(isCustomGroupAvatarUrl(customUrl), false);
});
