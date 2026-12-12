"use client";

import { useAuth } from "@/auth/auth-provider";
import ChatFrame, { SignalMark } from "./chat-frame";

export default function ChatsPage() {
  const { user, status, error, refreshSession } = useAuth();

  if (status === "loading" || status === "unauthenticated" ||
      (status === "authenticated" && (!user || !user.profile_complete))) {
    return <main className="auth-route-status" role="status">Loading…</main>;
  }
  if (status === "error") {
    return (
      <main className="auth-route-status" role="alert">
        <p>{error}</p>
        <button type="button" onClick={() => void refreshSession()}>Try again</button>
      </main>
    );
  }

  return (
    <ChatFrame>
      <div className="welcome-content">
        <SignalMark />
        <h2>Welcome to Signal</h2>
        <p>See what&apos;s new in this update</p>
      </div>
    </ChatFrame>
  );
}
