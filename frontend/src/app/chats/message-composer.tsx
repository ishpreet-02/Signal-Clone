"use client";

import { useEffect, useRef, useState, type FormEvent, type KeyboardEvent } from "react";

type MessageComposerProps = {
  disabled?: boolean;
  busy?: boolean;
  onSend: (text: string, clientMessageId: string) => boolean | void | string | Promise<boolean | void | string>;
  onTyping?: (typing: boolean) => void;
  onEmoji?: () => void;
  onAttachment?: () => void;
};

function ComposerIcon({ name }: { name: "emoji" | "attachment" | "send" }) {
  const shapes = {
    emoji: <><circle cx="12" cy="12" r="9"/><path d="M8.5 14s1.2 2 3.5 2 3.5-2 3.5-2"/><path d="M9 9h.01M15 9h.01"/></>,
    attachment: <path d="m21.4 11.1-8.5 8.5a5.7 5.7 0 0 1-8-8l9.2-9.2a3.8 3.8 0 0 1 5.4 5.4l-9.2 9.2a1.9 1.9 0 0 1-2.7-2.7l8.5-8.5"/>,
    send: <><path d="m22 2-7 20-4-9-9-4Z"/><path d="M22 2 11 13"/></>,
  };
  return <svg aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round">{shapes[name]}</svg>;
}

export default function MessageComposer({ disabled = false, busy = false, onSend, onTyping, onEmoji, onAttachment }: MessageComposerProps) {
  const [text, setText] = useState("");
  const [error, setError] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const pending = useRef(false);
  const clientMessageId = useRef<string | null>(null);
  const textareaRef = useRef<HTMLTextAreaElement>(null);
  const typingTimer = useRef<ReturnType<typeof setTimeout> | null>(null);
  const typingHeartbeat = useRef<ReturnType<typeof setInterval> | null>(null);
  const delayedTypingTimer = useRef<ReturnType<typeof setTimeout> | null>(null);
  const lastTypingStartAt = useRef(0);
  const typingActive = useRef(false);
  const canSend = text.trim().length > 0 && !disabled && !busy && !submitting;

  function emitTypingStart() {
    const now = Date.now();
    const elapsed = now - lastTypingStartAt.current;
    if (elapsed >= 800) {
      lastTypingStartAt.current = now;
      onTyping?.(true);
      return;
    }
    if (delayedTypingTimer.current) clearTimeout(delayedTypingTimer.current);
    delayedTypingTimer.current = setTimeout(() => {
      delayedTypingTimer.current = null;
      if (typingActive.current) {
        lastTypingStartAt.current = Date.now();
        onTyping?.(true);
      }
    }, 800 - elapsed);
  }

  function stopTyping() {
    if (typingTimer.current) clearTimeout(typingTimer.current);
    if (typingHeartbeat.current) clearInterval(typingHeartbeat.current);
    if (delayedTypingTimer.current) clearTimeout(delayedTypingTimer.current);
    typingTimer.current = null;
    typingHeartbeat.current = null;
    delayedTypingTimer.current = null;
    if (typingActive.current) onTyping?.(false);
    typingActive.current = false;
  }

  useEffect(() => () => {
    if (typingTimer.current) clearTimeout(typingTimer.current);
    if (typingHeartbeat.current) clearInterval(typingHeartbeat.current);
    if (delayedTypingTimer.current) clearTimeout(delayedTypingTimer.current);
    typingTimer.current = null;
    typingHeartbeat.current = null;
    delayedTypingTimer.current = null;
    if (typingActive.current) onTyping?.(false);
    typingActive.current = false;
  }, [onTyping]);

  useEffect(() => {
    function onSocketDisconnected() {
      if (typingTimer.current) clearTimeout(typingTimer.current);
      if (typingHeartbeat.current) clearInterval(typingHeartbeat.current);
      if (delayedTypingTimer.current) clearTimeout(delayedTypingTimer.current);
      typingTimer.current = null;
      typingHeartbeat.current = null;
      delayedTypingTimer.current = null;
      if (typingActive.current) onTyping?.(false);
      typingActive.current = false;
    }
    window.addEventListener("signal:message-socket-disconnected", onSocketDisconnected);
    return () => window.removeEventListener("signal:message-socket-disconnected", onSocketDisconnected);
  }, [onTyping]);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const message = text.trim();
    if (!message || disabled || busy || pending.current) return;
    stopTyping();
    pending.current = true;
    setSubmitting(true);
    setError("");
    try {
      clientMessageId.current ??= crypto.randomUUID();
      const accepted = await onSend(message, clientMessageId.current);
      if (accepted === true) {
        setText("");
        clientMessageId.current = null;
        if (textareaRef.current) textareaRef.current.style.height = "auto";
      } else if (typeof accepted === "string") {
        setError(accepted);
      } else if (accepted === false) {
        setError("Message could not be sent. Your draft is preserved; try again.");
      }
    } catch {
      setError("Message could not be sent. Try again.");
    } finally {
      pending.current = false;
      setSubmitting(false);
    }
  }

  function onKeyDown(event: KeyboardEvent<HTMLTextAreaElement>) {
    if (event.key === "Enter" && !event.shiftKey && !event.nativeEvent.isComposing) {
      event.preventDefault();
      event.currentTarget.form?.requestSubmit();
    }
  }

  function changeText(value: string) {
    if (value !== text) clientMessageId.current = null;
    setText(value);
    setError("");
    if (value.trim() && !disabled) {
      if (!typingActive.current) {
        typingActive.current = true;
        emitTypingStart();
        typingHeartbeat.current = setInterval(() => emitTypingStart(), 2500);
      }
      if (typingTimer.current) clearTimeout(typingTimer.current);
      typingTimer.current = setTimeout(stopTyping, 2500);
    } else {
      stopTyping();
    }
    const textarea = textareaRef.current;
    if (textarea) {
      textarea.style.height = "auto";
      textarea.style.height = `${Math.min(textarea.scrollHeight, 156)}px`;
    }
  }

  return (
    <form className="message-composer" onSubmit={submit}>
      <div className="composer-input-shell">
        <div className="composer-tools">
          <button type="button" className="composer-tool-button" aria-label="Emoji, coming soon" title="Coming Soon" disabled={disabled} onClick={onEmoji}><ComposerIcon name="emoji" /></button>
          <button type="button" className="composer-tool-button" aria-label="Attachment, coming soon" title="Coming Soon" disabled={disabled} onClick={onAttachment}><ComposerIcon name="attachment" /></button>
        </div>
        <textarea
          ref={textareaRef}
          value={text}
          rows={1}
          maxLength={10000}
          placeholder="Message"
          aria-label="Message"
          disabled={disabled || busy}
          onChange={(event) => changeText(event.target.value)}
          onKeyDown={onKeyDown}
        />
        <button type="submit" className="composer-send-button" aria-label="Send message" title="Send" disabled={!canSend}><ComposerIcon name="send" /></button>
      </div>
      {error && <p className="composer-error" role="alert">{error}</p>}
    </form>
  );
}
