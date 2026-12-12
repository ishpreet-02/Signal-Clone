"use client";

import { useParams, useRouter } from "next/navigation";
import { useCallback, useEffect, useState } from "react";
import { useAuth } from "@/auth/auth-provider";
import ChatFrame from "./chat-frame";
import ConversationHeader from "./conversation-header";
import MessageComposer from "./message-composer";
import MessageList from "./message-list";
import { ComingSoonDialog } from "./conversation-dialogs";
import "./chats.css";
import type { DevelopmentConversationFixture } from "./fixtures/development-conversations";

const developmentFixtureIds = ["development-preview", "development-direct-preview"];
type ConversationApi = {
  id: number;
  type: "direct" | "group";
  display_name: string;
  avatar_url: string | null;
  participants: Array<{ id: number; display_name: string | null; phone_number: string; avatar_url: string | null }>;
};
type ConversationLoad = { id: string; status: "ready" | "error" | "missing"; data?: ConversationApi };

function RouteStatus({ children, error, onRetry }: { children: string; error?: boolean; onRetry?: () => void }) {
  return <main className="auth-route-status" role={error ? "alert" : "status"}>
    <p>{children}</p>{error && onRetry && <button type="button" onClick={onRetry}>Try again</button>}
  </main>;
}

export default function ConversationRoute() {
  const params = useParams<{ id: string }>();
  const router = useRouter();
  const { user, status, error, refreshSession } = useAuth();
  const [comingSoon, setComingSoon] = useState("");
  const [fixture, setFixture] = useState<DevelopmentConversationFixture | null>(null);
  const [conversationLoad, setConversationLoad] = useState<ConversationLoad | null>(null);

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

  if (status === "loading" || status === "unauthenticated" ||
      (status === "authenticated" && (!user || !user.profile_complete))) {
    return <RouteStatus>Loading…</RouteStatus>;
  }
  if (status === "error") return <RouteStatus error onRetry={() => void refreshSession()}>{error}</RouteStatus>;
  if (!user) return <RouteStatus>Conversation unavailable.</RouteStatus>;

  const isDevelopmentFixture = process.env.NODE_ENV === "development" && developmentFixtureIds.includes(params.id);
  const activeFixture = fixture?.conversation.id === params.id ? fixture : null;
  const currentLoad = conversationLoad?.id === params.id ? conversationLoad : null;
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
    };

  return (
    <ChatFrame activeConversation>
      <div className="active-conversation">
        <ConversationHeader conversation={currentConversation} onBack={() => router.push("/chats")} />
        <MessageList
          messages={activeFixture?.messages ?? []}
          currentUserId={activeFixture?.currentUserId ?? user.id}
          isGroup={currentConversation.isGroup}
          unreadAfterMessageId={activeFixture?.unreadAfterMessageId}
          typingUsers={activeFixture?.typingUsers ?? []}
        />
        <MessageComposer
          disabled={!activeFixture}
          onSend={() => false}
          onEmoji={() => setComingSoon("Emoji picker")}
          onAttachment={() => setComingSoon("Attachments")}
        />
      </div>
      <ComingSoonDialog feature={comingSoon} open={!!comingSoon} onClose={() => setComingSoon("")} />
    </ChatFrame>
  );
}
