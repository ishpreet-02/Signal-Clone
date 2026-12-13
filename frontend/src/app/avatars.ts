export const USER_AVATARS: readonly string[] = Array.from(
  { length: 24 },
  (_, index) => `/avatars/avatar-${String(index + 1).padStart(2, "0")}.webp`,
);

export const GROUP_AVATARS: readonly string[] = Array.from(
  { length: 8 },
  (_, index) => `/avatars/avatar-${String(index + 1).padStart(2, "0")}.svg`,
);

export const DEFAULT_GROUP_AVATAR = "/avatars/group-default.svg";

export const LEGACY_USER_AVATAR_MAP: Readonly<Record<string, string>> = Object.fromEntries(
  GROUP_AVATARS.map((legacyPath, index) => [legacyPath, USER_AVATARS[index]!]),
);

/**
 * Resolve stored user avatar paths so existing accounts with legacy cartoon
 * SVG identifiers display the matching realistic portrait without altering
 * database records or custom user-uploaded URLs.
 */
export function resolveUserAvatarUrl(avatarUrl: string | null | undefined): string | null {
  if (!avatarUrl) return null;
  const trimmed = avatarUrl.trim();
  if (!trimmed) return null;
  return LEGACY_USER_AVATAR_MAP[trimmed] ?? trimmed;
}

export function isSelectableUserAvatar(avatarUrl: string | null | undefined): boolean {
  const resolved = resolveUserAvatarUrl(avatarUrl);
  return resolved !== null && USER_AVATARS.includes(resolved);
}
