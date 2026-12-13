"use client";

import { useCallback, useEffect, useRef, type ReactNode } from "react";
import { useAuth } from "@/auth/auth-provider";
import useMessageSocket, { type RealtimeEvent } from "./use-message-socket";

export default function MessageRealtimeProvider({ children }: { children: ReactNode }) {
  const { status, user, getCsrfToken, refreshSession } = useAuth();
  const receiptQueue = useRef(new Map<number, Set<number>>());
  const receiptTimer = useRef<ReturnType<typeof setTimeout> | null>(null);
  useEffect(() => {
    if (receiptTimer.current) clearTimeout(receiptTimer.current);
    receiptTimer.current = null;
    receiptQueue.current.clear();
  }, [status, user?.id]);
  const flushDelivered = useCallback(async () => {
    receiptTimer.current = null;
    const queued = receiptQueue.current;
    receiptQueue.current = new Map();
    try {
      const csrf = await getCsrfToken();
      for (const [conversationId, messageIds] of queued) {
        const ids = [...messageIds];
        for (let index = 0; index < ids.length; index += 100) {
          const response = await fetch(`/api/v1/conversations/${conversationId}/receipts`, {
            method: "POST",
            headers: { "Content-Type": "application/json", "X-CSRF-Token": csrf },
            body: JSON.stringify({ status: "delivered", message_ids: ids.slice(index, index + 100) }),
          });
          if (response.status === 401) { void refreshSession(); return; }
          if (!response.ok) throw new Error("Delivery acknowledgment failed.");
        }
      }
    } catch {
      // History synchronization retries delivery acknowledgment when a chat opens.
    }
  }, [getCsrfToken, refreshSession]);
  const userId = user?.id ?? null;
  const onRealtimeEvent = useCallback((event: RealtimeEvent) => {
    if (event.type === "message.created") {
      window.dispatchEvent(new CustomEvent("signal:message-created", { detail: event.data }));
      window.dispatchEvent(new Event("signal:conversations-refresh"));
      if (userId !== null && event.data.sender_id !== userId) {
        const ids = receiptQueue.current.get(event.data.conversation_id) ?? new Set<number>();
        ids.add(event.data.id);
        receiptQueue.current.set(event.data.conversation_id, ids);
        if (!receiptTimer.current) receiptTimer.current = setTimeout(() => void flushDelivered(), 100);
      }
    } else if (event.type === "conversation.updated") {
      window.dispatchEvent(new CustomEvent("signal:conversation-updated", { detail: event.data }));
      window.dispatchEvent(new Event("signal:conversations-refresh"));
    } else if (event.type === "receipt.updated") {
      window.dispatchEvent(new CustomEvent("signal:receipt-updated", { detail: event.data }));
      window.dispatchEvent(new Event("signal:conversations-refresh"));
    } else if (event.type === "typing.updated") {
      window.dispatchEvent(new CustomEvent("signal:typing-updated", { detail: event.data }));
    } else {
      window.dispatchEvent(new CustomEvent("signal:presence-updated", { detail: event.data }));
    }
  }, [flushDelivered, userId]);
  const onRealtimeConnected = useCallback(() => {
    window.dispatchEvent(new Event("signal:message-socket-connected"));
    window.dispatchEvent(new Event("signal:conversations-refresh"));
  }, []);
  const isDevelopmentFixture = process.env.NODE_ENV === "development" &&
    typeof window !== "undefined" &&
    /^\/chats\/(development-preview|development-direct-preview)$/.test(window.location.pathname);

  useMessageSocket({
    enabled: status === "authenticated" && !!user && !isDevelopmentFixture,
    onEvent: onRealtimeEvent,
    onConnected: onRealtimeConnected,
  });

  return children;
}
