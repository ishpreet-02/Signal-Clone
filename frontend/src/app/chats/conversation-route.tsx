"use client";

import { useParams, useRouter } from "next/navigation";
import Image from "next/image";
import { useCallback, useEffect, useRef, useState } from "react";
import { useAuth } from "@/auth/auth-provider";
import { getBackendHttpOrigin } from "./backend-origin";
import ChatFrame from "./chat-frame";
import {
  mergeMessages,
  toChatMessage,
  useChatStore,
  type CachedConversationEntry,
  type ConversationApiItem,
  type MessageApiItem,
  type MessagePageApiItem,
} from "./chat-store-provider";
import ConversationHeader from "./conversation-header";
import MessageComposer from "./message-composer";
import MessageList from "./message-list";
import type { ConversationMessage } from "./conversation-types";
import { ComingSoonDialog, ConfirmationDialog } from "./conversation-dialogs";
import "./chats.css";
import type { DevelopmentConversationFixture } from "./fixtures/development-conversations";

const developmentFixtureIds = ["development-preview", "development-direct-preview"];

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

function WorkspaceStatus({
  children,
  error,
  onRetry,
  fullScreen = false,
}: {
  children: string;
  error?: boolean;
  onRetry?: () => void;
  fullScreen?: boolean;
}) {
  const className = fullScreen ? "auth-route-status" : "conversation-workspace-loading";
  if (fullScreen) {
    return (
      <main className={className} role={error ? "alert" : "status"}>
        <p>{children}</p>
        {error && onRetry && <button type="button" onClick={onRetry}>Try again</button>}
      </main>
    );
  }
  return (
    <div className={className} role={error ? "alert" : "status"}>
      <p>{children}</p>
      {error && onRetry && <button type="button" onClick={onRetry}>Try again</button>}
    </div>
  );
}

