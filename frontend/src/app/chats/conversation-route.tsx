"use client";

import { useParams, useRouter } from "next/navigation";
import Image from "next/image";
import { useCallback, useEffect, useRef, useState } from "react";
import { useAuth } from "@/auth/auth-provider";
import ChatFrame from "./chat-frame";
import ConversationHeader from "./conversation-header";
import MessageComposer from "./message-composer";
import MessageList from "./message-list";
import type { ConversationMessage } from "./conversation-types";
import { ComingSoonDialog, ConfirmationDialog } from "./conversation-dialogs";
import "./chats.css";
import type { DevelopmentConversationFixture } from "./fixtures/development-conversations";

const developmentFixtureIds = ["development-preview", "development-direct-preview"];
type ConversationApi = {
  id: number;
  type: "direct" | "group";
  current_user_role: "admin" | "member";
  member_count: number;
  display_name: string;
  avatar_url: string | null;
  participants: Array<{ id: number; display_name: string | null; phone_number: string; avatar_url: string | null; role: "admin" | "member" }>;
  message_request_status: "pending" | "accepted" | "blocked" | null;
  message_request_direction: "incoming" | "outgoing" | null;
  message_request_blocked_by_me: boolean;
  message_request_accepted_at: string | null;
  updated_at: string;
};
type ConversationLoad = { id: string; status: "ready" | "error" | "missing"; data?: ConversationApi };
type MessageApi = {
  id: number;
  conversation_id: number;
  sender_id: number;
  client_message_id: string;
  content: string;
  created_at: string;
  sender_name: string;
  sender_avatar_url: string | null;
  status?: "sent" | "delivered" | "read";
};
type ReceiptApi = { conversation_id: number; message_id: number; user_id: number; delivered_at: string | null; read_at: string | null };
type MessagePageApi = { messages: MessageApi[]; has_more: boolean; next_before_id: number | null; next_after_id: number | null };

function toChatMessage(message: MessageApi, currentUserId: number): ConversationMessage {
  return {
    id: String(message.id),
    senderId: message.sender_id,
    senderName: message.sender_name,
    senderAvatarUrl: message.sender_avatar_url,
    text: message.content,
    createdAt: message.created_at,
    status: message.sender_id === currentUserId ? (message.status ?? "sent") : undefined,
    clientMessageId: message.client_message_id,
  };
}

function mergeMessages(current: ConversationMessage[], incoming: ConversationMessage[]) {
  const byId = new Map(current.map((message) => [message.id, message]));
  const byClientId = new Map(current.filter((message) => message.clientMessageId).map((message) => [message.clientMessageId!, message]));
  for (const message of incoming) {
    const matched = byId.get(message.id) ?? (message.clientMessageId ? byClientId.get(message.clientMessageId) : undefined);
    if (matched) byId.delete(matched.id);
    byId.set(message.id, { ...matched, ...message });
    if (message.clientMessageId) byClientId.set(message.clientMessageId, byId.get(message.id)!);
  }
  return [...byId.values()].sort((left, right) => {
    const a = Number(left.id);
    const b = Number(right.id);
    if (Number.isFinite(a) && Number.isFinite(b)) return a - b;
    return new Date(left.createdAt).getTime() - new Date(right.createdAt).getTime();
  });
}

function emitSidebarRefresh() {
  window.dispatchEvent(new Event("signal:conversations-refresh"));
}

function presenceLabel(online: boolean | null, lastSeenAt: string | null, now: number): string | undefined {
  if (online === true) return "Online";
  if (!lastSeenAt) return undefined;
  const timestamp = new Date(lastSeenAt).getTime();
  if (!Number.isFinite(timestamp)) return undefined;
  const elapsedMinutes = Math.max(0, Math.floor((now - timestamp) / 60_000));
  if (elapsedMinutes < 1) return "Last seen just now";
  if (elapsedMinutes < 60) return `Last seen ${elapsedMinutes} minute${elapsedMinutes === 1 ? "" : "s"} ago`;
  const elapsedHours = Math.floor(elapsedMinutes / 60);
  if (elapsedHours < 24) return `Last seen ${elapsedHours} hour${elapsedHours === 1 ? "" : "s"} ago`;
  return `Last seen ${new Intl.DateTimeFormat(undefined, { month: "short", day: "numeric" }).format(new Date(timestamp))}`;
}

