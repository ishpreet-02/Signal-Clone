"use client";

import { useEffect, useRef } from "react";
import { useAuth } from "@/auth/auth-provider";

export type RealtimeEvent = {
  type: "message.created";
  data: {
    id: number;
    conversation_id: number;
    sender_id: number;
    client_message_id: string;
    content: string;
    created_at: string;
    sender_name: string;
    sender_avatar_url: string | null;
    status?: "sent" | "delivered" | "read";
    attachment?: {
      id: number;
      original_filename: string;
      content_type: string;
      size_bytes: number;
      is_image: boolean;
    } | null;
  };
} | {
  type: "conversation.updated";
  data: { conversation_id: number };
} | {
  type: "receipt.updated";
  data: {
    conversation_id: number;
    message_id: number;
    user_id: number;
    delivered_at: string | null;
    read_at: string | null;
  };
} | {
  type: "typing.updated";
  data: {
    conversation_id: number;
    user_id: number;
    is_typing: boolean;
    expires_in: number;
  };
} | {
  type: "presence.updated";
  data: { user_id: number; online: boolean; last_seen_at: string | null };
};

export type OutboundRealtimeEvent = {
  type: "typing.start" | "typing.stop" | "presence.subscribe";
  conversation_id: number;
};

const MAX_EVENT_BYTES = 50_000;
const MAX_RETRY_DELAY_MS = 30_000;
const MAX_RETRY_AFTER_MS = 300_000;

type MessageCreatedEvent = Extract<RealtimeEvent, { type: "message.created" }>;
type ReceiptUpdatedEvent = Extract<RealtimeEvent, { type: "receipt.updated" }>;
type TypingUpdatedEvent = Extract<RealtimeEvent, { type: "typing.updated" }>;
type PresenceUpdatedEvent = Extract<RealtimeEvent, { type: "presence.updated" }>;

type MessageCreatedShape = {
  type: "message.created";
  data: {
    id: number;
    conversation_id: number;
    sender_id: number;
    client_message_id: string;
    content: string;
    created_at: string;
    sender_name: string;
    sender_avatar_url: string | null;
    status?: "sent" | "delivered" | "read";
    attachment?: {
      id: number;
      original_filename: string;
      content_type: string;
      size_bytes: number;
      is_image: boolean;
    } | null;
  };
};

function parseEvent(value: unknown): RealtimeEvent | null {
  if (!value || typeof value !== "object") return null;
  const event = value as { type?: string; data?: unknown };
  const data = event.data;
  if (!data || typeof data !== "object") return null;
  if (event.type === "conversation.updated" &&
      "conversation_id" in data && typeof data.conversation_id === "number" &&
      Number.isSafeInteger(data.conversation_id) && data.conversation_id > 0) {
    return { type: "conversation.updated", data: { conversation_id: data.conversation_id } };
  }
  if (event.type === "presence.updated") {
    const presence = data as { user_id?: unknown; online?: unknown; last_seen_at?: unknown };
    if (typeof presence.user_id === "number" && Number.isSafeInteger(presence.user_id) &&
        typeof presence.online === "boolean" &&
        (typeof presence.last_seen_at === "string" || presence.last_seen_at === null)) {
      return { type: "presence.updated", data: presence as PresenceUpdatedEvent["data"] };
    }
  }
  if (event.type === "typing.updated") {
    const typing = data as { conversation_id?: unknown; user_id?: unknown; is_typing?: unknown; expires_in?: unknown };
    if (typeof typing.conversation_id === "number" && Number.isSafeInteger(typing.conversation_id) &&
        typeof typing.user_id === "number" && Number.isSafeInteger(typing.user_id) &&
        typeof typing.is_typing === "boolean" && typeof typing.expires_in === "number") {
      return { type: "typing.updated", data: typing as TypingUpdatedEvent["data"] };
    }
  }
  if (event.type === "receipt.updated") {
    const receipt = data as { conversation_id?: unknown; message_id?: unknown; user_id?: unknown; delivered_at?: unknown; read_at?: unknown };
    if (typeof receipt.conversation_id === "number" && Number.isSafeInteger(receipt.conversation_id) &&
        typeof receipt.message_id === "number" && Number.isSafeInteger(receipt.message_id) &&
        typeof receipt.user_id === "number" && Number.isSafeInteger(receipt.user_id) &&
        (typeof receipt.delivered_at === "string" || receipt.delivered_at === null) &&
        (typeof receipt.read_at === "string" || receipt.read_at === null)) {
      return { type: "receipt.updated", data: receipt as ReceiptUpdatedEvent["data"] };
    }
  }
  if (event.type !== "message.created") return null;
  const message = data as Partial<MessageCreatedShape["data"]>;
  if (typeof message.id !== "number" || typeof message.conversation_id !== "number" ||
      typeof message.sender_id !== "number" || typeof message.client_message_id !== "string" ||
      typeof message.content !== "string" || typeof message.created_at !== "string" ||
      typeof message.sender_name !== "string" ||
      (typeof message.sender_avatar_url !== "string" && message.sender_avatar_url !== null)) return null;
  if ("status" in message && message.status !== "sent" &&
      message.status !== "delivered" && message.status !== "read") return null;
  if ("attachment" in message && message.attachment !== null && message.attachment !== undefined) {
    const att = message.attachment as Partial<NonNullable<MessageCreatedShape["data"]["attachment"]>>;
    if (
      typeof att.id !== "number" ||
      typeof att.original_filename !== "string" ||
      typeof att.content_type !== "string" ||
      typeof att.size_bytes !== "number" ||
      typeof att.is_image !== "boolean"
    ) {
      return null;
    }
  }
  return { type: "message.created", data: message as MessageCreatedEvent["data"] };
}

