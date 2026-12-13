"use client";

import { useId } from "react";
import { DialogFrame } from "./conversation-dialogs";

export function PlaceholderFeatureDialog({
  feature,
  open,
  onClose,
}: {
  feature: "calls" | "stories" | null;
  open: boolean;
  onClose: () => void;
}) {
  const titleId = useId();
  const descriptionId = useId();
  const isCalls = feature === "calls";

  return (
    <DialogFrame
      open={open}
      onClose={onClose}
      labelledBy={titleId}
      describedBy={descriptionId}
      panelClass="placeholder-dialog"
    >
      <div className="dialog-title-row">
        <h2 id={titleId}>{isCalls ? "Calls" : "Stories"}</h2>
        <button
          type="button"
          className="dialog-icon-button"
          aria-label={`Close ${isCalls ? "Calls" : "Stories"}`}
          onClick={onClose}
          data-dialog-initial-focus
        >
          ×
        </button>
      </div>
      <div className="placeholder-dialog-body">
        <div className="placeholder-dialog-icon" aria-hidden="true">
          {isCalls ? (
            <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round">
              <path d="M22 16.9v3a2 2 0 0 1-2.2 2 19.8 19.8 0 0 1-8.6-3.1 19.4 19.4 0 0 1-6-6A19.8 19.8 0 0 1 2.1 4.2 2 2 0 0 1 4.1 2h3a2 2 0 0 1 2 1.7c.1 1 .4 2 .7 2.9a2 2 0 0 1-.5 2.1L8 10a16 16 0 0 0 6 6l1.3-1.3a2 2 0 0 1 2.1-.5c.9.3 1.9.6 2.9.7a2 2 0 0 1 1.7 2z" />
            </svg>
          ) : (
            <span>◉</span>
          )}
        </div>
        <h3>{isCalls ? "Voice and video calls coming soon" : "Stories coming soon"}</h3>
        <p id={descriptionId}>
          {isCalls
            ? "Audio and video calling are not implemented yet. No call history or microphone/camera access is active."
            : "Stories are not implemented yet. Uploading, viewing, and expiring stories are unavailable."}
        </p>
        <button type="button" className="settings-primary-button" onClick={onClose}>
          Done
        </button>
      </div>
    </DialogFrame>
  );
}
