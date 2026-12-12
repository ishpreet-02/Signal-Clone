"use client";

import { useParams, useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { useAuth } from "@/auth/auth-provider";
import ChatFrame from "./chat-frame";
import ConversationHeader from "./conversation-header";
import MessageComposer from "./message-composer";
import MessageList from "./message-list";
import { ComingSoonDialog } from "./conversation-dialogs";
import "./chats.css";
import type { DevelopmentConversationFixture } from "./fixtures/development-conversations";

const developmentFixtureIds = ["development-preview", "development-direct-preview"];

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

  useEffect(() => {
    if (process.env.NODE_ENV !== "development" || !developmentFixtureIds.includes(params.id)) return;
    let active = true;
    void import("./fixtures/development-conversations").then((module) => {
      if (active) setFixture(module.developmentConversationFixtures[params.id] ?? null);
    });
    return () => { active = false; };
  }, [params.id]);

  if (status === "loading" || status === "unauthenticated" ||
      (status === "authenticated" && (!user || !user.profile_complete))) {
    return <RouteStatus>Loading…</RouteStatus>;
  }
  if (status === "error") return <RouteStatus error onRetry={() => void refreshSession()}>{error}</RouteStatus>;
  if (!user) return <RouteStatus>Conversation unavailable.</RouteStatus>;

  const activeFixture = fixture?.conversation.id === params.id ? fixture : null;
  if (!activeFixture) {
    const isDevelopmentFixture = process.env.NODE_ENV === "development" && developmentFixtureIds.includes(params.id);
    return <RouteStatus>{isDevelopmentFixture ? "Loading conversation…" : "Conversation unavailable."}</RouteStatus>;
  }

  return (
    <ChatFrame activeConversation>
      <div className="active-conversation">
        <ConversationHeader conversation={activeFixture.conversation} onBack={() => router.push("/chats")} />
        <MessageList
          messages={activeFixture.messages}
          currentUserId={activeFixture.currentUserId}
          isGroup={activeFixture.conversation.isGroup}
          unreadAfterMessageId={activeFixture.unreadAfterMessageId}
          typingUsers={activeFixture.typingUsers}
        />
        <MessageComposer
          onSend={() => false}
          onEmoji={() => setComingSoon("Emoji picker")}
          onAttachment={() => setComingSoon("Attachments")}
        />
      </div>
      <ComingSoonDialog feature={comingSoon} open={!!comingSoon} onClose={() => setComingSoon("")} />
    </ChatFrame>
  );
}
