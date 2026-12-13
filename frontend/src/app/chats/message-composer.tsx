"use client";

import Image from "next/image";
import {
  useCallback,
  useEffect,
  useRef,
  useState,
  type ChangeEvent,
  type FormEvent,
  type KeyboardEvent,
} from "react";
import {
  ALLOWED_ATTACHMENT_EXTENSIONS,
  formatFileSize,
  getFileExtension,
  MAX_ATTACHMENT_BYTES,
} from "./backend-origin";
import { insertTextAtSelection } from "./emoji-data";
import EmojiPicker from "./emoji-picker";

type MessageComposerProps = {
  disabled?: boolean;
  busy?: boolean;
  onSend: (text: string, clientMessageId: string) => boolean | void | string | Promise<boolean | void | string>;
  onSendAttachment?: (
    file: File,
    caption: string,
    clientMessageId: string,
  ) => boolean | void | string | Promise<boolean | void | string>;
  onTyping?: (typing: boolean) => void;
  onEmoji?: () => void;
  onAttachment?: () => void;
};

const ACCEPT_ATTR = [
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
  "image/jpeg",
  "image/png",
  "image/webp",
  "image/gif",
  "application/pdf",
  "text/plain",
  "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
  "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
  "application/vnd.openxmlformats-officedocument.presentationml.presentation",
].join(",");

function ComposerIcon({ name }: { name: "emoji" | "attachment" | "send" }) {
  const shapes = {
    emoji: <><circle cx="12" cy="12" r="9"/><path d="M8.5 14s1.2 2 3.5 2 3.5-2 3.5-2"/><path d="M9 9h.01M15 9h.01"/></>,
    attachment: <path d="m21.4 11.1-8.5 8.5a5.7 5.7 0 0 1-8-8l9.2-9.2a3.8 3.8 0 0 1 5.4 5.4l-9.2 9.2a1.9 1.9 0 0 1-2.7-2.7l8.5-8.5"/>,
    send: <><path d="m22 2-7 20-4-9-9-4Z"/><path d="M22 2 11 13"/></>,
  };
  return <svg aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round">{shapes[name]}</svg>;
}

