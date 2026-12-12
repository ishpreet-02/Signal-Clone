"use client";

import Image from "next/image";
import { useEffect, useId, useRef, type ReactNode } from "react";
import type { ChatConversation } from "./conversation-types";

type DialogFrameProps = {
  open: boolean;
  onClose: () => void;
  labelledBy: string;
  describedBy?: string;
  children: ReactNode;
  panelClass?: string;
};

function DialogFrame({ open, onClose, labelledBy, describedBy, children, panelClass = "" }: DialogFrameProps) {
  const dialogRef = useRef<HTMLDivElement>(null);
  const closeRef = useRef(onClose);

  useEffect(() => {
    closeRef.current = onClose;
  }, [onClose]);

  useEffect(() => {
    if (!open) return;
    const previouslyFocused = document.activeElement instanceof HTMLElement ? document.activeElement : null;
    const dialog = dialogRef.current;
    const first = dialog?.querySelector<HTMLElement>("[data-dialog-initial-focus], button, [href], input, [tabindex]:not([tabindex='-1'])");
    first?.focus();

    function onKeyDown(event: KeyboardEvent) {
      if (event.key === "Escape") {
        event.preventDefault();
        closeRef.current();
        return;
      }
      if (event.key !== "Tab" || !dialog) return;
      const focusable = Array.from(dialog.querySelectorAll<HTMLElement>("button:not(:disabled), [href], input:not(:disabled), [tabindex]:not([tabindex='-1'])"));
      if (focusable.length === 0) {
        event.preventDefault();
        dialog.focus();
        return;
      }
      const firstItem = focusable[0];
      const lastItem = focusable[focusable.length - 1];
      if (event.shiftKey && document.activeElement === firstItem) {
        event.preventDefault();
        lastItem.focus();
      } else if (!event.shiftKey && document.activeElement === lastItem) {
        event.preventDefault();
        firstItem.focus();
      }
    }
    document.addEventListener("keydown", onKeyDown);
    return () => {
      document.removeEventListener("keydown", onKeyDown);
      previouslyFocused?.focus();
    };
  }, [open]);

  if (!open) return null;
  return (
    <div className="conversation-dialog-backdrop" onMouseDown={(event) => { if (event.target === event.currentTarget) onClose(); }}>
      <div ref={dialogRef} className={`conversation-dialog ${panelClass}`} role="dialog" aria-modal="true" aria-labelledby={labelledBy} aria-describedby={describedBy} tabIndex={-1}>
        {children}
      </div>
    </div>
  );
}

function Avatar({ name, avatarUrl, size = 72 }: { name: string; avatarUrl: string | null; size?: number }) {
  return <span className="conversation-info-avatar" style={{ width: size, height: size }}>
    {avatarUrl ? <Image src={avatarUrl} alt="" width={size} height={size} /> : <span>{name.slice(0, 1).toUpperCase()}</span>}
  </span>;
}

export function ConversationInfoPanel({ conversation, open, onClose }: { conversation: ChatConversation; open: boolean; onClose: () => void }) {
  const titleId = useId();
  return (
    <DialogFrame open={open} onClose={onClose} labelledBy={titleId} panelClass="conversation-info-panel">
      <div className="dialog-title-row">
        <h2 id={titleId}>Conversation info</h2>
        <button type="button" className="dialog-icon-button" aria-label="Close conversation information" onClick={onClose} data-dialog-initial-focus>×</button>
      </div>
      <div className="conversation-info-profile">
        <Avatar name={conversation.name} avatarUrl={conversation.avatarUrl} size={80} />
        <h3>{conversation.name}</h3>
        {conversation.statusText && <p>{conversation.statusText}</p>}
        {conversation.phoneNumber && <p>{conversation.phoneNumber}</p>}
      </div>
      {conversation.isGroup && conversation.members && conversation.members.length > 0 && (
        <section className="conversation-info-section" aria-labelledby={`${titleId}-members`}>
          <h3 id={`${titleId}-members`}>Members</h3>
          <ul>{conversation.members.map((member) => <li key={member.id}><Avatar name={member.name} avatarUrl={member.avatarUrl ?? null} size={36} /><span>{member.name}</span></li>)}</ul>
        </section>
      )}
    </DialogFrame>
  );
}

export function ConfirmationDialog({ open, title, description, confirmLabel = "Confirm", onConfirm, onCancel }: {
  open: boolean;
  title: string;
  description: string;
  confirmLabel?: string;
  onConfirm: () => void;
  onCancel: () => void;
}) {
  const titleId = useId();
  const descriptionId = useId();
  return (
    <DialogFrame open={open} onClose={onCancel} labelledBy={titleId} describedBy={descriptionId} panelClass="confirmation-dialog">
      <h2 id={titleId}>{title}</h2>
      <p id={descriptionId}>{description}</p>
      <div className="dialog-actions">
        <button type="button" className="dialog-secondary" onClick={onCancel} data-dialog-initial-focus>Cancel</button>
        <button type="button" className="dialog-danger" onClick={onConfirm}>{confirmLabel}</button>
      </div>
    </DialogFrame>
  );
}

export function ComingSoonDialog({ feature, open, onClose }: { feature: string; open: boolean; onClose: () => void }) {
  const titleId = useId();
  return (
    <DialogFrame open={open} onClose={onClose} labelledBy={titleId} panelClass="confirmation-dialog">
      <h2 id={titleId}>{feature} coming soon</h2>
      <div className="dialog-actions">
        <button type="button" className="dialog-primary" onClick={onClose} data-dialog-initial-focus>OK</button>
      </div>
    </DialogFrame>
  );
}
