export function getBackendHttpOrigin(): string | null {
  const configuredApi = process.env.NEXT_PUBLIC_BACKEND_API_URL?.trim();
  const configuredWs = process.env.NEXT_PUBLIC_BACKEND_WS_URL?.trim();
  const raw = configuredApi || configuredWs;
  if (!raw) return null;

  let parsed: URL;
  try {
    parsed = new URL(raw);
  } catch {
    return null;
  }

  let protocol = parsed.protocol;
  if (protocol === "wss:") protocol = "https:";
  else if (protocol === "ws:") protocol = "http:";

  if (protocol !== "https:" && protocol !== "http:") {
    return null;
  }
  if (process.env.NODE_ENV === "production" && protocol !== "https:") {
    return null;
  }
  if (parsed.username || parsed.password) {
    return null;
  }

  return `${protocol}//${parsed.host}`;
}

export const MAX_ATTACHMENT_BYTES = 10 * 1024 * 1024;

export const ALLOWED_ATTACHMENT_EXTENSIONS = new Set([
  ".jpg",
  ".jpeg",
  ".png",
  ".webp",
  ".gif",
  ".pdf",
  ".txt",
  ".docx",
  ".xlsx",
  ".pptx",
]);

export function formatFileSize(bytes: number): string {
  if (!Number.isFinite(bytes) || bytes < 0) return "0 B";
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
}

export function getFileExtension(filename: string): string {
  const base = filename.split(/[/\\]/).pop() ?? "";
  const dot = base.lastIndexOf(".");
  return dot > 0 ? base.slice(dot).toLowerCase() : "";
}
