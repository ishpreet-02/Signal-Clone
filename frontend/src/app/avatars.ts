const USER_AVATAR_NUMBERS = [
  1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 17, 18, 19, 20, 21, 23,
] as const;

export const USER_AVATARS: readonly string[] = USER_AVATAR_NUMBERS.map(
  (number) => `/avatars/avatar-${String(number).padStart(2, "0")}.webp`,
);

export const GROUP_AVATARS: readonly string[] = Array.from(
  { length: 8 },
  (_, index) => `/avatars/avatar-${String(index + 1).padStart(2, "0")}.svg`,
);

export const DEFAULT_GROUP_AVATAR = "/avatars/group-default.svg";

export const LEGACY_USER_AVATAR_MAP: Readonly<Record<string, string>> = Object.fromEntries(
  GROUP_AVATARS.map((legacyPath, index) => [legacyPath, USER_AVATARS[index]!]),
);

export const RETIRED_USER_AVATAR_FALLBACKS: Readonly<Record<string, string>> = {
  "/avatars/avatar-14.webp": "/avatars/avatar-12.webp",
  "/avatars/avatar-15.webp": "/avatars/avatar-13.webp",
  "/avatars/avatar-16.webp": "/avatars/avatar-18.webp",
  "/avatars/avatar-22.webp": "/avatars/avatar-20.webp",
  "/avatars/avatar-24.webp": "/avatars/avatar-23.webp",
};

/**
 * Resolve stored user avatar paths so existing accounts with legacy cartoon
 * SVG identifiers or retired WebP IDs display an active realistic portrait
 * without altering database records or custom user-uploaded URLs.
 */
export function resolveUserAvatarUrl(avatarUrl: string | null | undefined): string | null {
  if (!avatarUrl) return null;
  const trimmed = avatarUrl.trim();
  if (!trimmed) return null;
  return LEGACY_USER_AVATAR_MAP[trimmed] ?? RETIRED_USER_AVATAR_FALLBACKS[trimmed] ?? trimmed;
}

export function isCustomUserAvatarUrl(avatarUrl: string | null | undefined): boolean {
  if (!avatarUrl) return false;
  return /^\/api\/v1\/users\/avatars\/[0-9a-f]{32}$/.test(avatarUrl.trim());
}

export function isCustomGroupAvatarUrl(avatarUrl: string | null | undefined): boolean {
  if (!avatarUrl) return false;
  return /^\/api\/v1\/conversations\/avatars\/[0-9a-f]{32}$/.test(avatarUrl.trim());
}

export function isSelectableUserAvatar(avatarUrl: string | null | undefined): boolean {
  const resolved = resolveUserAvatarUrl(avatarUrl);
  return resolved !== null && USER_AVATARS.includes(resolved);
}
