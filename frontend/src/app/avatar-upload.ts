"use client";

import { getBackendHttpOrigin, getFileExtension } from "./chats/backend-origin";

export const MAX_AVATAR_BYTES = 5 * 1024 * 1024;

export const ALLOWED_AVATAR_MIME_BY_EXT: Readonly<Record<string, string>> = {
  ".jpg": "image/jpeg",
  ".jpeg": "image/jpeg",
  ".png": "image/png",
  ".webp": "image/webp",
};

export const ALLOWED_AVATAR_MIMES = new Set([
  "image/jpeg",
  "image/pjpeg",
  "image/png",
  "image/webp",
]);

export function resolveAvatarContentType(file: File): string | null {
  const mime = file.type.split(";")[0]?.trim().toLowerCase() ?? "";
  if (mime) {
    if (!ALLOWED_AVATAR_MIMES.has(mime)) return null;
    return mime === "image/pjpeg" ? "image/jpeg" : mime;
  }
  const ext = getFileExtension(file.name);
  return ALLOWED_AVATAR_MIME_BY_EXT[ext] ?? null;
}

export async function validateSelectedAvatarFile(
  file: File,
): Promise<{ ok: true; contentType: string; previewUrl: string } | { ok: false; error: string }> {
  if (file.size <= 0) {
    return { ok: false, error: "Selected image file is empty." };
  }
  if (file.size > MAX_AVATAR_BYTES) {
    return { ok: false, error: "Profile photo must be 5 MB or smaller." };
  }
  const contentType = resolveAvatarContentType(file);
  if (!contentType) {
    return { ok: false, error: "Unsupported format. Choose a JPEG, PNG, or WebP photo." };
  }

  const previewUrl = URL.createObjectURL(file);
  try {
    await new Promise<void>((resolve, reject) => {
      const probe = new window.Image();
      probe.onload = () => {
        if (probe.naturalWidth > 0 && probe.naturalHeight > 0) {
          resolve();
        } else {
          reject(new Error("Invalid image"));
        }
      };
      probe.onerror = () => reject(new Error("Unreadable image"));
      probe.src = previewUrl;
    });
    return { ok: true, contentType, previewUrl };
  } catch {
    URL.revokeObjectURL(previewUrl);
    return { ok: false, error: "Unable to read this image. Choose a valid JPEG, PNG, or WebP photo." };
  }
}

async function postTicketedBinaryUpload<T>({
  ticketEndpoint,
  ticketBody,
  uploadPath,
  file,
  getCsrfToken,
  refreshSession,
}: {
  ticketEndpoint: string;
  ticketBody: Record<string, unknown>;
  uploadPath: string;
  file: File;
  getCsrfToken: () => Promise<string>;
  refreshSession: () => Promise<unknown>;
}): Promise<T> {
  const backendOrigin = getBackendHttpOrigin();
  if (!backendOrigin) {
    throw new Error("Photo upload is unavailable in this environment.");
  }

  const csrfToken = await getCsrfToken();
  const ticketResponse = await fetch(ticketEndpoint, {
    method: "POST",
    headers: { "Content-Type": "application/json", "X-CSRF-Token": csrfToken },
    body: JSON.stringify(ticketBody),
  });
  if (ticketResponse.status === 401) {
    void refreshSession();
    throw new Error("Your session has expired. Please sign in again.");
  }
  if (ticketResponse.status === 403) {
    const body = (await ticketResponse.json().catch(() => null)) as { detail?: string } | null;
    throw new Error(body?.detail || "This request could not be verified. Refresh and try again.");
  }
  if (!ticketResponse.ok) {
    const body = (await ticketResponse.json().catch(() => null)) as { detail?: string } | null;
    throw new Error(body?.detail || "Unable to prepare photo upload.");
  }

  const ticketData = (await ticketResponse.json()) as { upload_ticket?: string };
  if (!ticketData.upload_ticket) {
    throw new Error("Unable to verify photo upload.");
  }

  const uploadResponse = await fetch(`${backendOrigin}${uploadPath}`, {
    method: "POST",
    headers: {
      "Content-Type": "application/octet-stream",
      "X-Upload-Ticket": ticketData.upload_ticket,
    },
    body: file,
  });
  if (uploadResponse.status === 401) {
    throw new Error("Upload authorization expired. Please try again.");
  }
  if (uploadResponse.status === 403) {
    const body = (await uploadResponse.json().catch(() => null)) as { detail?: string } | null;
    throw new Error(body?.detail || "You do not have permission to upload this photo.");
  }
  if (!uploadResponse.ok) {
    const body = (await uploadResponse.json().catch(() => null)) as { detail?: string } | null;
    throw new Error(body?.detail || "Photo upload failed. Please try again.");
  }

  return (await uploadResponse.json()) as T;
}

export async function uploadCustomAvatarFile({
  file,
  contentType,
  displayName,
  getCsrfToken,
  refreshSession,
}: {
  file: File;
  contentType: string;
  displayName?: string;
  getCsrfToken: () => Promise<string>;
  refreshSession: () => Promise<unknown>;
}): Promise<{ avatar_url?: string | null; profile_complete?: boolean }> {
  const ticketBody: Record<string, unknown> = {
    content_type: contentType,
    size_bytes: file.size,
  };
  if (displayName !== undefined) {
    ticketBody.display_name = displayName;
  }
  return postTicketedBinaryUpload({
    ticketEndpoint: "/api/v1/users/me/avatar/ticket",
    ticketBody,
    uploadPath: "/api/v1/users/me/avatar",
    file,
    getCsrfToken,
    refreshSession,
  });
}

export async function uploadStagedGroupAvatarFile({
  file,
  contentType,
  getCsrfToken,
  refreshSession,
}: {
  file: File;
  contentType: string;
  getCsrfToken: () => Promise<string>;
  refreshSession: () => Promise<unknown>;
}): Promise<{ staged_avatar_token: string; expires_in: number }> {
  return postTicketedBinaryUpload({
    ticketEndpoint: "/api/v1/conversations/groups/avatar/ticket",
    ticketBody: { content_type: contentType, size_bytes: file.size },
    uploadPath: "/api/v1/conversations/groups/avatar",
    file,
    getCsrfToken,
    refreshSession,
  });
}

export async function uploadExistingGroupAvatarFile({
  conversationId,
  file,
  contentType,
  name,
  getCsrfToken,
  refreshSession,
}: {
  conversationId: number | string;
  file: File;
  contentType: string;
  name?: string;
  getCsrfToken: () => Promise<string>;
  refreshSession: () => Promise<unknown>;
}): Promise<unknown> {
  const ticketBody: Record<string, unknown> = {
    content_type: contentType,
    size_bytes: file.size,
  };
  if (name !== undefined) {
    ticketBody.name = name;
  }
  return postTicketedBinaryUpload({
    ticketEndpoint: `/api/v1/conversations/${conversationId}/avatar/ticket`,
    ticketBody,
    uploadPath: `/api/v1/conversations/${conversationId}/avatar`,
    file,
    getCsrfToken,
    refreshSession,
  });
}
