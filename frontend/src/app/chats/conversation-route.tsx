"use client";

import { useParams, useRouter } from "next/navigation";
import Image from "next/image";
import { useCallback, useEffect, useRef, useState } from "react";
import { useAuth } from "@/auth/auth-provider";
import ChatFrame from "./chat-frame";
import ConversationHeader from "./conversation-header";
import MessageComposer from "./message-composer";
import MessageList from "./message-list";
import useMessageSocket from "./use-message-socket";
import type { ConversationMessage } from "./conversation-types";
import { ComingSoonDialog, ConfirmationDialog } from "./conversation-dialogs";
import "./chats.css";
import type { DevelopmentConversationFixture } from "./fixtures/development-conversations";

const developmentFixtureIds = ["development-preview", "development-direct-preview"];
type ConversationApi = {
  id: number;
  type: "direct" | "group";
  display_name: string;
  avatar_url: string | null;
  participants: Array<{ id: number; display_name: string | null; phone_number: string; avatar_url: string | null }>;
  message_request_status: "pending" | "accepted" | "blocked" | null;
  message_request_direction: "incoming" | "outgoing" | null;
  message_request_blocked_by_me: boolean;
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
};
type MessagePageApi = { messages: MessageApi[]; has_more: boolean; next_before_id: number | null; next_after_id: number | null };

function toChatMessage(message: MessageApi, currentUserId: number): ConversationMessage {
  return {
    id: String(message.id),
    senderId: message.sender_id,
    senderName: message.sender_name,
    senderAvatarUrl: message.sender_avatar_url,
    text: message.content,
    createdAt: message.created_at,
    status: message.sender_id === currentUserId ? "sent" : undefined,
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
  const activeConversationIdRef = useRef<string | null>(null);
  const messagesRef = useRef<ConversationMessage[]>([]);
  const olderCursor = useRef<number | null>(null);
  const olderRequest = useRef(false);
  const sendRequests = useRef(new Set<string>());
  const requestActionInFlight = useRef(false);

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
  useEffect(() => {
    activeConversationIdRef.current = activeConversationId;
  }, [activeConversationId]);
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
  }, [mergeIntoMessages, refreshSession, replaceMessages, user]);

  useEffect(() => {
    if (status !== "authenticated" || !user || !activeConversationId) return;
    let active = true;
    const id = activeConversationId;
    const timer = window.setTimeout(() => void loadMessages(id, () => active), 0);
    return () => { active = false; window.clearTimeout(timer); };
  }, [activeConversationId, loadMessages, status, user]);

  const loadOlder = useCallback(async () => {
    const id = activeConversationId;
    const cursor = olderCursor.current;
    if (!id || cursor === null || olderRequest.current) return;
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
      if (activeConversationIdRef.current !== id) return;
      mergeIntoMessages(page.messages.map((message) => toChatMessage(message, user!.id)));
      setHasMoreOlder(page.has_more);
      olderCursor.current = page.next_before_id;
    } catch (cause) {
      if (activeConversationIdRef.current === id) {
        setMessageError(cause instanceof Error ? cause.message : "Earlier messages could not be loaded.");
      }
    } finally {
      if (activeConversationIdRef.current === id) {
        olderRequest.current = false;
        setLoadingOlder(false);
      }
    }
  }, [activeConversationId, mergeIntoMessages, refreshSession, user]);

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
      mergeIntoMessages(page.messages.map((message) => toChatMessage(message, user.id)));
      if (!page.has_more || page.next_after_id === null) more = false;
      else cursor = page.next_after_id;
    }
    emitSidebarRefresh();
  }, [activeConversationId, mergeIntoMessages, refreshSession, user]);

  const onSocketMessage = useCallback((event: { data: MessageApi }) => {
    emitSidebarRefresh();
    if (String(event.data.conversation_id) === activeConversationId && user) {
      mergeIntoMessages([toChatMessage(event.data, user.id)]);
      void loadConversation(activeConversationId, () => activeConversationIdRef.current === activeConversationId);
    }
  }, [activeConversationId, loadConversation, mergeIntoMessages, user]);

  useMessageSocket({
    enabled: !!activeConversationId && messageState === "ready" && !isDevelopmentFixture,
    onMessage: onSocketMessage,
    onConnected: () => void synchronizeMessages(),
  });

  const sendMessage = useCallback(async (content: string, clientMessageId: string) => {
    const id = activeConversationId;
    if (!id || !user || sendRequests.current.has(clientMessageId)) return "A message request is already in progress.";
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
      if (activeConversationIdRef.current === id) {
        mergeIntoMessages([toChatMessage(saved, user.id)]);
      }
      emitSidebarRefresh();
      void loadConversation(id, () => activeConversationIdRef.current === id);
      return true;
    } catch {
      return "Message was not saved. Check your connection and try again.";
    } finally {
      sendRequests.current.delete(clientMessageId);
      if (activeConversationIdRef.current === id && messagesRef.current.some((message) => message.id === `pending:${clientMessageId}`)) {
        const next = messagesRef.current.filter((message) => message.id !== `pending:${clientMessageId}`);
        messagesRef.current = next;
        setMessages(next);
      }
    }
  }, [activeConversationId, getCsrfToken, loadConversation, mergeIntoMessages, refreshSession, user]);

  const performRequestAction = useCallback(async (action: "accept" | "block") => {
    const id = activeConversationId;
    if (!id || requestActionInFlight.current) return;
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
      await loadConversation(id, () => activeConversationIdRef.current === id);
      emitSidebarRefresh();
    } catch (cause) {
      setRequestError(cause instanceof Error ? cause.message : "Unable to update this message request.");
    } finally {
      requestActionInFlight.current = false;
      setRequestAction(null);
    }
  }, [activeConversationId, getCsrfToken, loadConversation, refreshSession]);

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
      phoneNumber: conversation!.type === "direct"
        ? conversation!.participants.find((participant) => participant.id !== user.id)?.phone_number
        : undefined,
      members: conversation!.participants.map((participant) => ({
        id: participant.id,
        name: participant.display_name || participant.phone_number,
        avatarUrl: participant.avatar_url,
      })),
      messageRequestStatus: conversation!.message_request_status,
      messageRequestDirection: conversation!.message_request_direction,
      messageRequestBlockedByMe: conversation!.message_request_blocked_by_me,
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
    currentConversation.messageRequestDirection === "incoming";
  const blockedRequest = !activeFixture && currentConversation.messageRequestStatus === "blocked";

  return (
    <ChatFrame activeConversation>
      <div className="active-conversation">
        <ConversationHeader conversation={currentConversation} onBack={() => router.push("/chats")} />
        <MessageList
          messages={activeFixture?.messages ?? messages}
          currentUserId={activeFixture?.currentUserId ?? user.id}
          isGroup={currentConversation.isGroup}
          unreadAfterMessageId={activeFixture?.unreadAfterMessageId}
          typingUsers={activeFixture?.typingUsers ?? []}
          hasMoreOlder={!activeFixture && hasMoreOlder}
          loadingOlder={loadingOlder}
          onLoadOlder={() => void loadOlder()}
          loading={!activeFixture && messageState === "loading"}
          error={!activeFixture ? messageError : ""}
          onRetry={() => activeConversationId && void loadMessages(activeConversationId)}
          intro={requestProfile}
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
          <span>You accepted {currentConversation.name}&apos;s message request</span>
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
            disabled={activeFixture ? false : messageState !== "ready" || currentConversation.isGroup || blockedRequest}
            onSend={activeFixture ? async () => false : sendMessage}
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
