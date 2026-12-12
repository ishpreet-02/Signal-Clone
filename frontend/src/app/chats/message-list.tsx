"use client";

import { Fragment, useEffect, useRef } from "react";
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

export default function MessageList({ messages, currentUserId, isGroup, unreadAfterMessageId, typingUsers = [] }: {
  messages: ConversationMessage[];
  currentUserId: number | string;
  isGroup: boolean;
  unreadAfterMessageId?: string | null;
  typingUsers?: string[];
}) {
  const listRef = useRef<HTMLDivElement>(null);
  const bottomRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ block: "end" });
  }, [messages.length]);

  return (
    <div ref={listRef} className="message-list-scroll" role="log" aria-label="Messages" aria-live="polite" aria-relevant="additions text">
      <div className="message-list-content">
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
