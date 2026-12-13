"use client";

import Image from "next/image";
import { parsePhoneNumberFromString } from "libphonenumber-js";
import { usePathname, useRouter } from "next/navigation";
import { useCallback, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { useAuth } from "@/auth/auth-provider";
import AvatarImage from "../avatar-image";
import AvatarUploadControls from "../avatar-upload-controls";
import { uploadStagedGroupAvatarFile, validateSelectedAvatarFile } from "../avatar-upload";
import { DEFAULT_GROUP_AVATAR, GROUP_AVATARS } from "../avatars";
import { useChatStore } from "./chat-store-provider";
import ConversationRow, { type ConversationRowData } from "./conversation-row";

type Contact = {
  id: number;
  phone_number: string;
  display_name: string | null;
  avatar_url: string | null;
};

type ApiUser = Contact;

function Icon({ name }: { name: "search" | "back" }) {
  return name === "search" ? (
    <svg aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round"><circle cx="11" cy="11" r="7"/><path d="m20 20-4-4"/></svg>
  ) : <span aria-hidden="true">‹</span>;
}

function formatTimestamp(value: string): string {
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "";
  const now = new Date();
  const sameDay = date.toDateString() === now.toDateString();
  if (sameDay) return new Intl.DateTimeFormat(undefined, { hour: "numeric", minute: "2-digit" }).format(date);
  const yesterday = new Date(now);
  yesterday.setDate(now.getDate() - 1);
  if (date.toDateString() === yesterday.toDateString()) return "Yesterday";
  return new Intl.DateTimeFormat(undefined, { month: "short", day: "numeric" }).format(date);
}

function displayName(contact: Contact): string {
  return contact.display_name?.trim() || contact.phone_number;
}

function ContactAvatar({ contact, size = 44 }: { contact: Contact; size?: number }) {
  return <span className="conversation-avatar" style={{ width: size, height: size }}>
    <AvatarImage src={contact.avatar_url} name={displayName(contact)} size={size} />
  </span>;
}

function ContactRow({ contact, action }: { contact: Contact; action?: ReactNode }) {
  return <div className="compose-contact-row">
    <ContactAvatar contact={contact} />
    <span className="compose-contact-label"><strong>{displayName(contact)}</strong><span>{contact.phone_number}</span></span>
    {action}
  </div>;
}

function ContactPicker({ onBack }: { onBack: () => void }) {
  const { user, getCsrfToken, refreshSession } = useAuth();
  const router = useRouter();
  const [search, setSearch] = useState("");
  const [contacts, setContacts] = useState<Contact[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [discovery, setDiscovery] = useState<ApiUser | null>(null);
  const [discoveryStatus, setDiscoveryStatus] = useState("");
  const [busyContactId, setBusyContactId] = useState<number | null>(null);
  const [groupMode, setGroupMode] = useState(false);
  const [groupStep, setGroupStep] = useState<"members" | "details">("members");
  const [selectedMembers, setSelectedMembers] = useState<number[]>([]);
  const [selectedContacts, setSelectedContacts] = useState<Record<number, Contact>>({});
  const [groupName, setGroupName] = useState("");
  const [groupAvatar, setGroupAvatar] = useState<string | null>(null);
  const [stagedGroupFile, setStagedGroupFile] = useState<{
    file: File;
    contentType: string;
    previewUrl: string;
  } | null>(null);
  const [groupUploadError, setGroupUploadError] = useState("");
  const [groupBusy, setGroupBusy] = useState(false);
  const [groupError, setGroupError] = useState("");
  const groupPreviewUrlRef = useRef<string | null>(null);
  const groupCreateInFlight = useRef(false);

  useEffect(() => {
    return () => {
      if (groupPreviewUrlRef.current) {
        URL.revokeObjectURL(groupPreviewUrlRef.current);
        groupPreviewUrlRef.current = null;
      }
    };
  }, []);

  function clearStagedGroupPhoto() {
    if (groupPreviewUrlRef.current) {
      URL.revokeObjectURL(groupPreviewUrlRef.current);
      groupPreviewUrlRef.current = null;
    }
    setStagedGroupFile(null);
    setGroupUploadError("");
  }

  async function handleGroupFileSelected(file: File) {
    setGroupUploadError("");
    setGroupError("");
    const result = await validateSelectedAvatarFile(file);
    if (!result.ok) {
      setGroupUploadError(result.error);
      return;
    }
    if (groupPreviewUrlRef.current) {
      URL.revokeObjectURL(groupPreviewUrlRef.current);
    }
    groupPreviewUrlRef.current = result.previewUrl;
    setStagedGroupFile({
      file,
      contentType: result.contentType,
      previewUrl: result.previewUrl,
    });
  }

  const normalizedPhone = useMemo(() => {
    const parsed = parsePhoneNumberFromString(search.trim());
    return parsed?.isValid() ? parsed.number : null;
  }, [search]);
  const hasInternationalNumberPrefix = search.trim().startsWith("+");

  useEffect(() => {
    let active = true;
    const timer = window.setTimeout(async () => {
      setLoading(true);
      setError("");
      try {
        const suffix = search.trim() ? `?search=${encodeURIComponent(search.trim())}` : "";
        const response = await fetch(`/api/v1/contacts${suffix}`, { cache: "no-store" });
        if (response.status === 401) {
          void refreshSession();
          throw new Error("Your session has expired. Sign in again.");
        }
        if (!response.ok) throw new Error("Contacts are unavailable. Try again.");
        const data: unknown = await response.json();
        if (!Array.isArray(data)) throw new Error("Contacts are unavailable. Try again.");
        if (active) setContacts(data as Contact[]);
      } catch (cause) {
        if (active) setError(cause instanceof Error ? cause.message : "Contacts are unavailable. Try again.");
      } finally {
        if (active) setLoading(false);
      }
    }, search.trim() ? 180 : 0);
    return () => { active = false; window.clearTimeout(timer); };
  }, [refreshSession, search]);

  const savedIds = useMemo(() => new Set(contacts.map((contact) => contact.id)), [contacts]);
  const isSelf = normalizedPhone !== null && normalizedPhone === user?.phone_number;

  const discover = useCallback(async () => {
    if (!normalizedPhone) {
      setDiscoveryStatus("Enter a valid international phone number, including + and the country code.");
      return;
    }
    if (isSelf) {
      setDiscoveryStatus("You cannot add yourself as a contact.");
      return;
    }
    setDiscovery(null);
    setDiscoveryStatus("Searching…");
    try {
      const response = await fetch(`/api/v1/users/search?phone_number=${encodeURIComponent(normalizedPhone)}`, { cache: "no-store" });
      if (response.status === 404) {
        setDiscoveryStatus("No registered user found for that number.");
        return;
      }
      if (response.status === 401) {
        void refreshSession();
        throw new Error("Your session has expired. Sign in again.");
      }
      if (!response.ok) throw new Error("User search failed. Try again.");
      setDiscovery(await response.json() as ApiUser);
      setDiscoveryStatus("");
    } catch (cause) {
      setDiscoveryStatus(cause instanceof Error ? cause.message : "User search failed. Try again.");
    }
  }, [isSelf, normalizedPhone, refreshSession]);

  async function addContact(contact: ApiUser) {
    setBusyContactId(contact.id);
    setDiscoveryStatus("");
    try {
      const csrf = await getCsrfToken();
      const response = await fetch("/api/v1/contacts", {
        method: "POST",
        headers: { "Content-Type": "application/json", "X-CSRF-Token": csrf },
        body: JSON.stringify({ contact_user_id: contact.id }),
      });
      if (response.status === 409) throw new Error("This user is already in your contacts.");
      if (response.status === 404) throw new Error("Registered user not found.");
      if (response.status === 401) {
        void refreshSession();
        throw new Error("Your session has expired. Sign in again.");
      }
      if (response.status === 403) throw new Error("This request could not be verified. Refresh and try again.");
      if (!response.ok) throw new Error("Unable to add this contact. Try again.");
      const saved = await response.json() as Contact;
      setContacts((current) => [...current, saved]);
      setDiscovery(saved);
    } catch (cause) {
      setDiscoveryStatus(cause instanceof Error ? cause.message : "Unable to add this contact. Try again.");
    } finally {
      setBusyContactId(null);
    }
  }

  async function startConversation(contact: Contact) {
    setBusyContactId(contact.id);
    setError("");
    try {
      const csrf = await getCsrfToken();
      const response = await fetch("/api/v1/conversations/direct", {
        method: "POST",
        headers: { "Content-Type": "application/json", "X-CSRF-Token": csrf },
        body: JSON.stringify({ participant_user_id: contact.id }),
      });
      if (response.status === 401) {
        void refreshSession();
        throw new Error("Your session has expired. Sign in again.");
      }
      if (response.status === 403) throw new Error("This request could not be verified. Refresh and try again.");
      if (!response.ok) throw new Error("Unable to open this conversation. Try again.");
      const conversation = await response.json() as { id: number };
      router.push(`/chats/${conversation.id}`);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Unable to open this conversation. Try again.");
    } finally {
      setBusyContactId(null);
    }
  }

  async function createGroup() {
    const name = groupName.trim();
    if (!name || selectedMembers.length === 0 || groupCreateInFlight.current) return;
    groupCreateInFlight.current = true;
    setGroupBusy(true);
    setGroupError("");
    setGroupUploadError("");
    try {
      let stagedToken: string | null = null;
      if (stagedGroupFile) {
        const staged = await uploadStagedGroupAvatarFile({
          file: stagedGroupFile.file,
          contentType: stagedGroupFile.contentType,
          getCsrfToken,
          refreshSession,
        });
        stagedToken = staged.staged_avatar_token;
      }
      const csrf = await getCsrfToken();
      const bodyPayload: {
        name: string;
        member_ids: number[];
        avatar_url?: string | null;
        staged_avatar_token?: string;
      } = { name, member_ids: selectedMembers };
      if (stagedToken) {
        bodyPayload.staged_avatar_token = stagedToken;
      } else {
        bodyPayload.avatar_url = groupAvatar;
      }
      const response = await fetch("/api/v1/conversations/groups", {
        method: "POST",
        headers: { "Content-Type": "application/json", "X-CSRF-Token": csrf },
        body: JSON.stringify(bodyPayload),
      });
      if (response.status === 401) {
        void refreshSession();
        throw new Error("Your session has expired. Sign in again.");
      }
      if (response.status === 403) throw new Error("This request could not be verified. Refresh and try again.");
      if (!response.ok) {
        const body = (await response.json().catch(() => null)) as { detail?: string } | null;
        throw new Error(body?.detail || "Unable to create this group. Try again.");
      }
      const group = await response.json() as { id: number };
      clearStagedGroupPhoto();
      router.push(`/chats/${group.id}`);
    } catch (cause) {
      setGroupError(cause instanceof Error ? cause.message : "Unable to create this group. Try again.");
    } finally {
      groupCreateInFlight.current = false;
      setGroupBusy(false);
    }
  }

  function toggleGroupMember(contact: Contact) {
    setSelectedMembers((current) => current.includes(contact.id)
      ? current.filter((id) => id !== contact.id)
      : [...current, contact.id]);
    setSelectedContacts((current) => {
      if (Object.hasOwn(current, contact.id)) {
        const next = { ...current };
        delete next[contact.id];
        return next;
      }
      return { ...current, [contact.id]: contact };
    });
  }

  if (groupMode && groupStep === "details") return (
    <>
      <header className="sidebar-header compose-sidebar-header">
        <button type="button" className="compose-back-button" onClick={() => setGroupStep("members")} aria-label="Back to member selection"><Icon name="back" /></button>
        <h1>New group</h1>
        <button type="button" className="compose-group-button" onClick={() => void createGroup()} disabled={groupBusy || !groupName.trim()}>{groupBusy ? "Creating…" : "Create"}</button>
      </header>
      <div className="group-create-details">
        <AvatarImage
          className="group-create-preview"
          src={stagedGroupFile?.previewUrl ?? groupAvatar ?? DEFAULT_GROUP_AVATAR}
          name={groupName || "Group"}
          size={72}
          isGroup
        />
        <label className="group-name-field">Group name<input value={groupName} maxLength={100} onChange={(event) => setGroupName(event.target.value)} autoFocus disabled={groupBusy} /></label>
        <p>{selectedMembers.length} selected member{selectedMembers.length === 1 ? "" : "s"}</p>
        <div className="group-create-selected-names">{selectedMembers.map((id) => selectedContacts[id]).filter((contact): contact is Contact => contact !== undefined).map((contact) => <span key={contact.id}>{displayName(contact)}</span>)}</div>
        <div className="group-avatar-header">
          <p>Group photo</p>
          {(stagedGroupFile || groupAvatar) && (
            <button
              type="button"
              className="settings-text-button"
              onClick={() => {
                clearStagedGroupPhoto();
                setGroupAvatar(null);
              }}
              disabled={groupBusy}
            >
              Restore default
            </button>
          )}
        </div>
        <AvatarUploadControls
          stagedPreviewUrl={stagedGroupFile?.previewUrl ?? null}
          stagedFilename={stagedGroupFile?.file.name ?? null}
          disabled={groupBusy}
          onFileSelected={handleGroupFileSelected}
          onCancelStaged={clearStagedGroupPhoto}
          uploadError={groupUploadError}
        />
        <p className="group-avatar-subhead">Or choose a group icon</p>
        <div className="group-avatar-grid" role="group" aria-label="Group avatar">
          {GROUP_AVATARS.map((avatar) => (
            <button
              type="button"
              key={avatar}
              aria-label={`Choose ${avatar.split("/").at(-1)}`}
              aria-pressed={!stagedGroupFile && groupAvatar === avatar}
              className={!stagedGroupFile && groupAvatar === avatar ? "is-selected" : ""}
              onClick={() => {
                clearStagedGroupPhoto();
                setGroupAvatar(avatar);
              }}
              disabled={groupBusy}
            >
              <Image src={avatar} alt="" width={48} height={48} />
            </button>
          ))}
        </div>
        {groupError && <p className="compose-status is-error" role="alert">{groupError}</p>}
      </div>
    </>
  );

  return (
    <>
      <header className="sidebar-header compose-sidebar-header">
        <button type="button" className="compose-back-button" onClick={onBack} aria-label="Back to chats"><Icon name="back" /></button>
        <h1>{groupMode ? "Add members" : "New message"}</h1>
        {groupMode ? <button type="button" className="compose-group-button" onClick={() => { clearStagedGroupPhoto(); setGroupMode(false); setGroupStep("members"); setSelectedMembers([]); setSelectedContacts({}); }}>Cancel</button> : <button type="button" className="compose-group-button" onClick={() => { clearStagedGroupPhoto(); setGroupMode(true); setGroupError(""); setGroupStep("members"); setSelectedMembers([]); setSelectedContacts({}); setGroupName(""); setGroupAvatar(null); }}>New group</button>}
      </header>
      <div className="compose-search-row">
        <label className="chat-search"><Icon name="search" /><input autoFocus type="search" value={search} onChange={(event) => { setSearch(event.target.value); setDiscovery(null); setDiscoveryStatus(""); }} placeholder="Search name or phone number" aria-label="Search contacts or enter an international number" /></label>
      </div>
      {groupMode && <div className="group-selection-footer">
        <span className="group-selected-chips">
          {selectedMembers.map((id) => {
            const contact = selectedContacts[id];
            return contact ? <button type="button" key={id} onClick={() => toggleGroupMember(contact)} aria-label={`Remove ${displayName(contact)}`}>{displayName(contact)} ×</button> : null;
          })}
          {selectedMembers.length === 0 && "Select members"}
        </span>
        <button type="button" className="compose-contact-action" disabled={selectedMembers.length === 0 || loading} onClick={() => { setGroupError(""); setGroupStep("details"); }}>Next</button>
      </div>}
      <div className="compose-contact-list" aria-live="polite">
        {!groupMode && hasInternationalNumberPrefix && <div className="compose-discovery-action"><button type="button" onClick={() => void discover()}>Find by phone number</button></div>}
        {!groupMode && discoveryStatus && <p className="compose-status" role="status">{discoveryStatus}</p>}
        {!groupMode && discovery && <ContactRow contact={discovery} action={savedIds.has(discovery.id) ?
          <button type="button" className="compose-contact-action" onClick={() => void startConversation(discovery)} disabled={busyContactId === discovery.id}>{busyContactId === discovery.id ? "Opening…" : "Message"}</button> :
          <button type="button" className="compose-contact-action" onClick={() => void addContact(discovery)} disabled={busyContactId === discovery.id}>{busyContactId === discovery.id ? "Adding…" : "Add"}</button>} />}
        {loading && <p className="compose-status" role="status">Loading contacts…</p>}
        {error && <p className="compose-status is-error" role="alert">{error}</p>}
        {!loading && !error && contacts.length === 0 && !discovery && <p className="compose-status">No saved contacts found.</p>}
        {!loading && contacts.map((contact) => <button type="button" className={`compose-contact-select${groupMode && selectedMembers.includes(contact.id) ? " is-selected" : ""}`} key={contact.id} aria-pressed={groupMode ? selectedMembers.includes(contact.id) : undefined} onClick={() => groupMode ? toggleGroupMember(contact) : void startConversation(contact)} disabled={busyContactId !== null}>
          <ContactRow contact={contact} action={groupMode ? <span className="compose-member-check" aria-hidden="true">{selectedMembers.includes(contact.id) ? "✓" : "＋"}</span> : busyContactId === contact.id ? <span className="compose-contact-opening">Opening…</span> : undefined} />
        </button>)}
      </div>
    </>
  );
}

export default function ConversationSidebar() {
  const pathname = usePathname();
  const { status, user } = useAuth();
  const {
    conversations,
    conversationsState: loadState,
    conversationsError: error,
    refreshConversations,
    markAllConversationsRead,
    prefetchConversation,
  } = useChatStore();
  const [search, setSearch] = useState("");
  const [unreadOnly, setUnreadOnly] = useState(false);
  const [composing, setComposing] = useState(false);
  const [moreOpen, setMoreOpen] = useState(false);
  const [readingAll, setReadingAll] = useState(false);
  const [readAllFeedback, setReadAllFeedback] = useState<{
    kind: "success" | "error";
    text: string;
  } | null>(null);
  const moreRef = useRef<HTMLDivElement>(null);
  const moreButtonRef = useRef<HTMLButtonElement>(null);
  const moreMenuRef = useRef<HTMLDivElement>(null);
  const readAllInFlight = useRef(false);
  const toastTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);

  useEffect(() => {
    return () => {
      if (toastTimerRef.current) clearTimeout(toastTimerRef.current);
    };
  }, []);

  const hasEligibleUnread = useMemo(
    () =>
      conversations.some(
        (item) =>
          item.unread_count > 0 &&
          item.message_request_status !== "blocked" &&
          !(
            item.type === "direct" &&
            item.message_request_status === "pending" &&
            item.message_request_direction === "incoming"
          ),
      ),
    [conversations],
  );

  const handleReadAll = useCallback(async () => {
    if (readAllInFlight.current || !hasEligibleUnread) return;
    setMoreOpen(false);
    readAllInFlight.current = true;
    setReadingAll(true);
    setReadAllFeedback(null);
    if (toastTimerRef.current) {
      clearTimeout(toastTimerRef.current);
      toastTimerRef.current = null;
    }
    try {
      const result = await markAllConversationsRead();
      const text =
        result.excluded_unread_count > 0
          ? "All chats marked as read. Pending message requests remain unread."
          : "All chats marked as read.";
      setReadAllFeedback({ kind: "success", text });
      toastTimerRef.current = setTimeout(() => {
        setReadAllFeedback(null);
      }, 4500);
    } catch (cause) {
      setReadAllFeedback({
        kind: "error",
        text:
          cause instanceof Error && cause.message
            ? cause.message
            : "Unable to mark chats as read. Try again.",
      });
    } finally {
      readAllInFlight.current = false;
      setReadingAll(false);
    }
  }, [hasEligibleUnread, markAllConversationsRead]);

  useEffect(() => {
    if (status !== "authenticated") return;
    const openCompose = () => setComposing(true);
    window.addEventListener("signal:open-compose", openCompose);
    return () => {
      window.removeEventListener("signal:open-compose", openCompose);
    };
  }, [status]);

  useEffect(() => {
    if (!moreOpen) return;
    const onPointerDown = (event: MouseEvent) => {
      if (moreRef.current && !moreRef.current.contains(event.target as Node)) {
        setMoreOpen(false);
      }
    };
    const onKeyDown = (event: KeyboardEvent) => {
      const items = Array.from(
        moreMenuRef.current?.querySelectorAll<HTMLButtonElement>('[role="menuitem"]:not(:disabled)') ?? [],
      );
      if (event.key === "Escape") {
        setMoreOpen(false);
        moreButtonRef.current?.focus();
      } else if (items.length > 0 && event.key === "ArrowDown") {
        event.preventDefault();
        const index = items.indexOf(document.activeElement as HTMLButtonElement);
        items[(index + 1) % items.length]?.focus();
      } else if (items.length > 0 && event.key === "ArrowUp") {
        event.preventDefault();
        const index = items.indexOf(document.activeElement as HTMLButtonElement);
        items[(index - 1 + items.length) % items.length]?.focus();
      } else if (items.length > 0 && event.key === "Home") {
        event.preventDefault();
        items[0]?.focus();
      } else if (items.length > 0 && event.key === "End") {
        event.preventDefault();
        items[items.length - 1]?.focus();
      }
    };
    window.addEventListener("mousedown", onPointerDown);
    window.addEventListener("keydown", onKeyDown);
    return () => {
      window.removeEventListener("mousedown", onPointerDown);
      window.removeEventListener("keydown", onKeyDown);
    };
  }, [moreOpen]);

  const visibleConversations = useMemo(() => conversations.filter((conversation) => {
    if (unreadOnly && conversation.unread_count === 0) return false;
    const term = search.trim().toLocaleLowerCase();
    if (!term) return true;
    return conversation.display_name.toLocaleLowerCase().includes(term) ||
      (conversation.latest_message ?? "").toLocaleLowerCase().includes(term) ||
      conversation.participants.some((participant) => participant.phone_number.includes(term));
  }), [conversations, search, unreadOnly]);

  if (composing) return <aside className="conversation-sidebar is-composing" aria-label="New message">
    <ContactPicker onBack={() => setComposing(false)} />
  </aside>;

  return (
    <aside className="conversation-sidebar" aria-label="Conversations">
      <header className="sidebar-header">
        <h1>Chats</h1>
        <div className="sidebar-actions">
          <button type="button" aria-label="New message" title="New message" onClick={() => setComposing(true)}><svg aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round"><path d="M12 20h9"/><path d="M16.5 3.5a2.1 2.1 0 0 1 3 3L8 18l-4 1 1-4Z"/></svg></button>
          <div className="sidebar-more-root" ref={moreRef}>
            <button
              ref={moreButtonRef}
              type="button"
              aria-label="More chat options"
              title="More chat options"
              aria-haspopup="menu"
              aria-expanded={moreOpen}
              onClick={() => setMoreOpen((value) => !value)}
            >
              <span aria-hidden="true">•••</span>
            </button>
            {moreOpen && (
              <div ref={moreMenuRef} className="sidebar-dropdown" role="menu" aria-label="Chat options">
                <button
                  type="button"
                  role="menuitem"
                  onClick={() => {
                    setMoreOpen(false);
                    setComposing(true);
                  }}
                >
                  New message
                </button>
                <button
                  type="button"
                  role="menuitem"
                  onClick={() => {
                    setMoreOpen(false);
                    setUnreadOnly((value) => !value);
                  }}
                >
                  {unreadOnly ? "Show all chats" : "Unread chats"}
                </button>
                <button
                  type="button"
                  role="menuitem"
                  disabled={readingAll || !hasEligibleUnread}
                  onClick={() => void handleReadAll()}
                >
                  Read All
                </button>
                <button
                  type="button"
                  role="menuitem"
                  onClick={() => {
                    setMoreOpen(false);
                    void refreshConversations();
                  }}
                >
                  Refresh chats
                </button>
                <button
                  type="button"
                  role="menuitem"
                  onClick={() => {
                    setMoreOpen(false);
                    window.dispatchEvent(
                      new CustomEvent("signal:open-settings", { detail: { category: "profile" } }),
                    );
                  }}
                >
                  Settings
                </button>
              </div>
            )}
          </div>
        </div>
      </header>
      <div className="chat-search-row">
        <label className="chat-search"><Icon name="search" /><input type="search" placeholder="Search" aria-label="Search conversations" value={search} onChange={(event) => setSearch(event.target.value)} /></label>
        <button type="button" className={`filter-button${unreadOnly ? " is-active" : ""}`} aria-label={unreadOnly ? "Show all conversations" : "Show unread conversations"} title="Unread filter" aria-pressed={unreadOnly} onClick={() => setUnreadOnly((value) => !value)}><svg aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round"><path d="M4 7h16M7 12h10m-7 5h4" /></svg></button>
      </div>
      {readAllFeedback && (
        <div
          className={`conversation-status-banner sidebar-status-banner${readAllFeedback.kind === "error" ? " is-error" : ""}`}
          role={readAllFeedback.kind === "error" ? "alert" : "status"}
        >
          <span>{readAllFeedback.text}</span>
          <button
            type="button"
            onClick={() => setReadAllFeedback(null)}
            aria-label="Dismiss notification"
          >
            ×
          </button>
        </div>
      )}
      <div className="conversation-list" role="list" aria-label="Conversation list" aria-live="polite">
        {loadState === "loading" && <div className="conversation-empty" role="status"><strong>Loading chats…</strong></div>}
        {loadState === "error" && <div className="conversation-empty" role="alert"><strong>{error}</strong><button type="button" className="sidebar-retry" onClick={() => void refreshConversations({ forceLoading: true })}>Try again</button></div>}
        {loadState === "ready" && conversations.length === 0 && <div className="conversation-empty" role="status"><strong>No chats</strong><span>Recent chats will appear here.</span></div>}
        {loadState === "ready" && conversations.length > 0 && visibleConversations.length === 0 && <div className="conversation-empty" role="status"><strong>{unreadOnly && !search.trim() ? "No unread chats" : "No matching chats"}</strong>{!(unreadOnly && !search.trim()) && <span>Try another search.</span>}</div>}
        {loadState === "ready" && visibleConversations.map((item) => {
          const row: ConversationRowData = {
            id: String(item.id),
            name: item.display_name,
            avatarUrl: item.type === "group" ? item.avatar_url ?? DEFAULT_GROUP_AVATAR : item.avatar_url,
            isGroup: item.type === "group",
            latestMessage: item.latest_message,
            previewPrefix: item.latest_message_sender_id === user?.id ? "You: " : item.type === "group"
              ? `${item.participants.find((participant) => participant.id === item.latest_message_sender_id)?.display_name || item.participants.find((participant) => participant.id === item.latest_message_sender_id)?.phone_number || ""}: `
              : "",
            timestamp: formatTimestamp(item.latest_activity_at),
            unreadCount: item.unread_count,
            selected: pathname === `/chats/${item.id}`,
          };
          return <div role="listitem" key={item.id}><ConversationRow conversation={row} onPrefetch={() => prefetchConversation(String(item.id))} /></div>;
        })}
      </div>
      <div className="sidebar-footer"><span>Calls, Stories and linked devices</span><b>Coming Soon</b></div>
    </aside>
  );
}
