import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import test from "node:test";
import {
  DEFAULT_GROUP_AVATAR,
  GROUP_AVATARS,
  LEGACY_USER_AVATAR_MAP,
  USER_AVATARS,
  isSelectableUserAvatar,
  resolveUserAvatarUrl,
} from "../src/app/avatars.ts";

test("avatar catalog provides 24 unique realistic portraits and preserves 8 group SVGs", () => {
  assert.equal(USER_AVATARS.length, 24);
  assert.equal(new Set(USER_AVATARS).size, 24);
  assert.equal(GROUP_AVATARS.length, 8);
  assert.equal(DEFAULT_GROUP_AVATAR, "/avatars/group-default.svg");

  const avatarsDir = path.resolve(import.meta.dirname, "../public/avatars");
  for (const avatar of USER_AVATARS) {
    assert.match(avatar, /^\/avatars\/avatar-(0[1-9]|1\d|2[0-4])\.webp$/);
    const filePath = path.join(avatarsDir, path.basename(avatar));
    assert.equal(fs.existsSync(filePath), true, `Missing local asset ${filePath}`);
    assert.ok(fs.statSync(filePath).size > 1024, `Asset too small: ${filePath}`);
  }
  for (const groupAvatar of [...GROUP_AVATARS, DEFAULT_GROUP_AVATAR]) {
    const filePath = path.join(avatarsDir, path.basename(groupAvatar));
    assert.equal(fs.existsSync(filePath), true, `Missing group asset ${filePath}`);
  }
});

test("resolveUserAvatarUrl maps legacy SVG avatars cleanly without altering new or custom URLs", () => {
  for (let i = 1; i <= 8; i += 1) {
    const padded = String(i).padStart(2, "0");
    assert.equal(
      resolveUserAvatarUrl(`/avatars/avatar-${padded}.svg`),
      `/avatars/avatar-${padded}.webp`,
    );
    assert.equal(LEGACY_USER_AVATAR_MAP[`/avatars/avatar-${padded}.svg`], `/avatars/avatar-${padded}.webp`);
    assert.equal(isSelectableUserAvatar(`/avatars/avatar-${padded}.svg`), true);
  }
  assert.equal(resolveUserAvatarUrl("/avatars/avatar-19.webp"), "/avatars/avatar-19.webp");
  assert.equal(resolveUserAvatarUrl("https://cdn.example.test/custom.jpg"), "https://cdn.example.test/custom.jpg");
  assert.equal(isSelectableUserAvatar("https://cdn.example.test/custom.jpg"), false);
  assert.equal(resolveUserAvatarUrl(null), null);
  assert.equal(resolveUserAvatarUrl("   "), null);
});
