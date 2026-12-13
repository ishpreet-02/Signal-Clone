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

export default function MessageList({ conversationId, messages, currentUserId, isGroup, unreadAfterMessageId, typingUsers = [], hasMoreOlder = false, loadingOlder = false, onLoadOlder, onMessageViewed, loading = false, error = "", onRetry, intro, acceptanceEvent }: {
  conversationId?: string;
  messages: ConversationMessage[];
  currentUserId: number | string;
  isGroup: boolean;
  unreadAfterMessageId?: string | null;
  typingUsers?: string[];
  hasMoreOlder?: boolean;
  loadingOlder?: boolean;
  onLoadOlder?: () => void;
  onMessageViewed?: (messageId: string) => void;
  loading?: boolean;
  error?: string;
  onRetry?: () => void;
  intro?: ReactNode;
  acceptanceEvent?: { id: string; text: string; createdAt: string };
}) {
  const listRef = useRef<HTMLDivElement>(null);
  const bottomRef = useRef<HTMLDivElement>(null);
  const nearBottom = useRef(true);
  const previousHeight = useRef(0);
  const previousCount = useRef(0);
  const prepending = useRef(false);
  const hasIntro = Boolean(intro);
  const timeline = [
    ...messages.map((message) => ({ kind: "message" as const, createdAt: message.createdAt, message })),
    ...(acceptanceEvent ? [{ kind: "acceptance" as const, createdAt: acceptanceEvent.createdAt, event: acceptanceEvent }] : []),
  ].sort((left, right) => {
    const timeDifference = new Date(left.createdAt).getTime() - new Date(right.createdAt).getTime();
    if (timeDifference !== 0) return timeDifference;
    if (left.kind === right.kind) {
      if (left.kind === "message" && right.kind === "message") return Number(left.message.id) - Number(right.message.id);
      return 0;
    }
    return left.kind === "acceptance" ? -1 : 1;
  });

  useLayoutEffect(() => {
    const element = listRef.current;
    if (!element || !onMessageViewed || !window.IntersectionObserver) return;
    const visible = new Set<string>();
    const observer = new IntersectionObserver((entries) => {
      for (const entry of entries) {
        const messageId = (entry.target as HTMLElement).dataset.messageId;
        if (!messageId) continue;
        if (entry.isIntersecting && entry.intersectionRatio >= 0.6) {
          visible.add(messageId);
          if (document.visibilityState === "visible") onMessageViewed(messageId);
        } else visible.delete(messageId);
      }
    }, { root: element, threshold: [0.6] });
    const observe = () => {
      element.querySelectorAll<HTMLElement>(".message-row.is-incoming[data-message-id]")
        .forEach((item) => observer.observe(item));
    };
    observe();
    const mutationObserver = new MutationObserver(observe);
    mutationObserver.observe(element, { childList: true, subtree: true });
    const onVisibilityChange = () => {
      if (document.visibilityState !== "visible") return;
      for (const messageId of visible) onMessageViewed(messageId);
    };
    const onSocketConnected = () => {
      if (document.visibilityState !== "visible") return;
      const bounds = element.getBoundingClientRect();
      for (const item of element.querySelectorAll<HTMLElement>(".message-row.is-incoming[data-message-id]")) {
        const itemBounds = item.getBoundingClientRect();
        const visibleHeight = Math.max(0, Math.min(itemBounds.bottom, bounds.bottom) - Math.max(itemBounds.top, bounds.top));
        if (itemBounds.height > 0 && visibleHeight / itemBounds.height >= 0.6 && item.dataset.messageId) {
          onMessageViewed(item.dataset.messageId);
        }
      }
    };
    document.addEventListener("visibilitychange", onVisibilityChange);
    window.addEventListener("signal:message-socket-connected", onSocketConnected);
    return () => {
      observer.disconnect();
      mutationObserver.disconnect();
      document.removeEventListener("visibilitychange", onVisibilityChange);
      window.removeEventListener("signal:message-socket-connected", onSocketConnected);
    };
  }, [onMessageViewed]);

  const previousConversationId = useRef<string | undefined>(conversationId);
  const typingKey = typingUsers.join("\u0000");

  useLayoutEffect(() => {
    const element = listRef.current;
    if (!element) return;
    if (previousConversationId.current !== conversationId) {
      previousConversationId.current = conversationId;
      nearBottom.current = true;
      prepending.current = false;
      previousCount.current = 0;
      previousHeight.current = 0;
    }
    if (prepending.current) {
      element.scrollTop += element.scrollHeight - previousHeight.current;
      prepending.current = false;
    } else if ((previousCount.current === 0 && !hasIntro) || nearBottom.current) {
      bottomRef.current?.scrollIntoView({ block: "end" });
    }
    previousHeight.current = element.scrollHeight;
    previousCount.current = messages.length;
  }, [acceptanceEvent?.id, conversationId, hasIntro, messages, typingKey]);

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
        {timeline.map((item, index) => {
          const previous = timeline[index - 1];
          const showDate = !previous || dayKey(item.createdAt) !== dayKey(previous.createdAt);
          return <Fragment key={item.kind === "message" ? item.message.id : item.event.id}>
            {showDate && <div className="message-date-divider"><span>{dayLabel(item.createdAt)}</span></div>}
            {item.kind === "acceptance"
              ? <div className="message-system-event" role="status"><span>{item.event.text}</span><time dateTime={item.event.createdAt}>{new Intl.DateTimeFormat(undefined, { hour: "numeric", minute: "2-digit" }).format(new Date(item.event.createdAt))}</time></div>
              : <>
                <MessageBubble message={item.message} outgoing={item.message.senderId === currentUserId} groupMessage={isGroup} />
                {item.message.id === unreadAfterMessageId && <div className="unread-message-divider"><span>Unread messages</span></div>}
              </>}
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