export default function useMessageSocket({
  enabled,
  onEvent,
  onConnected,
}: {
  enabled: boolean;
  onEvent: (event: RealtimeEvent) => void;
  onConnected: () => void;
}) {
  const { status, user, getCsrfToken, refreshSession } = useAuth();
  const onEventRef = useRef(onEvent);
  const onConnectedRef = useRef(onConnected);
  const getCsrfTokenRef = useRef(getCsrfToken);
  const refreshSessionRef = useRef(refreshSession);

  useEffect(() => { onEventRef.current = onEvent; }, [onEvent]);
  useEffect(() => { onConnectedRef.current = onConnected; }, [onConnected]);
  useEffect(() => { getCsrfTokenRef.current = getCsrfToken; }, [getCsrfToken]);
  useEffect(() => { refreshSessionRef.current = refreshSession; }, [refreshSession]);

  const userId = user?.id ?? null;

  useEffect(() => {
    const configuredUrl = process.env.NEXT_PUBLIC_BACKEND_WS_URL;
    if (!enabled || status !== "authenticated" || userId === null || !configuredUrl) return;
    let stopped = false;
    let authenticated = false;
    let socket: WebSocket | null = null;
    let retryTimer = 0;
    let heartbeat = 0;
    let attempts = 0;
    let stableSince = 0;
    let connecting = false;
    const onSendRequested = (event: Event) => {
      const outbound = (event as CustomEvent<OutboundRealtimeEvent>).detail;
      if (!outbound || !["typing.start", "typing.stop", "presence.subscribe"].includes(outbound.type) ||
          !Number.isSafeInteger(outbound.conversation_id) || outbound.conversation_id <= 0 ||
          !authenticated || socket?.readyState !== WebSocket.OPEN) return;
      socket.send(JSON.stringify(outbound));
    };

    const close = () => {
      authenticated = false;
      if (retryTimer) window.clearTimeout(retryTimer);
      if (heartbeat) window.clearInterval(heartbeat);
      socket?.close(1000, "Conversation closed");
      socket = null;
    };

    const connect = async () => {
      if (stopped || connecting || socket) return;
      if (typeof navigator !== "undefined" && !navigator.onLine) {
        scheduleRetry();
        return;
      }
      connecting = true;
      try {
        const csrf = await getCsrfTokenRef.current();
        const ticketResponse = await fetch("/api/v1/auth/ws-ticket", {
          method: "POST",
          headers: { "X-CSRF-Token": csrf },
          cache: "no-store",
        });
        if (ticketResponse.status === 401) {
          stopped = true;
          void refreshSessionRef.current();
          return;
        }
        if (ticketResponse.status === 429) {
          const value = Number(ticketResponse.headers.get("Retry-After"));
          const delay = Number.isFinite(value) && value > 0
            ? Math.min(value * 1000, MAX_RETRY_AFTER_MS)
            : undefined;
          scheduleRetry(delay);
          return;
        }
        if (!ticketResponse.ok) throw new Error("Ticket unavailable");
        const result: unknown = await ticketResponse.json();
        if (!result || typeof result !== "object" || typeof (result as { ticket?: unknown }).ticket !== "string") {
          throw new Error("Ticket unavailable");
        }
        const parsedUrl = new URL(configuredUrl);
        if ((parsedUrl.protocol !== "ws:" && parsedUrl.protocol !== "wss:") ||
            parsedUrl.username || parsedUrl.password ||
            parsedUrl.search || parsedUrl.hash ||
            (process.env.NODE_ENV === "production" && parsedUrl.protocol !== "wss:")) {
          throw new Error("WebSocket URL is invalid");
        }
        if (stopped) return;
        socket = new WebSocket(parsedUrl);
        const current = socket;
        current.onopen = () => {
          if (stopped) {
            current.close(1000, "Authentication ended");
            return;
          }
          current.send(JSON.stringify({ type: "auth", ticket: (result as { ticket: string }).ticket }));
        };
        current.onmessage = (message) => {
          if (stopped) return;
          if (typeof message.data !== "string" ||
              new TextEncoder().encode(message.data).byteLength > MAX_EVENT_BYTES) return;
          try {
            const value: unknown = JSON.parse(message.data);
            if (value && typeof value === "object" && (value as { type?: unknown }).type === "authenticated") {
              authenticated = true;
              stableSince ||= Date.now();
              heartbeat = window.setInterval(() => {
                if (current.readyState === WebSocket.OPEN) {
                  try { current.send('{"type":"ping"}'); } catch { current.close(); }
                }
              }, 15000);
              onConnectedRef.current();
              return;
            }
            const event = parseEvent(value);
            if (event) onEventRef.current(event);
          } catch {
            // Ignore malformed server frames; the REST cursor remains authoritative.
          }
        };
        current.onclose = (event) => {
          authenticated = false;
          if (socket === current) socket = null;
          if (heartbeat) window.clearInterval(heartbeat);
          heartbeat = 0;
          window.dispatchEvent(new Event("signal:message-socket-disconnected"));
          if (event.code === 4401) {
            stopped = true;
            void refreshSessionRef.current();
            return;
          }
          scheduleRetry();
        };
        current.onerror = () => current.close();
      } catch {
        scheduleRetry();
      } finally {
        connecting = false;
      }
    };

    const scheduleRetry = (retryAfterMs?: number) => {
      if (stopped || retryTimer) return;
      if (stableSince && Date.now() - stableSince >= 60000) attempts = 0;
      stableSince = 0;
      const delay = Math.max(
        Math.min(1000 * 2 ** attempts, MAX_RETRY_DELAY_MS),
        retryAfterMs ?? 0,
      );
      attempts = Math.min(attempts + 1, 30);
      retryTimer = window.setTimeout(() => {
        retryTimer = 0;
        void connect();
      }, delay);
    };

    const retryWhenOnline = () => {
      if (stopped || !navigator.onLine || socket) return;
      if (retryTimer) window.clearTimeout(retryTimer);
      retryTimer = 0;
      void connect();
    };

    window.addEventListener("online", retryWhenOnline);
    window.addEventListener("signal:send-realtime", onSendRequested);
    void connect();
    return () => {
      stopped = true;
      window.removeEventListener("online", retryWhenOnline);
      window.removeEventListener("signal:send-realtime", onSendRequested);
      close();
    };
  }, [enabled, status, userId]);
}
