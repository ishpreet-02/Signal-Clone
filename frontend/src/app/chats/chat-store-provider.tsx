"use client";

import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useRef,
  useState,
  type ReactNode,
} from "react";
import { useAuth } from "@/auth/auth-provider";
import type { ConversationMessage } from "./conversation-types";

export type ConversationApiItem = {
  id: number;
  type: "direct" | "group";
  current_user_role: "admin" | "member";
  created_by_id?: number | null;
  member_count: number;
  display_name: string;
  avatar_url: string | null;
  participants: Array<{
    id: number;
    display_name: string | null;
    phone_number: string;
    avatar_url: string | null;
    role: "admin" | "member";
  }>;
  latest_message: string | null;
  latest_message_sender_id: number | null;
  latest_message_at?: string | null;
  latest_activity_at: string;
  unread_count: number;
  message_request_status: "pending" | "accepted" | "blocked" | null;
  message_request_direction: "incoming" | "outgoing" | null;
  message_request_blocked_by_me: boolean;
  message_request_accepted_at: string | null;
  created_at?: string;
  updated_at: string;
};

export type MessageApiItem = {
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

export type MessagePageApiItem = {
  messages: MessageApiItem[];
  has_more: boolean;
  next_before_id: number | null;
  next_after_id: number | null;
};

export type ReceiptApiItem = {
  conversation_id: number;
  message_id: number;
  user_id: number;
  delivered_at: string | null;
  read_at: string | null;
};

export type CachedConversationEntry = {
  userId: number;
  status: "ready" | "missing" | "error";
  data?: ConversationApiItem;
  messages: ConversationMessage[];
  messagesLoaded: boolean;
  messagesError: string;
  hasMoreOlder: boolean;
  olderCursor: number | null;
  needsFullSync: boolean;
  lastAccessedAt: number;
};

const MAX_CACHED_CONVERSATIONS = 25;
const MAX_CACHED_MESSAGES = 200;

export function toChatMessage(
  message: MessageApiItem,
  currentUserId: number,
): ConversationMessage {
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

export function mergeMessages(
  current: ConversationMessage[],
  incoming: ConversationMessage[],
): ConversationMessage[] {
  const byId = new Map(current.map((message) => [message.id, message]));
  const byClientId = new Map(
    current
      .filter((message) => message.clientMessageId)
      .map((message) => [message.clientMessageId!, message]),
  );
  for (const message of incoming) {
    const matched =
      byId.get(message.id) ??
      (message.clientMessageId ? byClientId.get(message.clientMessageId) : undefined);
    if (matched) byId.delete(matched.id);
    const merged = { ...matched, ...message };
    byId.set(message.id, merged);
    if (message.clientMessageId) byClientId.set(message.clientMessageId, merged);
  }
  return [...byId.values()].sort((left, right) => {
    const a = Number(left.id);
    const b = Number(right.id);
    if (Number.isFinite(a) && Number.isFinite(b)) return a - b;
    return new Date(left.createdAt).getTime() - new Date(right.createdAt).getTime();
  });
}

function trimCachedMessages(
  messages: ConversationMessage[],
  hasMoreOlder: boolean,
  olderCursor: number | null,
): {
  messages: ConversationMessage[];
  hasMoreOlder: boolean;
  olderCursor: number | null;
} {
  if (messages.length <= MAX_CACHED_MESSAGES) {
    return { messages, hasMoreOlder, olderCursor };
  }
  const sliced = messages.slice(messages.length - MAX_CACHED_MESSAGES);
  const firstNumeric = sliced.find((item) => Number.isSafeInteger(Number(item.id)));
  return {
    messages: sliced,
    hasMoreOlder: true,
    olderCursor: firstNumeric ? Number(firstNumeric.id) : olderCursor,
  };
}

function enforceCacheLimit(
  next: Record<string, CachedConversationEntry>,
): Record<string, CachedConversationEntry> {
  const keys = Object.keys(next);
  if (keys.length <= MAX_CACHED_CONVERSATIONS) return next;
  const sorted = keys.sort(
    (left, right) => next[left].lastAccessedAt - next[right].lastAccessedAt,
  );
  const trimmed = { ...next };
  for (let index = 0; index < sorted.length - MAX_CACHED_CONVERSATIONS; index++) {
    delete trimmed[sorted[index]];
  }
  return trimmed;
}

type ChatStoreContextValue = {
  conversations: ConversationApiItem[];
  conversationsState: "loading" | "ready" | "error";
  conversationsError: string;
  cachedConversations: Record<string, CachedConversationEntry>;
  refreshConversations: (options?: { forceLoading?: boolean }) => Promise<void>;
  upsertConversationMeta: (
    id: string,
    convStatus: "ready" | "missing" | "error",
    data?: ConversationApiItem,
  ) => void;
  upsertConversationMessages: (
    id: string,
    updater: (previous: CachedConversationEntry | undefined) => {
      messages: ConversationMessage[];
      messagesLoaded: boolean;
      messagesError: string;
      hasMoreOlder: boolean;
      olderCursor: number | null;
      needsFullSync?: boolean;
    },
  ) => void;
  invalidateCachedConversation: (id: string) => void;
  prefetchConversation: (id: string) => void;
};

const ChatStoreContext = createContext<ChatStoreContextValue | null>(null);

export function ChatStoreProvider({ children }: { children: ReactNode }) {
  const { status, user, refreshSession } = useAuth();
  const [conversations, setConversations] = useState<ConversationApiItem[]>([]);
  const [conversationsState, setConversationsState] = useState<
    "loading" | "ready" | "error"
  >("loading");
  const [conversationsError, setConversationsError] = useState("");
  const [cachedConversations, setCachedConversations] = useState<
    Record<string, CachedConversationEntry>
  >({});

  const userIdRef = useRef<number | null>(user?.id ?? null);
  const authStatusRef = useRef(status);
  const hasLoadedListRef = useRef(false);
  const listRequestRef = useRef<Promise<void> | null>(null);
  const cacheMirrorRef = useRef<Record<string, CachedConversationEntry>>({});
  const prefetchInFlightRef = useRef(new Set<string>());

  useEffect(() => {
    const previousUserId = userIdRef.current;
    userIdRef.current = user?.id ?? null;
    authStatusRef.current = status;

    if (status !== "authenticated" || !user || previousUserId !== user.id) {
      cacheMirrorRef.current = {};
      prefetchInFlightRef.current.clear();
      if (status !== "authenticated" || !user) {
        hasLoadedListRef.current = false;
        listRequestRef.current = null;
      }
      const timer = window.setTimeout(() => {
        setCachedConversations({});
        if (status !== "authenticated" || !user) {
          setConversations([]);
          setConversationsState("loading");
          setConversationsError("");
        }
      }, 0);
      return () => window.clearTimeout(timer);
    }
  }, [status, user]);

  const commitCache = useCallback(
    (
      transform: (
        prev: Record<string, CachedConversationEntry>,
      ) => Record<string, CachedConversationEntry>,
    ) => {
      setCachedConversations((prev) => {
        const updated = enforceCacheLimit(transform(prev));
        cacheMirrorRef.current = updated;
        return updated;
      });
    },
    [],
  );

  const refreshConversations = useCallback(
    async (options?: { forceLoading?: boolean }) => {
      const currentUserId = userIdRef.current;
      if (authStatusRef.current !== "authenticated" || currentUserId === null) return;
      if (listRequestRef.current && !options?.forceLoading) {
        return listRequestRef.current;
      }

      const showLoading = !hasLoadedListRef.current || Boolean(options?.forceLoading);
      if (showLoading) {
        setConversationsState("loading");
      }
      setConversationsError("");

      const run = (async () => {
        try {
          const response = await fetch("/api/v1/conversations", { cache: "no-store" });
          if (response.status === 401) {
            void refreshSession();
            throw new Error("Your session has expired. Sign in again.");
          }
          if (!response.ok) throw new Error("Conversations are unavailable. Try again.");
          const data: unknown = await response.json();
          if (!Array.isArray(data)) {
            throw new Error("Conversations are unavailable. Try again.");
          }
          if (userIdRef.current !== currentUserId) return;
          hasLoadedListRef.current = true;
          setConversations(data as ConversationApiItem[]);
          setConversationsState("ready");
        } catch (cause) {
          if (userIdRef.current !== currentUserId) return;
          if (!hasLoadedListRef.current || options?.forceLoading) {
            setConversationsError(
              cause instanceof Error
                ? cause.message
                : "Conversations are unavailable. Try again.",
            );
            setConversationsState("error");
          }
        } finally {
          listRequestRef.current = null;
        }
      })();

      listRequestRef.current = run;
      return run;
    },
    [refreshSession],
  );

  const upsertConversationMeta = useCallback(
    (
      id: string,
      convStatus: "ready" | "missing" | "error",
      data?: ConversationApiItem,
    ) => {
      const currentUserId = userIdRef.current;
      if (currentUserId === null) return;
      commitCache((prev) => {
        const existing = prev[id];
        if (convStatus === "missing") {
          const next = { ...prev };
          next[id] = {
            userId: currentUserId,
            status: "missing",
            messages: [],
            messagesLoaded: true,
            messagesError: "",
            hasMoreOlder: false,
            olderCursor: null,
            needsFullSync: false,
            lastAccessedAt: Date.now(),
          };
          return next;
        }
        if (convStatus === "error" && existing?.userId === currentUserId && existing.status === "ready") {
          return prev;
        }
        const entry: CachedConversationEntry =
          existing && existing.userId === currentUserId
            ? {
                ...existing,
                status: convStatus,
                data: data ?? existing.data,
                lastAccessedAt: Date.now(),
              }
            : {
                userId: currentUserId,
                status: convStatus,
                data,
                messages: [],
                messagesLoaded: false,
                messagesError: "",
                hasMoreOlder: false,
                olderCursor: null,
                needsFullSync: false,
                lastAccessedAt: Date.now(),
              };
        return { ...prev, [id]: entry };
      });
    },
    [commitCache],
  );

  const upsertConversationMessages = useCallback(
    (
      id: string,
      updater: (previous: CachedConversationEntry | undefined) => {
        messages: ConversationMessage[];
        messagesLoaded: boolean;
        messagesError: string;
        hasMoreOlder: boolean;
        olderCursor: number | null;
        needsFullSync?: boolean;
      },
    ) => {
      const currentUserId = userIdRef.current;
      if (currentUserId === null) return;
      commitCache((prev) => {
        const existing = prev[id]?.userId === currentUserId ? prev[id] : undefined;
        const result = updater(existing);
        const trimmed = trimCachedMessages(
          result.messages,
          result.hasMoreOlder,
          result.olderCursor,
        );
        const entry: CachedConversationEntry = existing
          ? {
              ...existing,
              messages: trimmed.messages,
              messagesLoaded: result.messagesLoaded,
              messagesError: result.messagesError,
              hasMoreOlder: trimmed.hasMoreOlder,
              olderCursor: trimmed.olderCursor,
              needsFullSync:
                result.needsFullSync !== undefined
                  ? result.needsFullSync
                  : existing.needsFullSync,
              lastAccessedAt: Date.now(),
            }
          : {
              userId: currentUserId,
              status: "ready",
              messages: trimmed.messages,
              messagesLoaded: result.messagesLoaded,
              messagesError: result.messagesError,
              hasMoreOlder: trimmed.hasMoreOlder,
              olderCursor: trimmed.olderCursor,
              needsFullSync: result.needsFullSync ?? false,
              lastAccessedAt: Date.now(),
            };
        return { ...prev, [id]: entry };
      });
    },
    [commitCache],
  );

  const invalidateCachedConversation = useCallback(
    (id: string) => {
      commitCache((prev) => {
        if (!(id in prev)) return prev;
        const next = { ...prev };
        delete next[id];
        return next;
      });
    },
    [commitCache],
  );

  const prefetchConversation = useCallback(
    (id: string) => {
      const currentUserId = userIdRef.current;
      if (
        authStatusRef.current !== "authenticated" ||
        currentUserId === null ||
        !/^[1-9][0-9]*$/.test(id) ||
        prefetchInFlightRef.current.has(id)
      ) {
        return;
      }
      const existing = cacheMirrorRef.current[id];
      if (
        existing &&
        existing.userId === currentUserId &&
        existing.status === "ready" &&
        existing.data &&
        existing.messagesLoaded &&
        !existing.needsFullSync
      ) {
        return;
      }
      prefetchInFlightRef.current.add(id);
      void Promise.all([
        fetch(`/api/v1/conversations/${id}`, { cache: "no-store" }),
        fetch(`/api/v1/conversations/${id}/messages?limit=50`, { cache: "no-store" }),
      ])
        .then(async ([convResponse, msgResponse]) => {
          if (userIdRef.current !== currentUserId) return;
          if (convResponse.status === 404 || msgResponse.status === 404) {
            invalidateCachedConversation(id);
            return;
          }
          if (!convResponse.ok || !msgResponse.ok) return;
          const convData = (await convResponse.json()) as ConversationApiItem;
          const msgPage = (await msgResponse.json()) as MessagePageApiItem;
          if (userIdRef.current !== currentUserId) return;
          const mapped = msgPage.messages.map((message) =>
            toChatMessage(message, currentUserId),
          );
          commitCache((prev) => {
            const current = prev[id]?.userId === currentUserId ? prev[id] : undefined;
            const merged = current ? mergeMessages(current.messages, mapped) : mapped;
            const trimmed = trimCachedMessages(
              merged,
              msgPage.has_more,
              msgPage.next_before_id,
            );
            return {
              ...prev,
              [id]: {
                userId: currentUserId,
                status: "ready",
                data: convData,
                messages: trimmed.messages,
                messagesLoaded: true,
                messagesError: "",
                hasMoreOlder: trimmed.hasMoreOlder,
                olderCursor: trimmed.olderCursor,
                needsFullSync: false,
                lastAccessedAt: Date.now(),
              },
            };
          });
        })
        .catch(() => {
          // Hover prefetch is best-effort only.
        })
        .finally(() => {
          prefetchInFlightRef.current.delete(id);
        });
    },
    [commitCache, invalidateCachedConversation],
  );

  useEffect(() => {
    if (status !== "authenticated" || !user) return;
    const timer = window.setTimeout(() => void refreshConversations(), 0);
    const onRefresh = () => void refreshConversations();

    const onMessageCreated = (event: Event) => {
      const message = (event as CustomEvent<MessageApiItem>).detail;
      const currentUserId = userIdRef.current;
      if (!message || currentUserId === null) return;
      const convId = String(message.conversation_id);
      if (!cacheMirrorRef.current[convId]) return;
      commitCache((prev) => {
        const entry = prev[convId];
        if (!entry || entry.userId !== currentUserId) return prev;
        const trimmed = trimCachedMessages(
          mergeMessages(entry.messages, [toChatMessage(message, currentUserId)]),
          entry.hasMoreOlder,
          entry.olderCursor,
        );
        return {
          ...prev,
          [convId]: {
            ...entry,
            messages: trimmed.messages,
            hasMoreOlder: trimmed.hasMoreOlder,
            olderCursor: trimmed.olderCursor,
          },
        };
      });
    };

    const onReceiptUpdated = (event: Event) => {
      const receipt = (event as CustomEvent<ReceiptApiItem>).detail;
      const currentUserId = userIdRef.current;
      if (!receipt || currentUserId === null || receipt.user_id === currentUserId) {
        return;
      }
      const convId = String(receipt.conversation_id);
      const cached = cacheMirrorRef.current[convId];
      if (!cached || cached.userId !== currentUserId) return;
      const existing = cached.messages.find(
        (message) => message.id === String(receipt.message_id),
      );
      if (!existing || existing.senderId !== currentUserId) return;
      const nextStatus = receipt.read_at
        ? "read"
        : receipt.delivered_at
          ? "delivered"
          : "sent";
      commitCache((prev) => {
        const entry = prev[convId];
        if (!entry || entry.userId !== currentUserId) return prev;
        const target = entry.messages.find(
          (message) => message.id === String(receipt.message_id),
        );
        if (!target) return prev;
        return {
          ...prev,
          [convId]: {
            ...entry,
            messages: mergeMessages(entry.messages, [{ ...target, status: nextStatus }]),
          },
        };
      });
    };

    const onConversationUpdated = (event: Event) => {
      const detail = (event as CustomEvent<{ conversation_id: number }>).detail;
      const currentUserId = userIdRef.current;
      if (!detail || currentUserId === null) return;
      const convId = String(detail.conversation_id);
      if (!cacheMirrorRef.current[convId]) return;
      commitCache((prev) => {
        const entry = prev[convId];
        if (!entry || entry.userId !== currentUserId) return prev;
        return { ...prev, [convId]: { ...entry, needsFullSync: true } };
      });
    };

    window.addEventListener("signal:conversations-refresh", onRefresh);
    window.addEventListener("signal:profile-updated", onRefresh);
    window.addEventListener("signal:message-created", onMessageCreated);
    window.addEventListener("signal:receipt-updated", onReceiptUpdated);
    window.addEventListener("signal:conversation-updated", onConversationUpdated);
    return () => {
      window.clearTimeout(timer);
      window.removeEventListener("signal:conversations-refresh", onRefresh);
      window.removeEventListener("signal:profile-updated", onRefresh);
      window.removeEventListener("signal:message-created", onMessageCreated);
      window.removeEventListener("signal:receipt-updated", onReceiptUpdated);
      window.removeEventListener("signal:conversation-updated", onConversationUpdated);
    };
  }, [commitCache, refreshConversations, status, user]);

  const value = useMemo<ChatStoreContextValue>(
    () => ({
      conversations,
      conversationsState,
      conversationsError,
      cachedConversations,
      refreshConversations,
      upsertConversationMeta,
      upsertConversationMessages,
      invalidateCachedConversation,
      prefetchConversation,
    }),
    [
      cachedConversations,
      conversations,
      conversationsError,
      conversationsState,
      invalidateCachedConversation,
      prefetchConversation,
      refreshConversations,
      upsertConversationMessages,
      upsertConversationMeta,
    ],
  );

  return (
    <ChatStoreContext.Provider value={value}>{children}</ChatStoreContext.Provider>
  );
}

export function useChatStore() {
  const context = useContext(ChatStoreContext);
  if (!context) {
    throw new Error("useChatStore must be used within a ChatStoreProvider.");
  }
  return context;
}
