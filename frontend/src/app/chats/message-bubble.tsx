"use client";

import AvatarImage from "../avatar-image";
import AttachmentView from "./attachment-view";
import type { ConversationMessage, MessageDeliveryStatus } from "./conversation-types";

function DeliveryMark({ status }: { status: MessageDeliveryStatus }) {
  if (status === "sending") {
    return <svg className="message-status-icon" viewBox="0 0 16 16" aria-hidden="true" fill="none"><circle cx="8" cy="8" r="5.5"/><path d="M8 4.5V8l2.2 1.3"/></svg>;
  }
  if (status === "failed") {
    return <svg className="message-status-icon is-failed" viewBox="0 0 16 16" aria-hidden="true" fill="none" stroke="currentColor" strokeWidth="1.7"><circle cx="8" cy="8" r="6"/><path d="M8 4.5v4M8 11h.01"/></svg>;
  }
  return <svg className={`message-status-icon${status === "read" ? " is-read" : ""}`} viewBox="0 0 18 16" aria-hidden="true" fill="none" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round">
    {status === "sent" ? <path d="m3 8 3 3 7-7" /> : <><path d="m1.5 8 3 3 7-7"/><path d="m7 11 1 1 7-7"/></>}
  </svg>;
}

function timeLabel(value: string) {
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? "" : new Intl.DateTimeFormat(undefined, { hour: "numeric", minute: "2-digit" }).format(date);
}

export default function MessageBubble({ message, outgoing, groupMessage = false }: {
  message: ConversationMessage;
  outgoing: boolean;
  groupMessage?: boolean;
}) {
  const hasText = message.text.trim().length > 0;
  const isImageAttachment = Boolean(message.attachment?.isImage);
  const isImageOnly = isImageAttachment && !hasText;
  const summary = hasText
    ? message.text
    : message.attachment
      ? `Attachment: ${message.attachment.originalFilename}`
      : "";
  const bubbleClass = [
    "message-bubble",
    outgoing ? "message-bubble-outgoing" : "message-bubble-incoming",
    message.attachment ? "has-attachment" : "",
    isImageAttachment ? "has-image-attachment" : "",
    isImageOnly ? "is-image-only" : "",
  ].filter(Boolean).join(" ");
  const metaNode = (
    <span className="message-meta">
      <time dateTime={message.createdAt}>{timeLabel(message.createdAt)}</time>
      {outgoing && message.status && <span aria-label={message.status} title={message.status}><DeliveryMark status={message.status} /></span>}
    </span>
  );
  return (
    <article data-message-id={message.id} className={`message-row${outgoing ? " is-outgoing" : " is-incoming"}`} aria-label={`${outgoing ? "You" : message.senderName ?? "Incoming message"}: ${summary}`}>
      {!outgoing && groupMessage && <span className="message-sender-avatar" aria-hidden="true">
        <AvatarImage src={message.senderAvatarUrl} name={message.senderName ?? "?"} size={28} />
      </span>}
      <div className="message-column">
        {!outgoing && groupMessage && message.senderName && <span className="message-sender-name">{message.senderName}</span>}
        <div className={bubbleClass}>
          {message.attachment && (
            <AttachmentView
              attachment={message.attachment}
              outgoing={outgoing}
              overlayMeta={isImageOnly ? metaNode : undefined}
            />
          )}
          {hasText && (isImageAttachment ? (
            <div className="message-image-caption">
              <p>{message.text}</p>
              {metaNode}
            </div>
          ) : (
            <p>{message.text}</p>
          ))}
          {!isImageAttachment && metaNode}
        </div>
      </div>
    </article>
  );
}