function RouteStatus({ children, error, onRetry }: { children: string; error?: boolean; onRetry?: () => void }) {
  return <main className="auth-route-status" role={error ? "alert" : "status"}>
    <p>{children}</p>{error && onRetry && <button type="button" onClick={onRetry}>Try again</button>}
  </main>;
}

export default function ConversationRoute() {
  const params = useParams<{ id: string }>();
  const router = useRouter();
  const { user, status, error, refreshSession, getCsrfToken } = useAuth();
  const [comingSoon, setComingSoon] = useState("");
  const [requestAction, setRequestAction] = useState<"accept" | "block" | null>(null);
  const [requestError, setRequestError] = useState("");
  const [confirmBlock, setConfirmBlock] = useState(false);
  const [showRequestMenu, setShowRequestMenu] = useState(false);
  const [fixture, setFixture] = useState<DevelopmentConversationFixture | null>(null);
  const [conversationLoad, setConversationLoad] = useState<ConversationLoad | null>(null);
  const [messages, setMessages] = useState<ConversationMessage[]>([]);
  const [messageState, setMessageState] = useState<"loading" | "ready" | "error">("loading");
  const [messageError, setMessageError] = useState("");
  const [hasMoreOlder, setHasMoreOlder] = useState(false);
  const [loadingOlder, setLoadingOlder] = useState(false);
  const [typingState, setTypingState] = useState<{ conversationId: string | null; users: string[] }>({ conversationId: null, users: [] });
  const [peerPresence, setPeerPresence] = useState<{ conversationId: string | null; online: boolean | null; lastSeenAt: string | null }>({ conversationId: null, online: null, lastSeenAt: null });
  const [presenceNow, setPresenceNow] = useState(() => Date.now());
  const activeConversationIdRef = useRef<string | null>(null);
  const activeUserIdRef = useRef<number | null>(null);
  const messagesRef = useRef<ConversationMessage[]>([]);
  const olderCursor = useRef<number | null>(null);
  const olderRequest = useRef(false);
  const sendRequests = useRef(new Set<string>());
  const requestActionInFlight = useRef(false);
  const receiptQueue = useRef(new Map<number, Map<"delivered" | "read", Set<number>>>());
  const receiptTimer = useRef<ReturnType<typeof setTimeout> | null>(null);
  const typingExpiry = useRef(new Map<number, ReturnType<typeof setTimeout>>());

  const sendRealtime = useCallback((type: "typing.start" | "typing.stop" | "presence.subscribe", conversationId: number) => {
    window.dispatchEvent(new CustomEvent("signal:send-realtime", {
      detail: { type, conversation_id: conversationId },
    }));
  }, []);

  const flushReceipts = useCallback(async () => {
    const pending = receiptQueue.current;
    receiptQueue.current = new Map();
    receiptTimer.current = null;
    if (!user || activeUserIdRef.current !== user.id) return;
    try {
      const csrf = await getCsrfToken();
      for (const [conversationId, statuses] of pending) {
        for (const status of ["delivered", "read"] as const) {
          const messageIds = [...(statuses.get(status) ?? [])];
          for (let offset = 0; offset < messageIds.length; offset += 100) {
            if (activeUserIdRef.current !== user.id) return;
            const response = await fetch(`/api/v1/conversations/${conversationId}/receipts`, {
              method: "POST",
              headers: { "Content-Type": "application/json", "X-CSRF-Token": csrf },
              body: JSON.stringify({ status, message_ids: messageIds.slice(offset, offset + 100) }),
            });
            if (response.status === 401) { void refreshSession(); return; }
            if (!response.ok) throw new Error("Receipt acknowledgment failed.");
            emitSidebarRefresh();
          }
        }
      }
    } catch {
      // Reconnection synchronization and visible-message observation can retry.
    }
  }, [getCsrfToken, refreshSession, user]);

  const queueReceipt = useCallback((conversationId: number, status: "delivered" | "read", messageId: string) => {
    const numericId = Number(messageId);
    if (!Number.isSafeInteger(conversationId) || conversationId <= 0 ||
        !Number.isSafeInteger(numericId) || numericId <= 0) return;
    const statuses = receiptQueue.current.get(conversationId) ?? new Map<"delivered" | "read", Set<number>>();
    const ids = statuses.get(status) ?? new Set<number>();
    ids.add(numericId);
    statuses.set(status, ids);
    receiptQueue.current.set(conversationId, statuses);
    if (!receiptTimer.current) receiptTimer.current = setTimeout(() => void flushReceipts(), 120);
  }, [flushReceipts]);

  const replaceMessages = useCallback((next: ConversationMessage[]) => {
    messagesRef.current = next;
    setMessages(next);
  }, []);

  const mergeIntoMessages = useCallback((incoming: ConversationMessage[]) => {
    const next = mergeMessages(messagesRef.current, incoming);
    messagesRef.current = next;
    setMessages(next);
  }, []);

  useEffect(() => {
    if (process.env.NODE_ENV !== "development" || !developmentFixtureIds.includes(params.id)) return;
    let active = true;
    void import("./fixtures/development-conversations").then((module) => {
      if (active) setFixture(module.developmentConversationFixtures[params.id] ?? null);
    });
    return () => { active = false; };
  }, [params.id]);

  const loadConversation = useCallback(async (id: string, isActive: () => boolean = () => true) => {
    try {
      const response = await fetch(`/api/v1/conversations/${id}`, { cache: "no-store" });
      if (response.status === 404) {
        if (isActive()) setConversationLoad({ id, status: "missing" });
        return;
      }
      if (response.status === 401) {
        void refreshSession();
        throw new Error("Session expired.");
      }
      if (!response.ok) throw new Error("Unable to load this conversation.");
      const data = await response.json() as ConversationApi;
      if (isActive()) setConversationLoad({ id, status: "ready", data });
    } catch {
      if (isActive()) setConversationLoad({ id, status: "error" });
    }
  }, [refreshSession]);

  useEffect(() => {
    const isDevelopmentFixture = process.env.NODE_ENV === "development" && developmentFixtureIds.includes(params.id);
    if (isDevelopmentFixture || status !== "authenticated" || !user) return;
    if (!/^[1-9][0-9]*$/.test(params.id)) return;
    let active = true;
    const timer = window.setTimeout(() => void loadConversation(params.id, () => active), 0);
    return () => { active = false; window.clearTimeout(timer); };
  }, [loadConversation, params.id, status, user]);

  const isDevelopmentFixture = process.env.NODE_ENV === "development" && developmentFixtureIds.includes(params.id);
  const currentLoad = conversationLoad?.id === params.id ? conversationLoad : null;
  const activeConversationId = !isDevelopmentFixture && currentLoad?.status === "ready" && currentLoad.data
    ? String(currentLoad.data.id)
    : null;
  const realtimeAllowed = currentLoad?.data?.type === "group" || currentLoad?.data?.message_request_status === "accepted";
  const typingUsers = typingState.conversationId === activeConversationId ? typingState.users : [];
  const peerOnline = peerPresence.conversationId === activeConversationId ? peerPresence.online : null;
  const peerLastSeenAt = peerPresence.conversationId === activeConversationId ? peerPresence.lastSeenAt : null;
  useEffect(() => {
    if (peerOnline !== false || !peerLastSeenAt) return;
    const update = () => setPresenceNow(Date.now());
    update();
    const timer = window.setInterval(update, 60_000);
    return () => window.clearInterval(timer);
  }, [peerLastSeenAt, peerOnline]);
  useEffect(() => {
    activeConversationIdRef.current = activeConversationId;
  }, [activeConversationId]);
  useEffect(() => {
    activeUserIdRef.current = user?.id ?? null;
  }, [user?.id]);
  const loadMessages = useCallback(async (id: string, isActive: () => boolean = () => true) => {
    setMessageState("loading");
    setMessageError("");
    setHasMoreOlder(false);
    olderCursor.current = null;
    olderRequest.current = false;
    replaceMessages([]);
    try {
      const response = await fetch(`/api/v1/conversations/${id}/messages?limit=50`, { cache: "no-store" });
      if (response.status === 401) {
        void refreshSession();
        throw new Error("Your session has expired.");
      }
      if (!response.ok) throw new Error("Unable to load messages. Try again.");
      const page = await response.json() as MessagePageApi;
      if (!isActive()) return;
      for (const message of page.messages) {
        if (message.sender_id !== user?.id) queueReceipt(message.conversation_id, "delivered", String(message.id));
      }
      mergeIntoMessages(page.messages.map((message) => toChatMessage(message, user!.id)));
      setHasMoreOlder(page.has_more);
      olderCursor.current = page.next_before_id;
      setMessageState("ready");
    } catch (cause) {
      if (isActive()) {
        setMessageError(cause instanceof Error ? cause.message : "Unable to load messages. Try again.");
        setMessageState("error");
      }
    }
  }, [mergeIntoMessages, queueReceipt, refreshSession, replaceMessages, user]);

  useEffect(() => {
    if (status !== "authenticated" || !user || !activeConversationId) return;
    let active = true;
    const id = activeConversationId;
    const timer = window.setTimeout(() => void loadMessages(id, () => active), 0);
    return () => { active = false; window.clearTimeout(timer); };
  }, [activeConversationId, loadMessages, status, user]);

  const loadOlder = useCallback(async () => {
    const id = activeConversationId;
    const userId = user?.id;
    const cursor = olderCursor.current;
    if (!id || userId === undefined || cursor === null || olderRequest.current) return;
    olderRequest.current = true;
    setLoadingOlder(true);
    try {
      const response = await fetch(`/api/v1/conversations/${id}/messages?before_id=${cursor}&limit=50`, { cache: "no-store" });
      if (response.status === 401) {
        void refreshSession();
        throw new Error("Your session has expired.");
      }
      if (!response.ok) throw new Error("Earlier messages could not be loaded.");
      const page = await response.json() as MessagePageApi;
      if (activeConversationIdRef.current !== id || activeUserIdRef.current !== userId) return;
      for (const message of page.messages) {
        if (message.sender_id !== userId) queueReceipt(message.conversation_id, "delivered", String(message.id));
      }
      mergeIntoMessages(page.messages.map((message) => toChatMessage(message, userId)));
      setHasMoreOlder(page.has_more);
      olderCursor.current = page.next_before_id;
    } catch (cause) {
      if (activeConversationIdRef.current === id && activeUserIdRef.current === userId) {
        setMessageError(cause instanceof Error ? cause.message : "Earlier messages could not be loaded.");
      }
    } finally {
      olderRequest.current = false;
      if (activeConversationIdRef.current === id && activeUserIdRef.current === userId) {
        setLoadingOlder(false);
      }
    }
  }, [activeConversationId, mergeIntoMessages, queueReceipt, refreshSession, user]);

  const synchronizeMessages = useCallback(async () => {
    const id = activeConversationId;
    if (!id || !user) return;
    let cursor = messagesRef.current.reduce((latest, message) => {
      const idValue = Number(message.id);
      return Number.isSafeInteger(idValue) ? Math.max(latest, idValue) : latest;
    }, 0);
    let more = true;
    while (more) {
      const response = await fetch(`/api/v1/conversations/${id}/messages?after_id=${cursor}&limit=100`, { cache: "no-store" });
      if (response.status === 401) {
        void refreshSession();
        return;
      }
      if (!response.ok) return;
      const page = await response.json() as MessagePageApi;
      if (activeConversationIdRef.current !== id) return;
      if (activeUserIdRef.current !== user.id) return;
      for (const message of page.messages) {
        if (message.sender_id !== user.id) queueReceipt(message.conversation_id, "delivered", String(message.id));
      }
      mergeIntoMessages(page.messages.map((message) => toChatMessage(message, user.id)));
      if (!page.has_more || page.next_after_id === null) more = false;
      else cursor = page.next_after_id;
    }
    await loadConversation(id, () =>
      activeConversationIdRef.current === id && activeUserIdRef.current === user.id
    );
    emitSidebarRefresh();
  }, [activeConversationId, loadConversation, mergeIntoMessages, queueReceipt, refreshSession, user]);

  useEffect(() => {
    function onMessage(event: Event) {
      const message = (event as CustomEvent<MessageApi>).detail;
      if (!message || !user || activeUserIdRef.current !== user.id) return;
      if (message.sender_id !== user.id) {
        emitSidebarRefresh();
      }
      if (String(message.conversation_id) !== activeConversationId) return;
      mergeIntoMessages([toChatMessage(message, user.id)]);
      void loadConversation(activeConversationId, () =>
        activeConversationIdRef.current === activeConversationId &&
        activeUserIdRef.current === user.id
      );
    }
    function onConversationUpdated(event: Event) {
      const data = (event as CustomEvent<{ conversation_id: number }>).detail;
      if (!data || String(data.conversation_id) !== activeConversationId ||
          !user || activeUserIdRef.current !== user.id) return;
      void loadConversation(activeConversationId, () =>
        activeConversationIdRef.current === activeConversationId &&
        activeUserIdRef.current === user.id
      );
    }
    function onReceiptUpdated(event: Event) {
      const receipt = (event as CustomEvent<ReceiptApi>).detail;
      if (!receipt || String(receipt.conversation_id) !== activeConversationId ||
          receipt.user_id === user?.id) return;
      const status = receipt.read_at ? "read" : receipt.delivered_at ? "delivered" : "sent";
      const current = messagesRef.current.find((message) => message.id === String(receipt.message_id));
      if (!current || current.senderId !== user?.id) return;
      mergeIntoMessages([{ ...current, status }]);
    }
    function onTypingUpdated(event: Event) {
      const typing = (event as CustomEvent<{ conversation_id: number; user_id: number; is_typing: boolean; expires_in: number }>).detail;
      if (!typing || String(typing.conversation_id) !== activeConversationId ||
          typing.user_id === user?.id || !realtimeAllowed) return;
      const name = currentLoad?.data?.participants.find((participant) => participant.id === typing.user_id)?.display_name ||
        currentLoad?.data?.participants.find((participant) => participant.id === typing.user_id)?.phone_number;
      if (!name) return;
      const existing = typingExpiry.current.get(typing.user_id);
      if (existing) clearTimeout(existing);
      if (!typing.is_typing) {
        typingExpiry.current.delete(typing.user_id);
        setTypingState((state) => ({
          conversationId: activeConversationId,
          users: (state.conversationId === activeConversationId ? state.users : [])
            .filter((userName) => userName !== name),
        }));
        return;
      }
      setTypingState((state) => {
        const users = state.conversationId === activeConversationId ? state.users : [];
        return { conversationId: activeConversationId, users: users.includes(name) ? users : [...users, name] };
      });
      typingExpiry.current.set(typing.user_id, setTimeout(() => {
        typingExpiry.current.delete(typing.user_id);
        setTypingState((state) => ({
          conversationId: activeConversationId,
          users: (state.conversationId === activeConversationId ? state.users : [])
            .filter((userName) => userName !== name),
        }));
      }, Math.min(Math.max(typing.expires_in, 1), 10) * 1000));
    }
    function onPresenceUpdated(event: Event) {
      const presence = (event as CustomEvent<{ user_id: number; online: boolean; last_seen_at: string | null }>).detail;
      const peerId = currentLoad?.data?.participants.find((participant) => participant.id !== user?.id)?.id;
      if (!presence || !realtimeAllowed || presence.user_id !== peerId) return;
      setPeerPresence({
        conversationId: activeConversationId,
        online: presence.online,
        lastSeenAt: presence.last_seen_at,
      });
    }
    function onConnected() {
      if (activeConversationId && realtimeAllowed) {
        sendRealtime("presence.subscribe", Number(activeConversationId));
      }
      void synchronizeMessages();
    }
    function onDisconnected() {
      setTypingState({ conversationId: null, users: [] });
      for (const timer of typingExpiry.current.values()) clearTimeout(timer);
      typingExpiry.current.clear();
      setPeerPresence({ conversationId: null, online: null, lastSeenAt: null });
    }
    const onProfileUpdated = () => {
      if (activeConversationId) {
        void loadConversation(activeConversationId);
      }
    };
    window.addEventListener("signal:message-created", onMessage);
    window.addEventListener("signal:conversation-updated", onConversationUpdated);
    window.addEventListener("signal:receipt-updated", onReceiptUpdated);
    window.addEventListener("signal:typing-updated", onTypingUpdated);
    window.addEventListener("signal:presence-updated", onPresenceUpdated);
    window.addEventListener("signal:message-socket-connected", onConnected);
    window.addEventListener("signal:message-socket-disconnected", onDisconnected);
    window.addEventListener("signal:profile-updated", onProfileUpdated);
    return () => {
      window.removeEventListener("signal:message-created", onMessage);
      window.removeEventListener("signal:conversation-updated", onConversationUpdated);
      window.removeEventListener("signal:receipt-updated", onReceiptUpdated);
      window.removeEventListener("signal:typing-updated", onTypingUpdated);
      window.removeEventListener("signal:presence-updated", onPresenceUpdated);
      window.removeEventListener("signal:message-socket-connected", onConnected);
      window.removeEventListener("signal:message-socket-disconnected", onDisconnected);
      window.removeEventListener("signal:profile-updated", onProfileUpdated);
    };
  }, [activeConversationId, currentLoad?.data, loadConversation, mergeIntoMessages, queueReceipt, realtimeAllowed, sendRealtime, synchronizeMessages, user]);

  useEffect(() => {
    const expiryTimers = typingExpiry.current;
    for (const timer of expiryTimers.values()) clearTimeout(timer);
    expiryTimers.clear();
    if (activeConversationId && realtimeAllowed) {
      sendRealtime("presence.subscribe", Number(activeConversationId));
    }
    return () => {
      for (const timer of expiryTimers.values()) clearTimeout(timer);
      expiryTimers.clear();
    };
  }, [activeConversationId, realtimeAllowed, sendRealtime, user?.id]);

  const handleTyping = useCallback((typing: boolean) => {
    if (!activeConversationId || !realtimeAllowed) return;
    sendRealtime(typing ? "typing.start" : "typing.stop", Number(activeConversationId));
  }, [activeConversationId, realtimeAllowed, sendRealtime]);

  const markMessageViewed = useCallback((messageId: string) => {
    if (realtimeAllowed && document.visibilityState === "visible") {
      queueReceipt(Number(activeConversationId), "read", messageId);
    }
  }, [activeConversationId, queueReceipt, realtimeAllowed]);

  const sendMessage = useCallback(async (content: string, clientMessageId: string) => {
    const id = activeConversationId;
    if (!id || !user || sendRequests.current.has(clientMessageId)) return "A message request is already in progress.";
    if (realtimeAllowed) sendRealtime("typing.stop", Number(id));
    sendRequests.current.add(clientMessageId);
    const optimistic: ConversationMessage = {
      id: `pending:${clientMessageId}`,
      senderId: user.id,
      senderName: user.display_name || user.phone_number,
      senderAvatarUrl: user.avatar_url,
      text: content,
      createdAt: new Date().toISOString(),
      status: "sending",
      clientMessageId,
    };
    mergeIntoMessages([optimistic]);
    try {
      const csrf = await getCsrfToken();
      const response = await fetch(`/api/v1/conversations/${id}/messages`, {
        method: "POST",
        headers: { "Content-Type": "application/json", "X-CSRF-Token": csrf },
        body: JSON.stringify({ client_message_id: clientMessageId, content }),
      });
      if (response.status === 401) {
        void refreshSession();
        return "Your session expired. Sign in again before sending.";
      }
      if (response.status === 403) {
        const body = await response.json().catch(() => null) as { detail?: string } | null;
        if (body?.detail?.toLowerCase().includes("blocked")) {
          void loadConversation(id, () => activeConversationIdRef.current === id);
          return "This conversation is blocked.";
        }
        if (body?.detail?.toLowerCase().includes("accept this message request")) {
          void loadConversation(id, () => activeConversationIdRef.current === id);
          return "Accept this message request before replying.";
        }
        return "This send could not be verified. Refresh and try again.";
      }
      if (response.status === 409) return "This message could not be retried safely. Edit it and send again.";
      if (!response.ok) return response.status === 422
        ? "The server rejected this message. Shorten it and try again."
        : "Message was not saved. Check your connection and try again.";
      const saved = await response.json() as MessageApi;
      if (activeConversationIdRef.current === id && activeUserIdRef.current === user.id) {
        mergeIntoMessages([toChatMessage(saved, user.id)]);
      }
      emitSidebarRefresh();
      void loadConversation(id, () =>
        activeConversationIdRef.current === id && activeUserIdRef.current === user.id
      );
      return true;
    } catch {
      return "Message was not saved. Check your connection and try again.";
    } finally {
      sendRequests.current.delete(clientMessageId);
      if (activeConversationIdRef.current === id && activeUserIdRef.current === user?.id &&
          messagesRef.current.some((message) => message.id === `pending:${clientMessageId}`)) {
        mergeIntoMessages([{
          ...messagesRef.current.find((message) => message.id === `pending:${clientMessageId}`)!,
          status: "failed",
        }]);
      }
    }
  }, [activeConversationId, getCsrfToken, loadConversation, mergeIntoMessages, realtimeAllowed, refreshSession, sendRealtime, user]);

  const performRequestAction = useCallback(async (action: "accept" | "block") => {
    const id = activeConversationId;
    const userId = user?.id;
    if (!id || userId === undefined || requestActionInFlight.current) return;
    requestActionInFlight.current = true;
    setRequestError("");
    setRequestAction(action);
    try {
      const csrf = await getCsrfToken();
      const response = await fetch(`/api/v1/conversations/${id}/request/${action}`, {
        method: "POST",
        headers: { "X-CSRF-Token": csrf },
      });
      if (response.status === 401) {
        void refreshSession();
        throw new Error("Your session expired. Sign in again.");
      }
      if (!response.ok) {
        const body = await response.json().catch(() => null) as { detail?: string } | null;
        throw new Error(body?.detail || (response.status === 403
          ? "This action could not be verified. Refresh and try again."
          : "Unable to update this message request."));
      }
      setConfirmBlock(false);
      await loadConversation(id, () =>
        activeConversationIdRef.current === id && activeUserIdRef.current === userId
      );
      emitSidebarRefresh();
    } catch (cause) {
      setRequestError(cause instanceof Error ? cause.message : "Unable to update this message request.");
    } finally {
      requestActionInFlight.current = false;
      setRequestAction(null);
    }
  }, [activeConversationId, getCsrfToken, loadConversation, refreshSession, user]);

  if (status === "loading" || status === "unauthenticated" ||
      (status === "authenticated" && (!user || !user.profile_complete))) {
    return <RouteStatus>Loading…</RouteStatus>;
  }
  if (status === "error") return <RouteStatus error onRetry={() => void refreshSession()}>{error}</RouteStatus>;
  if (!user) return <RouteStatus>Conversation unavailable.</RouteStatus>;

  const activeFixture = fixture?.conversation.id === params.id ? fixture : null;
  if (!activeFixture && isDevelopmentFixture) return <RouteStatus>Loading conversation…</RouteStatus>;
  if (!activeFixture && !/^[1-9][0-9]*$/.test(params.id)) return <RouteStatus>Conversation unavailable.</RouteStatus>;
  if (!activeFixture && currentLoad?.status === "missing") return <RouteStatus>Conversation unavailable.</RouteStatus>;
  if (!activeFixture && currentLoad?.status === "error") return <RouteStatus error onRetry={() => {
    setConversationLoad(null);
    void loadConversation(params.id);
  }}>Unable to load this conversation.</RouteStatus>;
  if (!activeFixture && (!currentLoad || currentLoad.status !== "ready" || !currentLoad.data)) return <RouteStatus>Loading conversation…</RouteStatus>;

  const conversation = currentLoad?.data;
  const currentConversation = activeFixture
    ? activeFixture.conversation
    : {
      id: String(conversation!.id),
      name: conversation!.display_name,
      avatarUrl: conversation!.avatar_url,
      isGroup: conversation!.type === "group",
      updatedAt: conversation!.updated_at,
      statusText: conversation!.type === "direct"
        ? presenceLabel(peerOnline, peerLastSeenAt, presenceNow)
        : `${conversation!.member_count} members`,
      phoneNumber: conversation!.type === "direct"
        ? conversation!.participants.find((participant) => participant.id !== user.id)?.phone_number
        : undefined,
      members: conversation!.participants.map((participant) => ({
        id: participant.id,
        name: participant.display_name || participant.phone_number,
        avatarUrl: participant.avatar_url,
        role: participant.role,
      })),
      currentUserRole: conversation!.current_user_role,
      messageRequestStatus: conversation!.message_request_status,
      messageRequestDirection: conversation!.message_request_direction,
      messageRequestBlockedByMe: conversation!.message_request_blocked_by_me,
      messageRequestAcceptedAt: conversation!.message_request_accepted_at,
    };

  const incomingRequest = !activeFixture && !currentConversation.isGroup &&
    currentConversation.messageRequestStatus === "pending" &&
    currentConversation.messageRequestDirection === "incoming";
  const requestProfile = incomingRequest ? (
    <section className="message-request-profile" aria-label="Message request details">
      <div className="message-request-avatar" aria-hidden="true">
        {currentConversation.avatarUrl
          ? <Image src={currentConversation.avatarUrl} alt="" width={80} height={80} unoptimized />
          : currentConversation.name.slice(0, 1).toUpperCase()}
      </div>
      <h2>{currentConversation.name}</h2>
      <span className="message-request-unverified">Name not verified</span>
      <p>No groups in common</p>
    </section>
  ) : undefined;

  const acceptedRequest = !activeFixture && !currentConversation.isGroup &&
    currentConversation.messageRequestStatus === "accepted" &&
    !!currentConversation.messageRequestAcceptedAt;
  const acceptanceEvent = acceptedRequest && currentConversation.messageRequestAcceptedAt
    ? {
      id: `request-accepted:${currentConversation.id}`,
      createdAt: currentConversation.messageRequestAcceptedAt,
      text: currentConversation.messageRequestDirection === "incoming"
        ? `You accepted ${currentConversation.name}'s message request`
        : `${currentConversation.name} accepted your message request`,
    }
    : undefined;
  const blockedRequest = !activeFixture && currentConversation.messageRequestStatus === "blocked";

  return (
    <ChatFrame activeConversation>
      <div className="active-conversation">
        <ConversationHeader
          conversation={currentConversation}
          currentUserId={user.id}
          onConversationChanged={() => activeConversationId && void loadConversation(activeConversationId)}
          onLeaveGroup={() => router.push("/chats")}
          onBack={() => router.push("/chats")}
        />
        <MessageList
          messages={activeFixture?.messages ?? messages}
          currentUserId={activeFixture?.currentUserId ?? user.id}
          isGroup={currentConversation.isGroup}
          unreadAfterMessageId={activeFixture?.unreadAfterMessageId}
          typingUsers={activeFixture?.typingUsers ?? typingUsers}
          onMessageViewed={!activeFixture ? markMessageViewed : undefined}
          hasMoreOlder={!activeFixture && hasMoreOlder}
          loadingOlder={loadingOlder}
          onLoadOlder={() => void loadOlder()}
          loading={!activeFixture && messageState === "loading"}
          error={!activeFixture ? messageError : ""}
          onRetry={() => activeConversationId && void loadMessages(activeConversationId)}
          intro={requestProfile}
          acceptanceEvent={acceptanceEvent}
        />
        {incomingRequest && <section className="message-request-review" aria-labelledby="message-request-title">
          <strong id="message-request-title">This person is not in your contacts</strong>
          <p>If you accept, this person can message or call you.</p>
          {requestError && <p className="message-request-error" role="alert">{requestError}</p>}
          <div className="message-request-actions">
            <button type="button" className="message-request-block" onClick={() => setConfirmBlock(true)} disabled={!!requestAction}>Block</button>
            <button type="button" className="message-request-report" onClick={() => setComingSoon("Report")}>Report</button>
            <button type="button" className="message-request-accept" onClick={() => void performRequestAction("accept")} disabled={!!requestAction}>
              {requestAction === "accept" ? "Accepting…" : "Accept"}
            </button>
          </div>
        </section>}
        {acceptedRequest && <div className="message-request-accepted" role="status">
          <button type="button" aria-expanded={showRequestMenu} onClick={() => setShowRequestMenu((open) => !open)}>Block or Report...</button>
          {showRequestMenu && <div className="message-request-safety-actions">
            <button type="button" onClick={() => { setShowRequestMenu(false); setConfirmBlock(true); }}>Block</button>
            <button type="button" onClick={() => { setShowRequestMenu(false); setComingSoon("Report"); }}>Report</button>
          </div>}
          {requestError && <p className="message-request-error" role="alert">{requestError}</p>}
        </div>}
        {blockedRequest ? <div className="message-request-blocked" role="status">
          {currentConversation.messageRequestBlockedByMe ? "You blocked this conversation." : "This conversation is blocked."}
        </div> : incomingRequest ? null : (
          <MessageComposer
          disabled={activeFixture ? false : messageState !== "ready" || blockedRequest}
            onSend={activeFixture ? async () => false : sendMessage}
            onTyping={!activeFixture && realtimeAllowed ? handleTyping : undefined}
            onEmoji={() => setComingSoon("Emoji picker")}
            onAttachment={() => setComingSoon("Attachments")}
          />
        )}
      </div>
      <ComingSoonDialog feature={comingSoon} open={!!comingSoon} onClose={() => setComingSoon("")} />
      <ConfirmationDialog
        open={confirmBlock}
        title="Block this conversation?"
        description="You will not receive new messages in this conversation. Existing messages will remain available."
        confirmLabel={requestAction === "block" ? "Blocking…" : "Block"}
        onCancel={() => setConfirmBlock(false)}
        onConfirm={() => void performRequestAction("block")}
      />
    </ChatFrame>
  );
}