export default function MessageComposer({
  disabled = false,
  busy = false,
  onSend,
  onSendAttachment,
  onTyping,
  onEmoji,
  onAttachment,
}: MessageComposerProps) {
  const [text, setText] = useState("");
  const [selectedFile, setSelectedFile] = useState<File | null>(null);
  const [previewUrl, setPreviewUrl] = useState<string | null>(null);
  const [error, setError] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [emojiOpen, setEmojiOpen] = useState(false);
  const pending = useRef(false);
  const clientMessageId = useRef<string | null>(null);
  const textareaRef = useRef<HTMLTextAreaElement>(null);
  const emojiButtonRef = useRef<HTMLButtonElement>(null);
  const fileInputRef = useRef<HTMLInputElement>(null);
  const previewUrlRef = useRef<string | null>(null);
  const selectionRef = useRef<{ start: number; end: number }>({ start: 0, end: 0 });
  const typingTimer = useRef<ReturnType<typeof setTimeout> | null>(null);
  const typingHeartbeat = useRef<ReturnType<typeof setInterval> | null>(null);
  const delayedTypingTimer = useRef<ReturnType<typeof setTimeout> | null>(null);
  const lastTypingStartAt = useRef(0);
  const typingActive = useRef(false);
  const canSend = (text.trim().length > 0 || selectedFile !== null) && !disabled && !busy && !submitting;

  const revokePreview = useCallback(() => {
    if (previewUrlRef.current) {
      URL.revokeObjectURL(previewUrlRef.current);
      previewUrlRef.current = null;
    }
    setPreviewUrl(null);
  }, []);

  const clearAttachment = useCallback(() => {
    setSelectedFile(null);
    revokePreview();
    clientMessageId.current = null;
    if (fileInputRef.current) fileInputRef.current.value = "";
  }, [revokePreview]);

  useEffect(() => () => {
    if (previewUrlRef.current) {
      URL.revokeObjectURL(previewUrlRef.current);
      previewUrlRef.current = null;
    }
  }, []);

  const emitTypingStart = useCallback(() => {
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
  }, [onTyping]);

  const stopTyping = useCallback(() => {
    if (typingTimer.current) clearTimeout(typingTimer.current);
    if (typingHeartbeat.current) clearInterval(typingHeartbeat.current);
    if (delayedTypingTimer.current) clearTimeout(delayedTypingTimer.current);
    typingTimer.current = null;
    typingHeartbeat.current = null;
    delayedTypingTimer.current = null;
    if (typingActive.current) onTyping?.(false);
    typingActive.current = false;
  }, [onTyping]);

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

  function handleFileChange(event: ChangeEvent<HTMLInputElement>) {
    const file = event.target.files?.[0] ?? null;
    if (!file) return;
    const ext = getFileExtension(file.name);
    if (!ALLOWED_ATTACHMENT_EXTENSIONS.has(ext)) {
      setError("Unsupported file type. Allowed: JPEG, PNG, WebP, GIF, PDF, TXT, DOCX, XLSX, PPTX.");
      event.target.value = "";
      return;
    }
    if (file.size <= 0) {
      setError("Attachment file cannot be empty.");
      event.target.value = "";
      return;
    }
    if (file.size > MAX_ATTACHMENT_BYTES) {
      setError("Attachment exceeds the 10 MB limit.");
      event.target.value = "";
      return;
    }
    setError("");
    clientMessageId.current = null;
    setSelectedFile(file);
    revokePreview();
    if ([".jpg", ".jpeg", ".png", ".webp", ".gif"].includes(ext)) {
      const nextUrl = URL.createObjectURL(file);
      previewUrlRef.current = nextUrl;
      setPreviewUrl(nextUrl);
    }
  }

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const message = text.trim();
    if ((!message && !selectedFile) || disabled || busy || pending.current) return;
    stopTyping();
    pending.current = true;
    setSubmitting(true);
    setError("");
    try {
      clientMessageId.current ??= crypto.randomUUID();
      const accepted = selectedFile
        ? onSendAttachment
          ? await onSendAttachment(selectedFile, message, clientMessageId.current)
          : "Attachments are unavailable in this mode."
        : await onSend(message, clientMessageId.current);
      if (accepted === true) {
        setText("");
        setEmojiOpen(false);
        clearAttachment();
        selectionRef.current = { start: 0, end: 0 };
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

  const syncSelection = useCallback(() => {
    const textarea = textareaRef.current;
    if (!textarea) return;
    selectionRef.current = {
      start: textarea.selectionStart ?? textarea.value.length,
      end: textarea.selectionEnd ?? textarea.value.length,
    };
  }, []);

  const changeText = useCallback((value: string) => {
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
  }, [disabled, emitTypingStart, stopTyping, text]);

  const handleEmojiSelect = useCallback(
    (emoji: string) => {
      if (disabled || busy) return;
      const { start, end } = selectionRef.current;
      const { nextText, nextCursor } = insertTextAtSelection(text, start, end, emoji, 10000);
      if (nextText === text) return;
      selectionRef.current = { start: nextCursor, end: nextCursor };
      changeText(nextText);
      window.requestAnimationFrame(() => {
        const textarea = textareaRef.current;
        if (!textarea) return;
        textarea.focus();
        textarea.setSelectionRange(nextCursor, nextCursor);
      });
    },
    [busy, changeText, disabled, text],
  );

  return (
    <form className="message-composer" onSubmit={submit}>
      <div className="composer-anchor">
        <EmojiPicker
          open={emojiOpen && !disabled}
          onSelect={handleEmojiSelect}
          onClose={() => setEmojiOpen(false)}
          anchorRef={emojiButtonRef}
        />
        {selectedFile && (
          <div className="composer-attachment-preview" role="status">
            {previewUrl ? (
              <Image
                src={previewUrl}
                alt={selectedFile.name}
                width={48}
                height={48}
                unoptimized
                className="composer-attachment-thumb"
              />
            ) : (
              <span className="composer-attachment-doc-badge" aria-hidden="true">
                FILE
              </span>
            )}
            <div className="composer-attachment-info">
              <strong>{selectedFile.name}</strong>
              <span>
                {submitting
                  ? `Uploading (${formatFileSize(selectedFile.size)})…`
                  : formatFileSize(selectedFile.size)}
              </span>
            </div>
            <button
              type="button"
              className="composer-attachment-remove"
              onClick={clearAttachment}
              disabled={submitting}
              aria-label="Remove attachment"
            >
              ×
            </button>
          </div>
        )}
        <div className="composer-input-shell">
          <input
            ref={fileInputRef}
            type="file"
            accept={ACCEPT_ATTR}
            className="sr-only"
            tabIndex={-1}
            aria-hidden="true"
            onChange={handleFileChange}
          />
          <div className="composer-tools">
            <button
              ref={emojiButtonRef}
              type="button"
              className={`composer-tool-button${emojiOpen ? " is-active" : ""}`}
              aria-label={emojiOpen ? "Close emoji picker" : "Choose emoji"}
              title="Emoji"
              aria-expanded={emojiOpen}
              aria-haspopup="dialog"
              disabled={disabled || submitting}
              onClick={() => {
                if (onEmoji) {
                  onEmoji();
                  return;
                }
                syncSelection();
                setEmojiOpen((value) => !value);
              }}
            >
              <ComposerIcon name="emoji" />
            </button>
            <button
              type="button"
              className={`composer-tool-button${selectedFile ? " is-active" : ""}`}
              aria-label="Attach photo or file"
              title="Attach photo or file"
              disabled={disabled || submitting}
              onClick={() => {
                if (onAttachment) {
                  onAttachment();
                  return;
                }
                fileInputRef.current?.click();
              }}
            >
              <ComposerIcon name="attachment" />
            </button>
          </div>
          <textarea
            ref={textareaRef}
            value={text}
            rows={1}
            maxLength={10000}
            placeholder={selectedFile ? "Add a caption (optional)" : "Message"}
            aria-label="Message"
            disabled={disabled || busy || submitting}
            onChange={(event) => {
              syncSelection();
              changeText(event.target.value);
            }}
            onSelect={syncSelection}
            onClick={syncSelection}
            onKeyUp={syncSelection}
            onBlur={syncSelection}
            onKeyDown={onKeyDown}
          />
          <button type="submit" className="composer-send-button" aria-label="Send message" title="Send" disabled={!canSend}><ComposerIcon name="send" /></button>
        </div>
      </div>
      {error && <p className="composer-error" role="alert">{error}</p>}
    </form>
  );
}
