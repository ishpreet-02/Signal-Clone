"use client";

import { useEffect, useRef } from "react";
import { useAuth } from "@/auth/auth-provider";

type MessageCreatedEvent = {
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
  };
};

function parseEvent(value: unknown): MessageCreatedEvent | null {
  if (!value || typeof value !== "object") return null;
  const event = value as Partial<MessageCreatedEvent>;
  const data = event.data;
  if (event.type !== "message.created" || !data || typeof data !== "object" ||
      typeof data.id !== "number" || typeof data.conversation_id !== "number" ||
      typeof data.sender_id !== "number" || typeof data.client_message_id !== "string" ||
      typeof data.content !== "string" || typeof data.created_at !== "string" ||
      typeof data.sender_name !== "string") return null;
  return event as MessageCreatedEvent;
}

export default function useMessageSocket({
  enabled,
  onMessage,
  onConnected,
}: {
  enabled: boolean;
  onMessage: (event: MessageCreatedEvent) => void;
  onConnected: () => void;
}) {
  const { status, user, getCsrfToken, refreshSession } = useAuth();
  const onMessageRef = useRef(onMessage);
  const onConnectedRef = useRef(onConnected);
  const getCsrfTokenRef = useRef(getCsrfToken);
  const refreshSessionRef = useRef(refreshSession);

  useEffect(() => { onMessageRef.current = onMessage; }, [onMessage]);
  useEffect(() => { onConnectedRef.current = onConnected; }, [onConnected]);
  useEffect(() => { getCsrfTokenRef.current = getCsrfToken; }, [getCsrfToken]);
  useEffect(() => { refreshSessionRef.current = refreshSession; }, [refreshSession]);

  useEffect(() => {
    const configuredUrl = process.env.NEXT_PUBLIC_BACKEND_WS_URL;
    if (!enabled || status !== "authenticated" || !user || !configuredUrl) return;
    let stopped = false;
    let socket: WebSocket | null = null;
    let retryTimer = 0;
    let heartbeat = 0;
    let attempts = 0;
    let stableSince = 0;

    const close = () => {
      if (retryTimer) window.clearTimeout(retryTimer);
      if (heartbeat) window.clearInterval(heartbeat);
      socket?.close(1000, "Conversation closed");
      socket = null;
    };

    const connect = async () => {
      if (stopped || attempts >= 10) return;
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
        if (!ticketResponse.ok) throw new Error("Ticket unavailable");
        const result: unknown = await ticketResponse.json();
        if (!result || typeof result !== "object" || typeof (result as { ticket?: unknown }).ticket !== "string") {
          throw new Error("Ticket unavailable");
        }
        const parsedUrl = new URL(configuredUrl);
        if ((parsedUrl.protocol !== "ws:" && parsedUrl.protocol !== "wss:") ||
            parsedUrl.username || parsedUrl.password ||
            (process.env.NODE_ENV === "production" && parsedUrl.protocol !== "wss:")) {
          throw new Error("WebSocket URL is invalid");
        }
        if (stopped) return;
        socket = new WebSocket(parsedUrl);
        const current = socket;
        current.onopen = () => {
          current.send(JSON.stringify({ type: "auth", ticket: (result as { ticket: string }).ticket }));
        };
        current.onmessage = (message) => {
          if (typeof message.data !== "string" || message.data.length > 20000) return;
          try {
            const value: unknown = JSON.parse(message.data);
            if (value && typeof value === "object" && (value as { type?: unknown }).type === "authenticated") {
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
            if (event) onMessageRef.current(event);
          } catch {
            // Ignore malformed server frames; the REST cursor remains authoritative.
          }
        };
        current.onclose = (event) => {
          if (socket === current) socket = null;
          if (heartbeat) window.clearInterval(heartbeat);
          heartbeat = 0;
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
      }
    };

    const scheduleRetry = () => {
      if (stopped || retryTimer || attempts >= 10) return;
      if (stableSince && Date.now() - stableSince >= 60000) attempts = 0;
      stableSince = 0;
      const delay = Math.min(1000 * 2 ** attempts, 15000);
      attempts += 1;
      retryTimer = window.setTimeout(() => {
        retryTimer = 0;
        void connect();
      }, delay);
    };

    void connect();
    return () => {
      stopped = true;
      close();
    };
  }, [enabled, status, user]);
}
