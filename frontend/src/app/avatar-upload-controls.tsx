"use client";

import Image from "next/image";
import { useRef, type ChangeEvent } from "react";

function CameraIcon() {
  return (
    <svg
      aria-hidden="true"
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.8"
      strokeLinecap="round"
      strokeLinejoin="round"
    >
      <path d="M23 19a2 2 0 0 1-2 2H3a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h4l2-3h6l2 3h4a2 2 0 0 1 2 2z" />
      <circle cx="12" cy="13" r="4" />
    </svg>
  );
}

export default function AvatarUploadControls({
  stagedPreviewUrl,
  stagedFilename,
  disabled = false,
  onFileSelected,
  onCancelStaged,
  uploadError,
}: {
  stagedPreviewUrl: string | null;
  stagedFilename: string | null;
  disabled?: boolean;
  onFileSelected: (file: File) => void | Promise<void>;
  onCancelStaged: () => void;
  uploadError?: string;
}) {
  const inputRef = useRef<HTMLInputElement>(null);

  function handleChange(event: ChangeEvent<HTMLInputElement>) {
    const file = event.target.files?.[0];
    event.target.value = "";
    if (!file) return;
    void onFileSelected(file);
  }

  return (
    <div className="avatar-upload-area">
      <input
        ref={inputRef}
        type="file"
        accept="image/jpeg,image/png,image/webp,.jpg,.jpeg,.png,.webp"
        className="avatar-file-input"
        onChange={handleChange}
        disabled={disabled}
        aria-label="Upload profile photo"
      />
      <div className="avatar-upload-actions">
        <button
          type="button"
          className="avatar-upload-button"
          onClick={() => inputRef.current?.click()}
          disabled={disabled}
        >
          <CameraIcon />
          <span>{stagedPreviewUrl ? "Replace photo" : "Upload photo"}</span>
        </button>
        <span className="avatar-upload-hint">JPEG, PNG, or WebP · max 5 MB</span>
      </div>

      {stagedPreviewUrl && (
        <div className="avatar-crop-preview-card" role="region" aria-label="Selected photo preview">
          <div className="avatar-crop-frames" aria-hidden="true">
            <span className="avatar-crop-square">
              <Image src={stagedPreviewUrl} alt="" width={52} height={52} unoptimized />
              <span className="avatar-crop-ring" />
            </span>
            <span className="avatar-crop-circle">
              <Image src={stagedPreviewUrl} alt="" width={44} height={44} unoptimized />
            </span>
          </div>
          <div className="avatar-crop-meta">
            <strong>{stagedFilename || "Selected photo"}</strong>
            <span>Square &amp; circular crop preview · saves when you continue</span>
          </div>
          <button
            type="button"
            className="avatar-crop-cancel"
            onClick={onCancelStaged}
            disabled={disabled}
          >
            Cancel
          </button>
        </div>
      )}

      {uploadError && (
        <p className="avatar-upload-error" role="alert">
          {uploadError}
        </p>
      )}
    </div>
  );
}
