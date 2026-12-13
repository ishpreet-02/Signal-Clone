"use client";

import { useAuth } from "@/auth/auth-provider";
import ChatFrame from "@/app/chats/chat-frame";
import { ChatStoreProvider } from "@/app/chats/chat-store-provider";
import MessageRealtimeProvider from "@/app/chats/message-realtime-provider";

function SettingsContent() {
  const { status, refreshSession } = useAuth();

  if (status === "loading" || status === "unauthenticated") {
    return (
      <main className="settings-auth-state" role="status" aria-live="polite">
        <p>{status === "loading" ? "Loading settings…" : "Redirecting to sign in…"}</p>
      </main>
    );
  }

  if (status === "error") {
    return (
      <main className="settings-auth-state" role="alert">
        <p>Unable to load your account right now.</p>
        <button type="button" className="settings-primary-button" onClick={() => void refreshSession()}>
          Retry
        </button>
      </main>
    );
  }

  return <ChatFrame settingsMode />;
}

export default function SettingsPage() {
  return (
    <MessageRealtimeProvider>
      <ChatStoreProvider>
        <SettingsContent />
      </ChatStoreProvider>
    </MessageRealtimeProvider>
  );
}
