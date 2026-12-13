"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import type { ChatConversation } from "./conversation-types";
import { ComingSoonDialog, ConfirmationDialog } from "./conversation-dialogs";

type ConversationMenuProps = {
  conversation: ChatConversation;
  onViewInfo: () => void;
  onSearch: () => void;
  onClearConversation?: () => boolean | void | Promise<boolean | void>;
};

export default function ConversationMenu({ conversation, onViewInfo, onSearch, onClearConversation }: ConversationMenuProps) {
  const rootRef = useRef<HTMLDivElement>(null);
  const triggerRef = useRef<HTMLButtonElement>(null);
  const clearInFlight = useRef(false);
  const [open, setOpen] = useState(false);
  const [confirmOpen, setConfirmOpen] = useState(false);
  const [clearing, setClearing] = useState(false);
  const [comingSoon, setComingSoon] = useState("");

  const closeMenu = useCallback((restoreFocus = true) => {
    setOpen(false);
    if (restoreFocus) triggerRef.current?.focus();
  }, []);

  useEffect(() => {
    if (!open) return;
    const root = rootRef.current;
    const firstItem = root?.querySelector<HTMLElement>("[role='menuitem']");
    const focusTimer = window.setTimeout(() => firstItem?.focus(), 0);
    function onPointerDown(event: PointerEvent) {
      if (root && !root.contains(event.target as Node)) closeMenu(false);
    }
    function onKeyDown(event: KeyboardEvent) {
      if (event.key === "Escape") {
        event.preventDefault();
        closeMenu();
        return;
      }
      if (!["ArrowDown", "ArrowUp", "Home", "End"].includes(event.key) || !root) return;
      const items = Array.from(root.querySelectorAll<HTMLElement>("[role='menuitem']"));
      if (!items.length) return;
      event.preventDefault();
      const current = items.indexOf(document.activeElement as HTMLElement);
      const next = event.key === "Home" ? 0 : event.key === "End" ? items.length - 1 :
        event.key === "ArrowDown" ? (current + 1 + items.length) % items.length :
          (current - 1 + items.length) % items.length;
      items[next].focus();
    }
    document.addEventListener("pointerdown", onPointerDown);
    document.addEventListener("keydown", onKeyDown);
    return () => {
      window.clearTimeout(focusTimer);
      document.removeEventListener("pointerdown", onPointerDown);
      document.removeEventListener("keydown", onKeyDown);
    };
  }, [open, closeMenu]);

  function runAction(action: () => void) {
    closeMenu();
    action();
  }

  return (
    <div className="conversation-menu-root" ref={rootRef}>
      <button ref={triggerRef} type="button" className="active-header-button" aria-label="Conversation menu" title="More" aria-haspopup="menu" aria-expanded={open} aria-controls="conversation-menu" onClick={() => setOpen((value) => !value)}>
        <svg aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round"><circle cx="12" cy="5" r="1"/><circle cx="12" cy="12" r="1"/><circle cx="12" cy="19" r="1"/></svg>
      </button>
      {open && (
        <div className="conversation-dropdown" role="menu" id="conversation-menu" aria-label={`Options for ${conversation.name}`}>
          <button type="button" role="menuitem" onClick={() => runAction(onViewInfo)}>Conversation info</button>
          <button type="button" role="menuitem" onClick={() => runAction(onSearch)}>Search in conversation</button>
          <button type="button" role="menuitem" onClick={() => runAction(() => setConfirmOpen(true))}>Clear conversation</button>
          <button type="button" role="menuitem" onClick={() => runAction(() => setComingSoon("Mute conversation"))}>Mute conversation</button>
        </div>
      )}
      <ConfirmationDialog
        open={confirmOpen}
        title="Clear conversation?"
        description="This will clear all existing messages in this conversation for you. Other participants will retain their messages."
        confirmLabel={clearing ? "Clearing…" : "Clear conversation"}
        busy={clearing}
        onCancel={() => {
          if (!clearing) setConfirmOpen(false);
        }}
        onConfirm={() => {
          if (!onClearConversation) {
            setConfirmOpen(false);
            return;
          }
          if (clearInFlight.current) return;
          clearInFlight.current = true;
          setClearing(true);
          void Promise.resolve(onClearConversation())
            .then(() => {
              setConfirmOpen(false);
            })
            .finally(() => {
              clearInFlight.current = false;
              setClearing(false);
            });
        }}
      />
      <ComingSoonDialog feature={comingSoon} open={!!comingSoon} onClose={() => setComingSoon("")} />
    </div>
  );
}
