"use client";

import Image from "next/image";
import { useState } from "react";
import { DEFAULT_GROUP_AVATAR, resolveUserAvatarUrl } from "./avatars";

export default function AvatarImage({
  src,
  name,
  size,
  isGroup = false,
  className,
  fallbackClassName,
  unoptimized = false,
}: {
  src: string | null | undefined;
  name: string;
  size: number;
  isGroup?: boolean;
  className?: string;
  fallbackClassName?: string;
  unoptimized?: boolean;
}) {
  const [failedSrc, setFailedSrc] = useState<string | null>(null);
  const resolvedSrc = isGroup
    ? (src?.trim() || DEFAULT_GROUP_AVATAR)
    : resolveUserAvatarUrl(src);
  const initial = (name.trim() || "?").slice(0, 1).toUpperCase();

  if (!resolvedSrc || failedSrc === resolvedSrc) {
    if (isGroup && resolvedSrc !== DEFAULT_GROUP_AVATAR && failedSrc !== DEFAULT_GROUP_AVATAR) {
      return (
        <Image
          src={DEFAULT_GROUP_AVATAR}
          alt=""
          width={size}
          height={size}
          className={className}
          onError={() => setFailedSrc(DEFAULT_GROUP_AVATAR)}
        />
      );
    }
    return <span className={fallbackClassName}>{initial}</span>;
  }

  const bypassOptimization =
    unoptimized || resolvedSrc.startsWith("blob:") || resolvedSrc.startsWith("/api/v1/");

  return (
    <Image
      src={resolvedSrc}
      alt=""
      width={size}
      height={size}
      className={className}
      unoptimized={bypassOptimization}
      onError={() => setFailedSrc(resolvedSrc)}
    />
  );
}
