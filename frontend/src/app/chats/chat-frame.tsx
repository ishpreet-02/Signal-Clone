"use client";

import Image from "next/image";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useCallback, useEffect, useRef, useState, type ReactNode } from "react";
import { useAuth } from "@/auth/auth-provider";
import { ConfirmationDialog } from "./conversation-dialogs";
import ConversationSidebar from "./conversation-sidebar";
import { PlaceholderFeatureDialog } from "./placeholder-panels";
import { SettingsModal, SettingsPanel, type SettingsCategory } from "./settings-panel";
import "./chats.css";

const LAST_CHAT_PATH_KEY = "signal:last-chat-path";

function Icon({ name }: { name: string }) {
  const paths: Record<string, ReactNode> = {
    menu: <path d="M4 6h16M4 12h16M4 18h16" />,
    chats: <path d="M21 11.5a8.4 8.4 0 0 1-.9 3.8 8.5 8.5 0 0 1-7.6 4.7 8.4 8.4 0 0 1-3.8-.9L3 21l1.9-5.7a8.4 8.4 0 0 1-.9-3.8A8.5 8.5 0 0 1 8.7 3.9a8.4 8.4 0 0 1 3.8-.9h.5a8.5 8.5 0 0 1 8 8z" />,
    calls: <path d="M22 16.9v3a2 2 0 0 1-2.2 2 19.8 19.8 0 0 1-8.6-3.1 19.4 19.4 0 0 1-6-6A19.8 19.8 0 0 1 2.1 4.2 2 2 0 0 1 4.1 2h3a2 2 0 0 1 2 1.7c.1 1 .4 2 .7 2.9a2 2 0 0 1-.5 2.1L8 10a16 16 0 0 0 6 6l1.3-1.3a2 2 0 0 1 2.1-.5c.9.3 1.9.6 2.9.7a2 2 0 0 1 1.7 2z" />,
    devices: <><rect x="7" y="2" width="10" height="20" rx="2"/><path d="M11 18h2"/></>,
    settings: <><circle cx="12" cy="12" r="3"/><path d="m19.4 15 .1.1 1.4 1.1-1.4 2.4-1.7-.6a8 8 0 0 1-1.7 1l-.3 1.8h-2.8l-.3-1.8a8 8 0 0 1-1.7-1l-1.7.6-1.4-2.4 1.4-1.1a8 8 0 0 1 0-2l-1.4-1.1 1.4-2.4 1.7.6a8 8 0 0 1 1.7-1l.3-1.8h2.8l.3 1.8a8 8 0 0 1 1.7 1l1.7-.6 1.4 2.4-1.4 1.1a8 8 0 0 1-.1 2Z"/></>,
    compose: <><path d="M12 20h9"/><path d="M16.5 3.5a2.1 2.1 0 0 1 3 3L8 18l-4 1 1-4Z"/></>,
    filter: <path d="M4 7h16M7 12h10m-7 5h4" />,
    search: <><circle cx="11" cy="11" r="7"/><path d="m20 20-4-4"/></>,
  };
  return <svg aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round">{paths[name]}</svg>;
}

export function SignalMark() {
  return <svg className="chat-welcome-mark" viewBox="0 0 56 56" aria-hidden="true">
    <path d="M28 3a25 25 0 0 0-22 37L4 52l12-3A25 25 0 1 0 28 3Z" fill="none" stroke="currentColor" strokeWidth="2.5" strokeDasharray="5 2" strokeLinejoin="round" />
    <path d="M28 8a20 20 0 0 0-17.5 30L9 47l9-2.5A20 20 0 1 0 28 8Z" fill="currentColor" />
  </svg>;
}

function readLastChatPath(): string {
  if (typeof window === "undefined") return "/chats";
  const stored = window.sessionStorage.getItem(LAST_CHAT_PATH_KEY);
  return stored && (stored === "/chats" || /^\/chats\/\d+$/.test(stored)) ? stored : "/chats";
}

