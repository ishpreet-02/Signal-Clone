"use client";

import { Fragment, useLayoutEffect, useRef, type ReactNode } from "react";
import type { ConversationMessage } from "./conversation-types";
import MessageBubble from "./message-bubble";

function dayKey(value: string) {
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? "unknown" : `${date.getFullYear()}-${date.getMonth()}-${date.getDate()}`;
}

function dayLabel(value: string) {
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "";
  const today = new Date();
  const yesterday = new Date(today);
  yesterday.setDate(today.getDate() - 1);
  if (dayKey(value) === dayKey(today.toISOString())) return "Today";
  if (dayKey(value) === dayKey(yesterday.toISOString())) return "Yesterday";
  return new Intl.DateTimeFormat(undefined, { weekday: "long", month: "long", day: "numeric", year: date.getFullYear() === today.getFullYear() ? undefined : "numeric" }).format(date);
}

export default function MessageList({ messages, currentUserId, isGroup, unreadAfterMessageId, typingUsers = [], hasMoreOlder = false, loadingOlder = false, onLoadOlder, loading = false, error = "", onRetry, intro }: {
  messages: ConversationMessage[];
  currentUserId: number | string;
  isGroup: boolean;
  unreadAfterMessageId?: string | null;
  typingUsers?: string[];
  hasMoreOlder?: boolean;
  loadingOlder?: boolean;
  onLoadOlder?: () => void;
  loading?: boolean;
  error?: string;
  onRetry?: () => void;
  intro?: ReactNode;
}) {
  const listRef = useRef<HTMLDivElement>(null);
  const bottomRef = useRef<HTMLDivElement>(null);
  const nearBottom = useRef(true);
  const previousHeight = useRef(0);
  const previousCount = useRef(0);
  const prepending = useRef(false);
  const hasIntro = Boolean(intro);

  useLayoutEffect(() => {
    const element = listRef.current;
    if (!element) return;
    if (prepending.current) {
      element.scrollTop += element.scrollHeight - previousHeight.current;
      prepending.current = false;
    } else if ((previousCount.current === 0 && !hasIntro) || (previousCount.current > 0 && nearBottom.current)) {
      bottomRef.current?.scrollIntoView({ block: "end" });
    }
    previousHeight.current = element.scrollHeight;
    previousCount.current = messages.length;
  }, [hasIntro, messages]);

  function onScroll() {
    const element = listRef.current;
    if (!element) return;
    nearBottom.current = element.scrollHeight - element.scrollTop - element.clientHeight < 100;
    if (element.scrollTop < 80 && hasMoreOlder && !loadingOlder && onLoadOlder) {
      prepending.current = true;
      previousHeight.current = element.scrollHeight;
      onLoadOlder();
    }
  }

  return (
    <div ref={listRef} onScroll={onScroll} className="message-list-scroll" role="log" aria-label="Messages" aria-live="polite" aria-relevant="additions text">
      <div className="message-list-content">
        {loadingOlder && <p className="message-history-status" role="status">Loading earlier messages…</p>}
        {intro}
        {loading && <p className="message-history-status" role="status">Loading messages…</p>}
        {error && <p className="message-history-status is-error" role="alert">{error} {onRetry && <button type="button" onClick={onRetry}>Try again</button>}</p>}
        {!loading && !error && messages.length === 0 && <p className="message-history-status">No messages yet. Send a message to start the conversation.</p>}
        {messages.map((message, index) => {
          const currentDay = dayKey(message.createdAt);
          const previous = messages[index - 1];
          const showDate = index === 0 || !previous || currentDay !== dayKey(previous.createdAt);
          return <Fragment key={message.id}>
            {showDate && <div className="message-date-divider"><span>{dayLabel(message.createdAt)}</span></div>}
            <MessageBubble message={message} outgoing={message.senderId === currentUserId} groupMessage={isGroup} />
            {message.id === unreadAfterMessageId && <div className="unread-message-divider"><span>Unread messages</span></div>}
          </Fragment>;
        })}
        {typingUsers.length > 0 && <div className="typing-indicator" role="status">
          <span className="typing-dots" aria-hidden="true"><i /><i /><i /></span>
          <span>{typingUsers.length === 1 ? `${typingUsers[0]} is typing` : `${typingUsers.join(", ")} are typing`}</span>
        </div>}
        <div ref={bottomRef} />
      </div>
    </div>
  );
}
