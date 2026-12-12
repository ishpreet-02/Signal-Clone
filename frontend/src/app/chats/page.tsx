"use client";

import Image from "next/image";
import Link from "next/link";
import { useState } from "react";
import { useAuth } from "@/auth/auth-provider";
import "./chats.css";

function Icon({ name }: { name: string }) {
  const paths: Record<string, React.ReactNode> = {
    menu: <><path d="M4 6h16M4 12h16M4 18h16" /></>,
    chats: <path d="M21 11.5a8.4 8.4 0 0 1-.9 3.8 8.5 8.5 0 0 1-7.6 4.7 8.4 8.4 0 0 1-3.8-.9L3 21l1.9-5.7a8.4 8.4 0 0 1-.9-3.8A8.5 8.5 0 0 1 8.7 3.9a8.4 8.4 0 0 1 3.8-.9h.5a8.5 8.5 0 0 1 8 8z" />,
    calls: <><path d="M22 16.9v3a2 2 0 0 1-2.2 2 19.8 19.8 0 0 1-8.6-3.1 19.4 19.4 0 0 1-6-6A19.8 19.8 0 0 1 2.1 4.2 2 2 0 0 1 4.1 2h3a2 2 0 0 1 2 1.7c.1 1 .4 2 .7 2.9a2 2 0 0 1-.5 2.1L8 10a16 16 0 0 0 6 6l1.3-1.3a2 2 0 0 1 2.1-.5c.9.3 1.9.6 2.9.7a2 2 0 0 1 1.7 2z" /></>,
    devices: <><rect x="7" y="2" width="10" height="20" rx="2"/><path d="M11 18h2"/></>,
    settings: <><circle cx="12" cy="12" r="3"/><path d="m19.4 15 .1.1 1.4 1.1-1.4 2.4-1.7-.6a8 8 0 0 1-1.7 1l-.3 1.8h-2.8l-.3-1.8a8 8 0 0 1-1.7-1l-1.7.6-1.4-2.4 1.4-1.1a8 8 0 0 1 0-2l-1.4-1.1 1.4-2.4 1.7.6a8 8 0 0 1 1.7-1l.3-1.8h2.8l.3 1.8a8 8 0 0 1 1.7 1l1.7-.6 1.4 2.4-1.4 1.1a8 8 0 0 1-.1 2Z"/></>,
    compose: <><path d="M12 20h9"/><path d="M16.5 3.5a2.1 2.1 0 0 1 3 3L8 18l-4 1 1-4Z"/></>,
    filter: <><path d="M4 7h16M7 12h10m-7 5h4"/></>,
    search: <><circle cx="11" cy="11" r="7"/><path d="m20 20-4-4"/></>,
  };
  return <svg aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round">{paths[name]}</svg>;
}

function SignalMark() {
  return <svg className="chat-welcome-mark" viewBox="0 0 56 56" aria-hidden="true">
    <path d="M28 3a25 25 0 0 0-22 37L4 52l12-3A25 25 0 1 0 28 3Z" fill="none" stroke="currentColor" strokeWidth="2.5" strokeDasharray="5 2" strokeLinejoin="round" />
    <path d="M28 8a20 20 0 0 0-17.5 30L9 47l9-2.5A20 20 0 1 0 28 8Z" fill="currentColor" />
  </svg>;
}

export default function ChatsPage() {
  const { user, status, error, refreshSession, logout } = useAuth();
  const [logoutError, setLogoutError] = useState("");
  const [loggingOut, setLoggingOut] = useState(false);
  const name = user?.display_name?.trim() || user?.phone_number || "Account";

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

  async function handleLogout() {
    setLoggingOut(true);
    setLogoutError("");
    try {
      await logout();
    } catch {
      setLogoutError("Unable to sign out. Please try again.");
      setLoggingOut(false);
    }
  }

  return (
    <main className="signal-desktop" aria-label="Signal Clone chats">
      <nav className="signal-rail" aria-label="Main navigation">
        <button className="rail-button rail-menu" aria-label="Open menu"><Icon name="menu" /></button>
        <div className="rail-links">
          <Link className="rail-button selected" href="/chats" aria-label="Chats" aria-current="page"><Icon name="chats" /></Link>
          <button className="rail-button" aria-label="Calls, coming soon" title="Coming Soon"><Icon name="calls" /></button>
          <button className="rail-button" aria-label="Linked devices, coming soon" title="Coming Soon"><Icon name="devices" /></button>
          <button className="rail-button rail-stories" aria-label="Stories, coming soon" title="Coming Soon"><span aria-hidden="true">◉</span></button>
        </div>
        <div className="rail-bottom">
          <details className="account-menu">
            <summary aria-label={`Account menu for ${name}`}>
              {user?.avatar_url ? <Image src={user.avatar_url} alt="" width={34} height={34} /> : <span className="account-initial">{name.slice(0, 1).toUpperCase()}</span>}
            </summary>
            <div className="account-popover">
              <strong>{name}</strong>
              <span>{user?.phone_number}</span>
              {logoutError && <span role="alert" className="logout-error">{logoutError}</span>}
              <button type="button" onClick={handleLogout} disabled={loggingOut}>{loggingOut ? "Signing out…" : "Sign out"}</button>
            </div>
          </details>
          <button type="button" className="rail-button" aria-label="Settings, coming soon" title="Coming Soon" disabled><Icon name="settings" /></button>
        </div>
      </nav>

      <aside className="conversation-sidebar" aria-label="Conversations">
        <header className="sidebar-header">
          <h1>Chats</h1>
          <div className="sidebar-actions">
            <button type="button" aria-label="New message, coming soon" title="Coming Soon" disabled><Icon name="compose" /></button>
            <button type="button" aria-label="More chat options" disabled><span aria-hidden="true">•••</span></button>
          </div>
        </header>
        <div className="chat-search-row">
          <label className="chat-search"><Icon name="search" /><input type="search" placeholder="Search" aria-label="Search conversations" disabled /></label>
          <button type="button" className="filter-button" aria-label="Unread filter, unavailable until chats are added" title="Unread filter" disabled><Icon name="filter" /></button>
        </div>
        <div className="conversation-list" role="list" aria-label="Conversation list">
          <div className="conversation-empty" role="status"><strong>No chats</strong><span>Recent chats will appear here.</span></div>
        </div>
        <div className="sidebar-footer"><span>Calls, Stories and linked devices</span><b>Coming Soon</b></div>
      </aside>

      <section className="chat-workspace" aria-label="Conversation workspace">
        <div className="welcome-content">
          <SignalMark />
          <h2>Welcome to Signal</h2>
          <p>See what&apos;s new in this update</p>
        </div>
      </section>
    </main>
  );
}