export default function ChatFrame({
  children,
  activeConversation = false,
  settingsMode = false,
  initialSettingsCategory = "profile",
}: {
  children?: ReactNode;
  activeConversation?: boolean;
  settingsMode?: boolean;
  initialSettingsCategory?: SettingsCategory;
}) {
  const pathname = usePathname();
  const router = useRouter();
  const { user, logout } = useAuth();
  const [logoutError, setLogoutError] = useState("");
  const [loggingOut, setLoggingOut] = useState(false);
  const [confirmLogout, setConfirmLogout] = useState(false);
  const [menuOpen, setMenuOpen] = useState(false);
  const [accountOpen, setAccountOpen] = useState(false);
  const [settingsOpen, setSettingsOpen] = useState(false);
  const [settingsCategory, setSettingsCategory] = useState<SettingsCategory>(initialSettingsCategory);
  const [placeholderFeature, setPlaceholderFeature] = useState<"calls" | "stories" | null>(null);
  const menuRef = useRef<HTMLDivElement>(null);
  const accountRef = useRef<HTMLDivElement>(null);
  const name = user?.display_name?.trim() || user?.phone_number || "Account";

  useEffect(() => {
    if (pathname === "/chats" || /^\/chats\/\d+$/.test(pathname)) {
      window.sessionStorage.setItem(LAST_CHAT_PATH_KEY, pathname);
    }
  }, [pathname]);

  const openSettings = useCallback(
    (category: SettingsCategory = "profile") => {
      setMenuOpen(false);
      setAccountOpen(false);
      setSettingsCategory(category);
      if (!settingsMode) {
        setSettingsOpen(true);
      }
    },
    [settingsMode],
  );

  useEffect(() => {
    const onOpenSettings = (event: Event) => {
      const detail = (event as CustomEvent<{ category?: SettingsCategory }>).detail;
      openSettings(detail?.category ?? "profile");
    };
    window.addEventListener("signal:open-settings", onOpenSettings);
    return () => window.removeEventListener("signal:open-settings", onOpenSettings);
  }, [openSettings]);

  useEffect(() => {
    if (!menuOpen && !accountOpen) return;
    const onPointerDown = (event: MouseEvent) => {
      const target = event.target as Node;
      if (menuOpen && menuRef.current && !menuRef.current.contains(target)) setMenuOpen(false);
      if (accountOpen && accountRef.current && !accountRef.current.contains(target)) setAccountOpen(false);
    };
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        setMenuOpen(false);
        setAccountOpen(false);
      }
    };
    window.addEventListener("mousedown", onPointerDown);
    window.addEventListener("keydown", onKeyDown);
    return () => {
      window.removeEventListener("mousedown", onPointerDown);
      window.removeEventListener("keydown", onKeyDown);
    };
  }, [accountOpen, menuOpen]);

  async function handleLogout() {
    setLoggingOut(true);
    setLogoutError("");
    try {
      await logout();
      setConfirmLogout(false);
    } catch {
      setLogoutError("Unable to sign out. Please try again.");
      setConfirmLogout(false);
      setLoggingOut(false);
    }
  }

  function handleCloseSettingsPage() {
    router.push(readLastChatPath());
  }

  function handleNewMessageFromMenu() {
    setMenuOpen(false);
    if (settingsMode) {
      router.push("/chats");
      return;
    }
    window.dispatchEvent(new CustomEvent("signal:open-compose"));
  }

  const workspaceHasContent = activeConversation || settingsMode;

  return (
    <main className={`signal-desktop${workspaceHasContent ? " has-active-conversation" : ""}`} aria-label="Signal Clone chats">
      <nav className="signal-rail" aria-label="Main navigation">
        <div className="rail-menu-root" ref={menuRef}>
          <button
            type="button"
            className={`rail-button rail-menu${menuOpen ? " selected" : ""}`}
            aria-label="Open menu"
            aria-haspopup="menu"
            aria-expanded={menuOpen}
            onClick={() => {
              setAccountOpen(false);
              setMenuOpen((value) => !value);
            }}
          >
            <Icon name="menu" />
          </button>
          {menuOpen && (
            <div className="rail-popover" role="menu" aria-label="Signal Clone menu">
              <button type="button" role="menuitem" onClick={handleNewMessageFromMenu}>New message</button>
              <button type="button" role="menuitem" onClick={() => openSettings("profile")}>Settings</button>
              <button
                type="button"
                role="menuitem"
                onClick={() => {
                  setMenuOpen(false);
                  setPlaceholderFeature("calls");
                }}
              >
                Calls
              </button>
              <button
                type="button"
                role="menuitem"
                onClick={() => {
                  setMenuOpen(false);
                  setPlaceholderFeature("stories");
                }}
              >
                Stories
              </button>
              <button
                type="button"
                role="menuitem"
                className="is-danger"
                onClick={() => {
                  setMenuOpen(false);
                  setConfirmLogout(true);
                }}
              >
                Sign out
              </button>
            </div>
          )}
        </div>
        <div className="rail-links">
          <Link
            className={`rail-button${!settingsMode ? " selected" : ""}`}
            href="/chats"
            aria-label="Chats"
            aria-current={!settingsMode ? "page" : undefined}
            title="Chats"
            onClick={(event) => {
              if (settingsMode) {
                event.preventDefault();
                router.push(readLastChatPath());
              }
            }}
          >
            <Icon name="chats" />
          </Link>
          <button
            type="button"
            className={`rail-button${placeholderFeature === "calls" ? " selected" : ""}`}
            aria-label="Calls"
            title="Calls"
            onClick={() => setPlaceholderFeature("calls")}
          >
            <Icon name="calls" />
          </button>
          <button
            type="button"
            className={`rail-button${((settingsOpen || settingsMode) && settingsCategory === "linked-devices") ? " selected" : ""}`}
            aria-label="Linked devices"
            title="Linked devices"
            onClick={() => openSettings("linked-devices")}
          >
            <Icon name="devices" />
          </button>
          <button
            type="button"
            className={`rail-button rail-stories${placeholderFeature === "stories" ? " selected" : ""}`}
            aria-label="Stories"
            title="Stories"
            onClick={() => setPlaceholderFeature("stories")}
          >
            <span aria-hidden="true">◉</span>
          </button>
        </div>
        <div className="rail-bottom">
          <div className="account-menu" ref={accountRef}>
            <button
              type="button"
              className="account-trigger"
              aria-label={`Account menu for ${name}`}
              aria-haspopup="menu"
              aria-expanded={accountOpen}
              onClick={() => {
                setMenuOpen(false);
                setAccountOpen((value) => !value);
              }}
            >
              {user?.avatar_url ? <Image src={user.avatar_url} alt="" width={34} height={34} /> : <span className="account-initial">{name.slice(0, 1).toUpperCase()}</span>}
            </button>
            {accountOpen && (
              <div className="account-popover" role="menu" aria-label="Account menu">
                <strong>{name}</strong>
                <span>{user?.phone_number}</span>
                {logoutError && <span role="alert" className="logout-error">{logoutError}</span>}
                <button type="button" role="menuitem" onClick={() => openSettings("profile")}>Edit profile</button>
                <button type="button" role="menuitem" onClick={() => openSettings("account")}>Account settings</button>
                <button
                  type="button"
                  role="menuitem"
                  className="is-danger"
                  onClick={() => {
                    setAccountOpen(false);
                    setConfirmLogout(true);
                  }}
                  disabled={loggingOut}
                >
                  {loggingOut ? "Signing out…" : "Sign out"}
                </button>
              </div>
            )}
          </div>
          <button
            type="button"
            className={`rail-button${settingsMode || (settingsOpen && settingsCategory !== "linked-devices") ? " selected" : ""}`}
            aria-label="Settings"
            title="Settings"
            onClick={() => openSettings("profile")}
          >
            <Icon name="settings" />
          </button>
        </div>
      </nav>

      <ConversationSidebar />

      <section
        className={`chat-workspace${workspaceHasContent ? " active-chat-workspace" : ""}`}
        aria-label={settingsMode ? "Settings workspace" : "Conversation workspace"}
      >
        {settingsMode ? (
          <div className="settings-page-frame">
            <SettingsPanel
              key={settingsCategory}
              initialCategory={settingsCategory}
              onClose={handleCloseSettingsPage}
              closeLabel="Return to chats"
            />
          </div>
        ) : (
          children
        )}
      </section>

      {!settingsMode && (
        <SettingsModal
          open={settingsOpen}
          initialCategory={settingsCategory}
          onClose={() => setSettingsOpen(false)}
        />
      )}

      <PlaceholderFeatureDialog
        feature={placeholderFeature}
        open={placeholderFeature !== null}
        onClose={() => setPlaceholderFeature(null)}
      />

      <ConfirmationDialog
        open={confirmLogout}
        title="Sign out of Signal Clone?"
        description="Your active session will be revoked on this device. You can sign in again with your phone number."
        confirmLabel={loggingOut ? "Signing out…" : "Sign out"}
        onCancel={() => setConfirmLogout(false)}
        onConfirm={() => void handleLogout()}
      />
    </main>
  );
}
