"use client";

import Image from "next/image";
import { type ReactNode, useCallback, useEffect, useId, useState } from "react";
import { useAuth } from "@/auth/auth-provider";
import { formatFileSize, getBackendHttpOrigin } from "./backend-origin";
import { DialogFrame } from "./conversation-dialogs";
import type { MessageAttachment } from "./conversation-types";

async function fetchAttachmentBlob(
  attachmentId: number,
  getCsrfToken: () => Promise<string>,
  onUnauthorized: () => void,
): Promise<Blob> {
  const origin = getBackendHttpOrigin();
  if (!origin) {
    throw new Error("Attachment backend URL is not configured.");
  }
  const csrf = await getCsrfToken();
  const ticketResponse = await fetch(`/api/v1/attachments/${attachmentId}/ticket`, {
    method: "POST",
    headers: { "X-CSRF-Token": csrf },
  });
  if (ticketResponse.status === 401) {
    onUnauthorized();
    throw new Error("Your session has expired.");
  }
  if (!ticketResponse.ok) {
    const body = (await ticketResponse.json().catch(() => null)) as { detail?: string } | null;
    throw new Error(body?.detail || "Unable to load this attachment.");
  }
  const ticketPayload = (await ticketResponse.json()) as { download_ticket?: string };
  if (!ticketPayload.download_ticket) {
    throw new Error("Unable to verify attachment access.");
  }
  const contentResponse = await fetch(
    `${origin}/api/v1/attachments/${attachmentId}/content?ticket=${encodeURIComponent(ticketPayload.download_ticket)}`,
    { cache: "no-store" },
  );
  if (contentResponse.status === 401) {
    onUnauthorized();
    throw new Error("Your session has expired.");
  }
  if (!contentResponse.ok) {
    throw new Error("Attachment file is unavailable.");
  }
  return contentResponse.blob();
}

export default function AttachmentView({
  attachment,
  outgoing,
  overlayMeta,
}: {
  attachment: MessageAttachment;
  outgoing: boolean;
  overlayMeta?: ReactNode;
}) {
  const { getCsrfToken, refreshSession } = useAuth();
  const [imageUrl, setImageUrl] = useState<string | null>(null);
  const [imageError, setImageError] = useState("");
  const [downloading, setDownloading] = useState(false);
  const [downloadError, setDownloadError] = useState("");
  const [lightboxOpen, setLightboxOpen] = useState(false);
  const lightboxTitleId = useId();

  useEffect(() => {
    if (!attachment.isImage) return;
    let active = true;
    let createdUrl: string | null = null;
    void fetchAttachmentBlob(attachment.id, getCsrfToken, () => {
      void refreshSession();
    })
      .then((blob) => {
        if (!active) return;
        createdUrl = URL.createObjectURL(blob);
        setImageUrl(createdUrl);
        setImageError("");
      })
      .catch((cause) => {
        if (!active) return;
        setImageError(cause instanceof Error ? cause.message : "Unable to load photo.");
      });
    return () => {
      active = false;
      if (createdUrl) URL.revokeObjectURL(createdUrl);
    };
  }, [attachment.id, attachment.isImage, getCsrfToken, refreshSession]);

  const handleDownload = useCallback(async () => {
    if (downloading) return;
    setDownloading(true);
    setDownloadError("");
    try {
      const blob = await fetchAttachmentBlob(attachment.id, getCsrfToken, () => {
        void refreshSession();
      });
      const objectUrl = URL.createObjectURL(blob);
      const anchor = document.createElement("a");
      anchor.href = objectUrl;
      anchor.download = attachment.originalFilename;
      document.body.appendChild(anchor);
      anchor.click();
      anchor.remove();
      window.setTimeout(() => URL.revokeObjectURL(objectUrl), 1000);
    } catch (cause) {
      setDownloadError(
        cause instanceof Error ? cause.message : "Unable to download file.",
      );
    } finally {
      setDownloading(false);
    }
  }, [attachment.id, attachment.originalFilename, downloading, getCsrfToken, refreshSession]);

  if (attachment.isImage) {
    return (
      <div className="message-attachment-media">
        {imageUrl ? (
          <>
            <button
              type="button"
              className="message-attachment-image-button"
              onClick={() => setLightboxOpen(true)}
              aria-label={`View ${attachment.originalFilename}`}
            >
              <Image
                src={imageUrl}
                alt={attachment.originalFilename}
                width={320}
                height={240}
                unoptimized
                className="message-attachment-image"
              />
            </button>
            {overlayMeta && (
              <div className="message-attachment-overlay-meta">{overlayMeta}</div>
            )}
            <DialogFrame
              open={lightboxOpen}
              onClose={() => setLightboxOpen(false)}
              labelledBy={lightboxTitleId}
              panelClass="attachment-lightbox-dialog"
            >
              <div className="dialog-title-row">
                <h2 id={lightboxTitleId}>{attachment.originalFilename}</h2>
                <button
                  type="button"
                  className="dialog-icon-button"
                  aria-label="Close preview"
                  onClick={() => setLightboxOpen(false)}
                  data-dialog-initial-focus
                >
                  ×
                </button>
              </div>
              <div className="attachment-lightbox-body">
                <Image
                  src={imageUrl}
                  alt={attachment.originalFilename}
                  width={900}
                  height={700}
                  unoptimized
                  className="attachment-lightbox-img"
                />
              </div>
              <div className="attachment-lightbox-footer">
                <span>{formatFileSize(attachment.sizeBytes)}</span>
                <button
                  type="button"
                  className="dialog-primary"
                  onClick={() => void handleDownload()}
                  disabled={downloading}
                >
                  {downloading ? "Downloading…" : "Download"}
                </button>
              </div>
            </DialogFrame>
          </>
        ) : imageError ? (
          <div className="message-attachment-placeholder">
            <p className="message-attachment-error">{imageError}</p>
            {overlayMeta}
          </div>
        ) : (
          <div className="message-attachment-placeholder">
            <div className="message-attachment-loading" role="status">
              Loading photo…
            </div>
            {overlayMeta}
          </div>
        )}
      </div>
    );
  }

  return (
    <div className={`message-attachment-file${outgoing ? " is-outgoing" : ""}`}>
      <span className="message-attachment-icon" aria-hidden="true">
        <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round">
          <path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z" />
          <path d="M14 2v6h6" />
        </svg>
      </span>
      <div className="message-attachment-meta">
        <strong>{attachment.originalFilename}</strong>
        <span>{formatFileSize(attachment.sizeBytes)}</span>
        {downloadError && <small className="message-attachment-error">{downloadError}</small>}
      </div>
      <button
        type="button"
        className="message-attachment-download"
        onClick={() => void handleDownload()}
        disabled={downloading}
        aria-label={`Download ${attachment.originalFilename}`}
      >
        {downloading ? "…" : "Download"}
      </button>
    </div>
  );
}