export default function ConversationRoute() {
  const params = useParams<{ id: string }>();
  const router = useRouter();
  const { user, status, error, refreshSession, getCsrfToken } = useAuth();
  const {
    conversations,
    cachedConversations,
    refreshConversations,
    upsertConversationMeta,
    upsertConversationMessages,
    invalidateCachedConversation,
    markConversationCleared,
  } = useChatStore();

  const [comingSoon, setComingSoon] = useState("");
  const [requestAction, setRequestAction] = useState<"accept" | "block" | "unblock" | null>(null);
  const [requestError, setRequestError] = useState("");
  const [clearFeedback, setClearFeedback] = useState<{ kind: "success" | "error"; text: string } | null>(null);
  const [confirmBlock, setConfirmBlock] = useState(false);
  const [confirmUnblock, setConfirmUnblock] = useState(false);
  const [showRequestMenu, setShowRequestMenu] = useState(false);
  const [fixture, setFixture] = useState<DevelopmentConversationFixture | null>(null);
  const [loadingOlder, setLoadingOlder] = useState(false);
  const [typingState, setTypingState] = useState<{ conversationId: string | null; users: string[] }>({
    conversationId: null,
    users: [],
  });
  const [peerPresence, setPeerPresence] = useState<{
    conversationId: string | null;
    online: boolean | null;
    lastSeenAt: string | null;
  }>({ conversationId: null, online: null, lastSeenAt: null });
  const [presenceNow, setPresenceNow] = useState(() => Date.now());

  const userId = user?.id ?? null;
  const isDevelopmentFixture =
    process.env.NODE_ENV === "development" && developmentFixtureIds.includes(params.id);
  const cachedEntry = !isDevelopmentFixture && userId !== null ? cachedConversations[params.id] : undefined;
  const activeConversationId =
    !isDevelopmentFixture && cachedEntry?.status === "ready" && cachedEntry.data
      ? String(cachedEntry.data.id)
      : null;
  const realtimeAllowed =
    cachedEntry?.data?.type === "group" || cachedEntry?.data?.message_request_status === "accepted";

  const activeConversationIdRef = useRef<string | null>(null);
  const routeIdRef = useRef(params.id);
  const activeUserIdRef = useRef<number | null>(userId);
  const currentDataRef = useRef<ConversationApiItem | undefined>(cachedEntry?.data);
  const realtimeAllowedRef = useRef<boolean>(Boolean(realtimeAllowed));
  const cachedRef = useRef<Record<string, CachedConversationEntry>>(cachedConversations);
  const sidebarListRef = useRef(conversations);
  const olderRequest = useRef(false);
  const sendRequests = useRef(new Set<string>());
  const requestActionInFlight = useRef(false);
  const receiptQueue = useRef(new Map<number, Map<"delivered" | "read", Set<number>>>());
  const receiptTimer = useRef<ReturnType<typeof setTimeout> | null>(null);
  const typingExpiry = useRef(new Map<number, ReturnType<typeof setTimeout>>());

  useEffect(() => {
    routeIdRef.current = params.id;
    activeConversationIdRef.current = activeConversationId;
    activeUserIdRef.current = userId;
    currentDataRef.current = cachedEntry?.data;
    realtimeAllowedRef.current = Boolean(realtimeAllowed);
    cachedRef.current = cachedConversations;
    sidebarListRef.current = conversations;
  }, [
    activeConversationId,
    cachedConversations,
    cachedEntry?.data,
    conversations,
    params.id,
    realtimeAllowed,
    userId,
  ]);

  const sendRealtime = useCallback(
    (type: "typing.start" | "typing.stop" | "presence.subscribe", conversationId: number) => {
      window.dispatchEvent(
        new CustomEvent("signal:send-realtime", {
          detail: { type, conversation_id: conversationId },
        }),
      );
    },
    [],
  );

  const flushReceipts = useCallback(async () => {
    const pending = receiptQueue.current;
    receiptQueue.current = new Map();
    receiptTimer.current = null;
    if (userId === null || activeUserIdRef.current !== userId) return;
    try {
      const csrf = await getCsrfToken();
      for (const [conversationId, statuses] of pending) {
        for (const receiptStatus of ["delivered", "read"] as const) {
          const messageIds = [...(statuses.get(receiptStatus) ?? [])];
          for (let offset = 0; offset < messageIds.length; offset += 100) {
            if (activeUserIdRef.current !== userId) return;
            const response = await fetch(`/api/v1/conversations/${conversationId}/receipts`, {
              method: "POST",
              headers: { "Content-Type": "application/json", "X-CSRF-Token": csrf },
              body: JSON.stringify({ status: receiptStatus, message_ids: messageIds.slice(offset, offset + 100) }),
            });
            if (response.status === 401) {
              void refreshSession();
              return;
            }
            if (!response.ok) throw new Error("Receipt acknowledgment failed.");
            emitSidebarRefresh();
          }
        }
      }
    } catch {
      // Reconnection synchronization and visible-message observation can retry.
    }
  }, [getCsrfToken, refreshSession, userId]);

  const queueReceipt = useCallback(
    (conversationId: number, receiptStatus: "delivered" | "read", messageId: string) => {
      const numericId = Number(messageId);
      if (
        !Number.isSafeInteger(conversationId) ||
        conversationId <= 0 ||
        !Number.isSafeInteger(numericId) ||
        numericId <= 0
      ) {
        return;
      }
      const statuses =
        receiptQueue.current.get(conversationId) ?? new Map<"delivered" | "read", Set<number>>();
      const ids = statuses.get(receiptStatus) ?? new Set<number>();
      ids.add(numericId);
      statuses.set(receiptStatus, ids);
      receiptQueue.current.set(conversationId, statuses);
      if (!receiptTimer.current) {
        receiptTimer.current = setTimeout(() => void flushReceipts(), 120);
      }
    },
    [flushReceipts],
  );

  useEffect(() => {
    if (process.env.NODE_ENV !== "development" || !developmentFixtureIds.includes(params.id)) return;
    let active = true;
    void import("./fixtures/development-conversations").then((module) => {
      if (active) setFixture(module.developmentConversationFixtures[params.id] ?? null);
    });
    return () => {
      active = false;
    };
  }, [params.id]);

  const loadConversation = useCallback(
    async (id: string, isActive: () => boolean = () => true) => {
      try {
        const response = await fetch(`/api/v1/conversations/${id}`, { cache: "no-store" });
        if (response.status === 404) {
          if (isActive()) {
            upsertConversationMeta(id, "missing");
            void refreshConversations();
          }
          return;
        }
        if (response.status === 401) {
          void refreshSession();
          throw new Error("Session expired.");
        }
        if (!response.ok) throw new Error("Unable to load this conversation.");
        const data = (await response.json()) as ConversationApiItem;
        if (isActive()) upsertConversationMeta(id, "ready", data);
      } catch {
        if (isActive()) upsertConversationMeta(id, "error");
      }
    },
    [refreshConversations, refreshSession, upsertConversationMeta],
  );

  const loadMessages = useCallback(
    async (id: string, isActive: () => boolean = () => true) => {
      const currentUid = activeUserIdRef.current;
      if (currentUid === null) return;
      try {
        const response = await fetch(`/api/v1/conversations/${id}/messages?limit=50`, {
          cache: "no-store",
        });
        if (response.status === 401) {
          void refreshSession();
          throw new Error("Your session has expired.");
        }
        if (response.status === 404) {
          if (isActive()) {
            invalidateCachedConversation(id);
            upsertConversationMeta(id, "missing");
          }
          return;
        }
        if (!response.ok) throw new Error("Unable to load messages. Try again.");
        const page = (await response.json()) as MessagePageApiItem;
        if (!isActive() || activeUserIdRef.current !== currentUid) return;
        for (const message of page.messages) {
          if (message.sender_id !== currentUid) {
            queueReceipt(message.conversation_id, "delivered", String(message.id));
          }
        }
        const incoming = page.messages.map((message) => toChatMessage(message, currentUid));
        upsertConversationMessages(id, (previous) => {
          const pending = (previous?.messages ?? []).filter((item) => item.id.startsWith("pending:"));
          return {
            messages: mergeMessages(pending, incoming),
            messagesLoaded: true,
            messagesError: "",
            hasMoreOlder: page.has_more,
            olderCursor: page.next_before_id,
            needsFullSync: false,
          };
        });
      } catch (cause) {
        if (!isActive()) return;
        const messageText =
          cause instanceof Error ? cause.message : "Unable to load messages. Try again.";
        upsertConversationMessages(id, (previous) => {
          if (previous?.messagesLoaded) return previous;
          return {
            messages: previous?.messages ?? [],
            messagesLoaded: false,
            messagesError: messageText,
            hasMoreOlder: previous?.hasMoreOlder ?? false,
            olderCursor: previous?.olderCursor ?? null,
          };
        });
      }
    },
    [invalidateCachedConversation, queueReceipt, refreshSession, upsertConversationMessages, upsertConversationMeta],
  );

  const synchronizeMessages = useCallback(
    async (
      targetId?: string,
      isActive?: () => boolean,
      options: { includeMetadata?: boolean } = { includeMetadata: true },
    ) => {
      const id = targetId ?? activeConversationIdRef.current;
      const currentUid = activeUserIdRef.current;
      if (!id || currentUid === null) return;
      const checkActive =
        isActive ?? (() => activeConversationIdRef.current === id && activeUserIdRef.current === currentUid);

      const entry = cachedRef.current[id];
      if (!entry || entry.userId !== currentUid || !entry.messagesLoaded || entry.needsFullSync) {
        if (options.includeMetadata) {
          await loadConversation(id, checkActive);
        }
        await loadMessages(id, checkActive);
        emitSidebarRefresh();
        return;
      }

      let cursor = entry.messages.reduce((latest, message) => {
        const idValue = Number(message.id);
        return Number.isSafeInteger(idValue) ? Math.max(latest, idValue) : latest;
      }, 0);
      let more = true;
      while (more) {
        const response = await fetch(`/api/v1/conversations/${id}/messages?after_id=${cursor}&limit=100`, {
          cache: "no-store",
        });
        if (response.status === 401) {
          void refreshSession();
          return;
        }
        if (response.status === 404) {
          invalidateCachedConversation(id);
          upsertConversationMeta(id, "missing");
          emitSidebarRefresh();
          return;
        }
        if (!response.ok) return;
        const page = (await response.json()) as MessagePageApiItem;
        if (!checkActive()) return;
        for (const message of page.messages) {
          if (message.sender_id !== currentUid) {
            queueReceipt(message.conversation_id, "delivered", String(message.id));
          }
        }
        if (page.messages.length > 0) {
          const mapped = page.messages.map((message) => toChatMessage(message, currentUid));
          upsertConversationMessages(id, (previous) => ({
            messages: mergeMessages(previous?.messages ?? [], mapped),
            messagesLoaded: true,
            messagesError: "",
            hasMoreOlder: previous?.hasMoreOlder ?? false,
            olderCursor: previous?.olderCursor ?? null,
            needsFullSync: false,
          }));
        }
        if (!page.has_more || page.next_after_id === null) more = false;
        else cursor = page.next_after_id;
      }
      if (options.includeMetadata) {
        await loadConversation(id, checkActive);
      }
      emitSidebarRefresh();
    },
    [
      invalidateCachedConversation,
      loadConversation,
      loadMessages,
      queueReceipt,
      refreshSession,
      upsertConversationMessages,
      upsertConversationMeta,
    ],
  );

  useEffect(() => {
    if (isDevelopmentFixture || status !== "authenticated" || userId === null) return;
    if (!/^[1-9][0-9]*$/.test(params.id)) return;
    let active = true;
    const id = params.id;
    const checkActive = () => active && routeIdRef.current === id && activeUserIdRef.current === userId;
    const timer = window.setTimeout(() => {
      olderRequest.current = false;
      setLoadingOlder(false);
      setRequestError("");
      setClearFeedback(null);
      setConfirmBlock(false);
      setConfirmUnblock(false);
      setShowRequestMenu(false);

      const existing = cachedRef.current[id];
      void loadConversation(id, checkActive);
      if (existing && existing.userId === userId && existing.messagesLoaded && !existing.needsFullSync) {
        void synchronizeMessages(id, checkActive, { includeMetadata: false });
      } else {
        void loadMessages(id, checkActive);
      }
    }, 0);
    return () => {
      active = false;
      window.clearTimeout(timer);
    };
  }, [isDevelopmentFixture, loadConversation, loadMessages, params.id, status, synchronizeMessages, userId]);

  const typingUsers = typingState.conversationId === activeConversationId ? typingState.users : [];
  const peerOnline = peerPresence.conversationId === activeConversationId ? peerPresence.online : null;
  const peerLastSeenAt = peerPresence.conversationId === activeConversationId ? peerPresence.lastSeenAt : null;

  useEffect(() => {
    if (peerOnline !== false || !peerLastSeenAt) return;
    const update = () => setPresenceNow(Date.now());
    const initial = window.setTimeout(update, 0);
    const timer = window.setInterval(update, 60_000);
    return () => {
      window.clearTimeout(initial);
      window.clearInterval(timer);
    };
  }, [peerLastSeenAt, peerOnline]);

  const loadOlder = useCallback(async () => {
    const id = activeConversationId;
    const cursor = cachedEntry?.olderCursor ?? null;
    if (!id || userId === null || cursor === null || olderRequest.current) return;
    olderRequest.current = true;
    setLoadingOlder(true);
    try {
      const response = await fetch(`/api/v1/conversations/${id}/messages?before_id=${cursor}&limit=50`, {
        cache: "no-store",
      });
      if (response.status === 401) {
        void refreshSession();
        throw new Error("Your session has expired.");
      }
      if (!response.ok) throw new Error("Earlier messages could not be loaded.");
      const page = (await response.json()) as MessagePageApiItem;
      if (activeConversationIdRef.current !== id || activeUserIdRef.current !== userId) return;
      for (const message of page.messages) {
        if (message.sender_id !== userId) {
          queueReceipt(message.conversation_id, "delivered", String(message.id));
        }
      }
      const mapped = page.messages.map((message) => toChatMessage(message, userId));
      upsertConversationMessages(id, (previous) => ({
        messages: mergeMessages(previous?.messages ?? [], mapped),
        messagesLoaded: true,
        messagesError: "",
        hasMoreOlder: page.has_more,
        olderCursor: page.next_before_id,
      }));
    } catch (cause) {
      if (activeConversationIdRef.current === id && activeUserIdRef.current === userId) {
        const messageText =
          cause instanceof Error ? cause.message : "Earlier messages could not be loaded.";
        upsertConversationMessages(id, (previous) => ({
          messages: previous?.messages ?? [],
          messagesLoaded: previous?.messagesLoaded ?? false,
          messagesError: messageText,
          hasMoreOlder: previous?.hasMoreOlder ?? false,
          olderCursor: previous?.olderCursor ?? null,
        }));
      }
    } finally {
      olderRequest.current = false;
      if (activeConversationIdRef.current === id && activeUserIdRef.current === userId) {
        setLoadingOlder(false);
      }
    }
  }, [activeConversationId, cachedEntry?.olderCursor, queueReceipt, refreshSession, upsertConversationMessages, userId]);

  useEffect(() => {
    const clearSenderTyping = (convId: string, senderUserId: number) => {
      const timer = typingExpiry.current.get(senderUserId);
      if (timer) {
        clearTimeout(timer);
        typingExpiry.current.delete(senderUserId);
      }
      const participants =
        currentDataRef.current?.participants ??
        sidebarListRef.current.find((item) => String(item.id) === convId)?.participants;
      const participant = participants?.find((item) => item.id === senderUserId);
      const name = participant?.display_name || participant?.phone_number;
      if (!name) return;
      setTypingState((state) =>
        state.conversationId === convId
          ? { conversationId: convId, users: state.users.filter((item) => item !== name) }
          : state,
      );
    };

    function onMessage(event: Event) {
      const message = (event as CustomEvent<MessageApiItem>).detail;
      if (!message || userId === null || activeUserIdRef.current !== userId) return;
      if (message.sender_id !== userId) {
        emitSidebarRefresh();
      }
      const currentId = activeConversationIdRef.current;
      if (!currentId || String(message.conversation_id) !== currentId) return;
      clearSenderTyping(currentId, message.sender_id);
      void loadConversation(
        currentId,
        () => activeConversationIdRef.current === currentId && activeUserIdRef.current === userId,
      );
    }

    function onConversationUpdated(event: Event) {
      const data = (event as CustomEvent<{ conversation_id: number }>).detail;
      const currentId = activeConversationIdRef.current;
      if (!data || !currentId || String(data.conversation_id) !== currentId || userId === null) {
        return;
      }
      const checkActive = () =>
        activeConversationIdRef.current === currentId && activeUserIdRef.current === userId;
      void loadConversation(currentId, checkActive);
      void loadMessages(currentId, checkActive);
    }

    function onTypingUpdated(event: Event) {
      const typing = (
        event as CustomEvent<{
          conversation_id: number;
          user_id: number;
          is_typing: boolean;
          expires_in: number;
        }>
      ).detail;
      const currentId = activeConversationIdRef.current;
      if (
        !typing ||
        !currentId ||
        String(typing.conversation_id) !== currentId ||
        typing.user_id === userId ||
        !realtimeAllowedRef.current
      ) {
        return;
      }
      const participants =
        currentDataRef.current?.participants ??
        sidebarListRef.current.find((item) => String(item.id) === currentId)?.participants;
      const participant = participants?.find((item) => item.id === typing.user_id);
      const name = participant?.display_name || participant?.phone_number;
      if (!name) return;
      const existing = typingExpiry.current.get(typing.user_id);
      if (existing) clearTimeout(existing);
      if (!typing.is_typing) {
        typingExpiry.current.delete(typing.user_id);
        setTypingState((state) => ({
          conversationId: currentId,
          users: (state.conversationId === currentId ? state.users : []).filter(
            (userName) => userName !== name,
          ),
        }));
        return;
      }
      setTypingState((state) => {
        const users = state.conversationId === currentId ? state.users : [];
        return { conversationId: currentId, users: users.includes(name) ? users : [...users, name] };
      });
      typingExpiry.current.set(
        typing.user_id,
        setTimeout(() => {
          typingExpiry.current.delete(typing.user_id);
          setTypingState((state) => ({
            conversationId: currentId,
            users: (state.conversationId === currentId ? state.users : []).filter(
              (userName) => userName !== name,
            ),
          }));
        }, Math.min(Math.max(typing.expires_in, 1), 10) * 1000),
      );
    }

    function onPresenceUpdated(event: Event) {
      const presence = (
        event as CustomEvent<{ user_id: number; online: boolean; last_seen_at: string | null }>
      ).detail;
      const currentId = activeConversationIdRef.current;
      const peerId = currentDataRef.current?.participants.find((participant) => participant.id !== userId)?.id;
      if (!presence || !currentId || !realtimeAllowedRef.current || presence.user_id !== peerId) return;
      setPeerPresence({
        conversationId: currentId,
        online: presence.online,
        lastSeenAt: presence.last_seen_at,
      });
    }

    function onConnected() {
      const currentId = activeConversationIdRef.current;
      if (currentId && realtimeAllowedRef.current) {
        sendRealtime("presence.subscribe", Number(currentId));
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
      const currentId = activeConversationIdRef.current;
      if (currentId) {
        void loadConversation(currentId);
      }
    };

    window.addEventListener("signal:message-created", onMessage);
    window.addEventListener("signal:conversation-updated", onConversationUpdated);
    window.addEventListener("signal:typing-updated", onTypingUpdated);
    window.addEventListener("signal:presence-updated", onPresenceUpdated);
    window.addEventListener("signal:message-socket-connected", onConnected);
    window.addEventListener("signal:message-socket-disconnected", onDisconnected);
    window.addEventListener("signal:profile-updated", onProfileUpdated);
    return () => {
      window.removeEventListener("signal:message-created", onMessage);
      window.removeEventListener("signal:conversation-updated", onConversationUpdated);
      window.removeEventListener("signal:typing-updated", onTypingUpdated);
      window.removeEventListener("signal:presence-updated", onPresenceUpdated);
      window.removeEventListener("signal:message-socket-connected", onConnected);
      window.removeEventListener("signal:message-socket-disconnected", onDisconnected);
      window.removeEventListener("signal:profile-updated", onProfileUpdated);
    };
  }, [loadConversation, loadMessages, sendRealtime, synchronizeMessages, userId]);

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
  }, [activeConversationId, realtimeAllowed, sendRealtime, userId]);

  const handleTyping = useCallback(
    (typing: boolean) => {
      if (!activeConversationId || !realtimeAllowed) return;
      sendRealtime(typing ? "typing.start" : "typing.stop", Number(activeConversationId));
    },
    [activeConversationId, realtimeAllowed, sendRealtime],
  );

  const markMessageViewed = useCallback(
    (messageId: string) => {
      if (activeConversationId && realtimeAllowed && document.visibilityState === "visible") {
        queueReceipt(Number(activeConversationId), "read", messageId);
      }
    },
    [activeConversationId, queueReceipt, realtimeAllowed],
  );

  const sendMessage = useCallback(
    async (content: string, clientMessageId: string) => {
      const id = activeConversationId;
      if (!id || !user || sendRequests.current.has(clientMessageId)) {
        return "A message request is already in progress.";
      }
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
      upsertConversationMessages(id, (previous) => ({
        messages: mergeMessages(previous?.messages ?? [], [optimistic]),
        messagesLoaded: previous?.messagesLoaded ?? true,
        messagesError: "",
        hasMoreOlder: previous?.hasMoreOlder ?? false,
        olderCursor: previous?.olderCursor ?? null,
      }));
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
          const body = (await response.json().catch(() => null)) as { detail?: string } | null;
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
        if (response.status === 409) {
          return "This message could not be retried safely. Edit it and send again.";
        }
        if (!response.ok) {
          return response.status === 422
            ? "The server rejected this message. Shorten it and try again."
            : "Message was not saved. Check your connection and try again.";
        }
        const saved = (await response.json()) as MessageApiItem;
        if (activeUserIdRef.current === user.id) {
          upsertConversationMessages(id, (previous) => ({
            messages: mergeMessages(previous?.messages ?? [], [toChatMessage(saved, user.id)]),
            messagesLoaded: true,
            messagesError: "",
            hasMoreOlder: previous?.hasMoreOlder ?? false,
            olderCursor: previous?.olderCursor ?? null,
          }));
        }
        emitSidebarRefresh();
        void loadConversation(
          id,
          () => activeConversationIdRef.current === id && activeUserIdRef.current === user.id,
        );
        return true;
      } catch {
        return "Message was not saved. Check your connection and try again.";
      } finally {
        sendRequests.current.delete(clientMessageId);
        if (activeUserIdRef.current === user?.id) {
          upsertConversationMessages(id, (previous) => {
            if (!previous) {
              return {
                messages: [],
                messagesLoaded: false,
                messagesError: "",
                hasMoreOlder: false,
                olderCursor: null,
              };
            }
            const failed = previous.messages.find((item) => item.id === `pending:${clientMessageId}`);
            if (!failed) return previous;
            return {
              ...previous,
              messages: mergeMessages(previous.messages, [{ ...failed, status: "failed" }]),
            };
          });
        }
      }
    },
    [
      activeConversationId,
      getCsrfToken,
      loadConversation,
      realtimeAllowed,
      refreshSession,
      sendRealtime,
      upsertConversationMessages,
      user,
    ],
  );

  const sendAttachment = useCallback(
    async (
      file: File,
      caption: string,
      clientMessageId: string,
    ): Promise<boolean | string> => {
      const id = activeConversationId;
      if (!user || !id) return false;
      if (sendRequests.current.has(clientMessageId)) return false;
      const backendOrigin = getBackendHttpOrigin();
      if (!backendOrigin) {
        return "Attachment uploads are unavailable in this environment.";
      }
      sendRequests.current.add(clientMessageId);
      if (realtimeAllowed) sendRealtime("typing.stop", Number(id));

      try {
        const csrf = await getCsrfToken();
        const ticketResponse = await fetch(`/api/v1/conversations/${id}/attachments/ticket`, {
          method: "POST",
          headers: { "Content-Type": "application/json", "X-CSRF-Token": csrf },
          body: JSON.stringify({
            filename: file.name,
            content_type: file.type || "application/octet-stream",
            size_bytes: file.size,
            client_message_id: clientMessageId,
            content: caption.trim(),
          }),
        });
        if (ticketResponse.status === 401) {
          void refreshSession();
          return "Your session expired. Sign in again before uploading.";
        }
        if (!ticketResponse.ok) {
          const body = (await ticketResponse.json().catch(() => null)) as { detail?: string } | null;
          if (ticketResponse.status === 403) {
            void loadConversation(id, () => activeConversationIdRef.current === id);
          }
          return body?.detail || "Unable to upload this attachment.";
        }
        const ticketData = (await ticketResponse.json()) as { upload_ticket?: string };
        if (!ticketData.upload_ticket) {
          return "Unable to verify attachment upload.";
        }

        const uploadResponse = await fetch(`${backendOrigin}/api/v1/conversations/${id}/attachments`, {
          method: "POST",
          headers: {
            "Content-Type": "application/octet-stream",
            "X-Upload-Ticket": ticketData.upload_ticket,
          },
          body: file,
        });
        if (uploadResponse.status === 401) {
          return "Upload authorization expired. Try sending again.";
        }
        if (!uploadResponse.ok) {
          const body = (await uploadResponse.json().catch(() => null)) as { detail?: string } | null;
          return body?.detail || "Attachment upload failed. Try again.";
        }
        const saved = (await uploadResponse.json()) as MessageApiItem;
        if (activeUserIdRef.current === user.id) {
          upsertConversationMessages(id, (previous) => ({
            messages: mergeMessages(previous?.messages ?? [], [toChatMessage(saved, user.id)]),
            messagesLoaded: true,
            messagesError: "",
            hasMoreOlder: previous?.hasMoreOlder ?? false,
            olderCursor: previous?.olderCursor ?? null,
          }));
        }
        emitSidebarRefresh();
        void loadConversation(
          id,
          () => activeConversationIdRef.current === id && activeUserIdRef.current === user.id,
        );
        return true;
      } catch {
        return "Attachment upload failed. Check your connection and try again.";
      } finally {
        sendRequests.current.delete(clientMessageId);
      }
    },
    [
      activeConversationId,
      getCsrfToken,
      loadConversation,
      realtimeAllowed,
      refreshSession,
      sendRealtime,
      upsertConversationMessages,
      user,
    ],
  );

  const performRequestAction = useCallback(
    async (action: "accept" | "block") => {
      const id = activeConversationId;
      if (!id || userId === null || requestActionInFlight.current) return;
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
          const body = (await response.json().catch(() => null)) as { detail?: string } | null;
          throw new Error(
            body?.detail ||
              (response.status === 403
                ? "This action could not be verified. Refresh and try again."
                : "Unable to update this message request."),
          );
        }
        const updated = (await response.json()) as ConversationApiItem;
        setConfirmBlock(false);
        upsertConversationMeta(id, "ready", updated);
        emitSidebarRefresh();
      } catch (cause) {
        setRequestError(
          cause instanceof Error ? cause.message : "Unable to update this message request.",
        );
      } finally {
        requestActionInFlight.current = false;
        setRequestAction(null);
      }
    },
    [activeConversationId, getCsrfToken, refreshSession, upsertConversationMeta, userId],
  );

  const performClearConversation = useCallback(async () => {
    const id = activeConversationId;
    if (!id || userId === null) return;
    setClearFeedback(null);
    try {
      const csrf = await getCsrfToken();
      const response = await fetch(`/api/v1/conversations/${id}/clear`, {
        method: "POST",
        headers: { "X-CSRF-Token": csrf },
      });
      if (response.status === 401) {
        void refreshSession();
        throw new Error("Your session has expired. Sign in again.");
      }
      if (!response.ok) {
        const body = (await response.json().catch(() => null)) as { detail?: string } | null;
        throw new Error(body?.detail || "Unable to clear this conversation.");
      }
      const updated = (await response.json()) as ConversationApiItem;
      markConversationCleared(id, updated);
      emitSidebarRefresh();
      setClearFeedback({ kind: "success", text: "Conversation history cleared." });
    } catch (cause) {
      setClearFeedback({
        kind: "error",
        text: cause instanceof Error ? cause.message : "Unable to clear this conversation.",
      });
    }
  }, [activeConversationId, getCsrfToken, markConversationCleared, refreshSession, userId]);

  useEffect(() => {
    if (!clearFeedback || clearFeedback.kind !== "success") return;
    const timer = window.setTimeout(() => setClearFeedback(null), 3500);
    return () => window.clearTimeout(timer);
  }, [clearFeedback]);

  const performUnblock = useCallback(async () => {
    const id = activeConversationId;
    if (!id || userId === null || requestActionInFlight.current) return;
    requestActionInFlight.current = true;
    setRequestError("");
    setRequestAction("unblock");
    try {
      const csrf = await getCsrfToken();
      const response = await fetch(`/api/v1/conversations/${id}/unblock`, {
        method: "POST",
        headers: { "X-CSRF-Token": csrf },
      });
      if (response.status === 401) {
        void refreshSession();
        throw new Error("Your session has expired. Sign in again.");
      }
      if (!response.ok) {
        const body = (await response.json().catch(() => null)) as { detail?: string } | null;
        throw new Error(body?.detail || "Unable to unblock this conversation.");
      }
      const updated = (await response.json()) as ConversationApiItem;
      setConfirmUnblock(false);
      upsertConversationMeta(id, "ready", updated);
      emitSidebarRefresh();
    } catch (cause) {
      setConfirmUnblock(false);
      setRequestError(
        cause instanceof Error ? cause.message : "Unable to unblock this conversation.",
      );
    } finally {
      requestActionInFlight.current = false;
      setRequestAction(null);
    }
  }, [activeConversationId, getCsrfToken, refreshSession, upsertConversationMeta, userId]);

  if (
    status === "loading" ||
    status === "unauthenticated" ||
    (status === "authenticated" && (!user || !user.profile_complete))
  ) {
    return <WorkspaceStatus fullScreen>Loading…</WorkspaceStatus>;
  }
  if (status === "error") {
    return <WorkspaceStatus fullScreen error onRetry={() => void refreshSession()}>{error}</WorkspaceStatus>;
  }
  if (!user) return <WorkspaceStatus fullScreen>Conversation unavailable.</WorkspaceStatus>;

  const activeFixture = fixture?.conversation.id === params.id ? fixture : null;
  if (!activeFixture && isDevelopmentFixture) {
    return <WorkspaceStatus fullScreen>Loading conversation…</WorkspaceStatus>;
  }
  if (!activeFixture && !/^[1-9][0-9]*$/.test(params.id)) {
    return <WorkspaceStatus>Conversation unavailable.</WorkspaceStatus>;
  }
  if (!activeFixture && cachedEntry?.status === "missing") {
    return <WorkspaceStatus>Conversation unavailable.</WorkspaceStatus>;
  }
  if (!activeFixture && cachedEntry?.status === "error" && !cachedEntry.data) {
    return (
      <WorkspaceStatus
        error
        onRetry={() => {
          invalidateCachedConversation(params.id);
          void loadConversation(params.id);
          void loadMessages(params.id);
        }}
      >
        Unable to load this conversation.
      </WorkspaceStatus>
    );
  }
  if (!activeFixture && (!cachedEntry || cachedEntry.status !== "ready" || !cachedEntry.data)) {
    return <WorkspaceStatus>Loading conversation…</WorkspaceStatus>;
  }

  const conversation = cachedEntry?.data;
  const peerDeleted =
    !activeFixture &&
    conversation?.type === "direct" &&
    conversation.participants.some(
      (participant) => participant.id !== user.id && Boolean(participant.is_deleted),
    );
  const currentConversation = activeFixture
    ? activeFixture.conversation
    : {
        id: String(conversation!.id),
        name: conversation!.display_name,
        avatarUrl: conversation!.avatar_url,
        isGroup: conversation!.type === "group",
        updatedAt: conversation!.updated_at,
        statusText:
          conversation!.type === "direct"
            ? peerDeleted
              ? "Deleted account"
              : presenceLabel(peerOnline, peerLastSeenAt, presenceNow)
            : `${conversation!.member_count} members`,
        phoneNumber:
          conversation!.type === "direct"
            ? conversation!.participants.find((participant) => participant.id !== user.id)?.phone_number || undefined
            : undefined,
        members: conversation!.participants.map((participant) => ({
          id: participant.id,
          name: participant.display_name || participant.phone_number,
          avatarUrl: participant.avatar_url,
          role: participant.role,
          isDeleted: Boolean(participant.is_deleted),
        })),
        currentUserRole: conversation!.current_user_role,
        messageRequestStatus: conversation!.message_request_status,
        messageRequestDirection: conversation!.message_request_direction,
        messageRequestBlockedByMe: conversation!.message_request_blocked_by_me,
        messageRequestAcceptedAt: conversation!.message_request_accepted_at,
      };

  const incomingRequest =
    !activeFixture &&
    !currentConversation.isGroup &&
    currentConversation.messageRequestStatus === "pending" &&
    currentConversation.messageRequestDirection === "incoming";
  const requestProfile = incomingRequest ? (
    <section className="message-request-profile" aria-label="Message request details">
      <div className="message-request-avatar" aria-hidden="true">
        {currentConversation.avatarUrl ? (
          <Image src={currentConversation.avatarUrl} alt="" width={80} height={80} unoptimized />
        ) : (
          currentConversation.name.slice(0, 1).toUpperCase()
        )}
      </div>
      <h2>{currentConversation.name}</h2>
      <span className="message-request-unverified">Name not verified</span>
      <p>No groups in common</p>
    </section>
  ) : undefined;

  const acceptedRequest =
    !activeFixture &&
    !currentConversation.isGroup &&
    currentConversation.messageRequestStatus === "accepted" &&
    !!currentConversation.messageRequestAcceptedAt;
  const acceptanceEvent =
    acceptedRequest && currentConversation.messageRequestAcceptedAt
      ? {
          id: `request-accepted:${currentConversation.id}`,
          createdAt: currentConversation.messageRequestAcceptedAt,
          text:
            currentConversation.messageRequestDirection === "incoming"
              ? `You accepted ${currentConversation.name}'s message request`
              : `${currentConversation.name} accepted your message request`,
        }
      : undefined;
  const blockedRequest = !activeFixture && currentConversation.messageRequestStatus === "blocked";
  const messagesReady = Boolean(cachedEntry?.messagesLoaded);
  const messageError = cachedEntry?.messagesError ?? "";

  const content = (
    <>
      <div className="active-conversation">
        <ConversationHeader
          conversation={currentConversation}
          currentUserId={user.id}
          onConversationChanged={() => activeConversationId && void loadConversation(activeConversationId)}
          onClearConversation={!activeFixture ? performClearConversation : undefined}
          onLeaveGroup={() => {
            if (activeConversationId) invalidateCachedConversation(activeConversationId);
            router.push("/chats");
          }}
          onBack={() => router.push("/chats")}
        />
        {clearFeedback && (
          <div
            className={`conversation-status-banner${clearFeedback.kind === "error" ? " is-error" : ""}`}
            role={clearFeedback.kind === "error" ? "alert" : "status"}
          >
            <span>{clearFeedback.text}</span>
            <button
              type="button"
              onClick={() => setClearFeedback(null)}
              aria-label="Dismiss notification"
            >
              ×
            </button>
          </div>
        )}
        <MessageList
          conversationId={currentConversation.id}
          messages={activeFixture?.messages ?? cachedEntry?.messages ?? []}
          currentUserId={activeFixture?.currentUserId ?? user.id}
          isGroup={currentConversation.isGroup}
          unreadAfterMessageId={activeFixture?.unreadAfterMessageId}
          typingUsers={activeFixture?.typingUsers ?? typingUsers}
          onMessageViewed={!activeFixture ? markMessageViewed : undefined}
          hasMoreOlder={!activeFixture && Boolean(cachedEntry?.hasMoreOlder)}
          loadingOlder={loadingOlder}
          onLoadOlder={() => void loadOlder()}
          loading={!activeFixture && !messagesReady && !messageError}
          error={!activeFixture ? messageError : ""}
          onRetry={() => activeConversationId && void loadMessages(activeConversationId)}
          intro={requestProfile}
          acceptanceEvent={acceptanceEvent}
        />
        {incomingRequest && (
          <section className="message-request-review" aria-labelledby="message-request-title">
            <strong id="message-request-title">This person is not in your contacts</strong>
            <p>If you accept, this person can message or call you.</p>
            {requestError && <p className="message-request-error" role="alert">{requestError}</p>}
            <div className="message-request-actions">
              <button
                type="button"
                className="message-request-block"
                onClick={() => setConfirmBlock(true)}
                disabled={!!requestAction}
              >
                Block
              </button>
              <button type="button" className="message-request-report" onClick={() => setComingSoon("Report")}>
                Report
              </button>
              <button
                type="button"
                className="message-request-accept"
                onClick={() => void performRequestAction("accept")}
                disabled={!!requestAction}
              >
                {requestAction === "accept" ? "Accepting…" : "Accept"}
              </button>
            </div>
          </section>
        )}
        {acceptedRequest && (
          <div className="message-request-accepted" role="status">
            <button
              type="button"
              aria-expanded={showRequestMenu}
              onClick={() => setShowRequestMenu((open) => !open)}
            >
              Block or Report...
            </button>
            {showRequestMenu && (
              <div className="message-request-safety-actions">
                <button
                  type="button"
                  onClick={() => {
                    setShowRequestMenu(false);
                    setConfirmBlock(true);
                  }}
                >
                  Block
                </button>
                <button
                  type="button"
                  onClick={() => {
                    setShowRequestMenu(false);
                    setComingSoon("Report");
                  }}
                >
                  Report
                </button>
              </div>
            )}
            {requestError && <p className="message-request-error" role="alert">{requestError}</p>}
          </div>
        )}
        {blockedRequest ? (
          <div className="message-request-blocked" role="status">
            <span>
              {currentConversation.messageRequestBlockedByMe
                ? "You blocked this conversation."
                : "This conversation is blocked."}
            </span>
            {currentConversation.messageRequestBlockedByMe && (
              <button
                type="button"
                className="message-request-unblock"
                onClick={() => setConfirmUnblock(true)}
                disabled={!!requestAction}
              >
                {requestAction === "unblock" ? "Unblocking…" : "Unblock"}
              </button>
            )}
            {requestError && <p className="message-request-error" role="alert">{requestError}</p>}
          </div>
        ) : peerDeleted ? (
          <div className="message-request-blocked" role="status">
            <span>This account has been deleted. Existing messages remain visible.</span>
          </div>
        ) : incomingRequest ? null : (
          <MessageComposer
            key={currentConversation.id}
            disabled={activeFixture ? false : !messagesReady || blockedRequest}
            onSend={activeFixture ? async () => false : sendMessage}
            onSendAttachment={activeFixture ? undefined : sendAttachment}
            onTyping={!activeFixture && realtimeAllowed ? handleTyping : undefined}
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
      <ConfirmationDialog
        open={confirmUnblock}
        title={`Unblock ${currentConversation.name}?`}
        description="Messages will be allowed again only if this conversation was already accepted; pending requests will remain pending until accepted."
        confirmLabel={requestAction === "unblock" ? "Unblocking…" : "Unblock"}
        onCancel={() => setConfirmUnblock(false)}
        onConfirm={() => void performUnblock()}
      />
    </>
  );

  return activeFixture ? <ChatFrame activeConversation>{content}</ChatFrame> : content;
}
