"use client";

import Image from "next/image";
import { useEffect, useId, useMemo, useRef, useState, type ReactNode } from "react";
import { useAuth } from "@/auth/auth-provider";
import AvatarImage from "../avatar-image";
import AvatarUploadControls from "../avatar-upload-controls";
import { uploadExistingGroupAvatarFile, validateSelectedAvatarFile } from "../avatar-upload";
import { DEFAULT_GROUP_AVATAR, GROUP_AVATARS } from "../avatars";
import type { ChatConversation } from "./conversation-types";

type DialogFrameProps = {
  open: boolean;
  onClose: () => void;
  labelledBy: string;
  describedBy?: string;
  children: ReactNode;
  panelClass?: string;
};

export function DialogFrame({ open, onClose, labelledBy, describedBy, children, panelClass = "" }: DialogFrameProps) {
  const dialogRef = useRef<HTMLDivElement>(null);
  const closeRef = useRef(onClose);

  useEffect(() => {
    closeRef.current = onClose;
  }, [onClose]);

  useEffect(() => {
    if (!open) return;
    const previouslyFocused = document.activeElement instanceof HTMLElement ? document.activeElement : null;
    const dialog = dialogRef.current;
    const first = dialog?.querySelector<HTMLElement>("[data-dialog-initial-focus], button, [href], input, [tabindex]:not([tabindex='-1'])");
    first?.focus();

    function onKeyDown(event: KeyboardEvent) {
      if (event.key === "Escape") {
        event.preventDefault();
        closeRef.current();
        return;
      }
      if (event.key !== "Tab" || !dialog) return;
      const focusable = Array.from(dialog.querySelectorAll<HTMLElement>("button:not(:disabled), [href], input:not(:disabled), [tabindex]:not([tabindex='-1'])"));
      if (focusable.length === 0) {
        event.preventDefault();
        dialog.focus();
        return;
      }
      const firstItem = focusable[0];
      const lastItem = focusable[focusable.length - 1];
      if (event.shiftKey && document.activeElement === firstItem) {
        event.preventDefault();
        lastItem.focus();
      } else if (!event.shiftKey && document.activeElement === lastItem) {
        event.preventDefault();
        firstItem.focus();
      }
    }
    document.addEventListener("keydown", onKeyDown);
    return () => {
      document.removeEventListener("keydown", onKeyDown);
      previouslyFocused?.focus();
    };
  }, [open]);

  if (!open) return null;
  return (
    <div className="conversation-dialog-backdrop" onMouseDown={(event) => { if (event.target === event.currentTarget) onClose(); }}>
      <div ref={dialogRef} className={`conversation-dialog ${panelClass}`} role="dialog" aria-modal="true" aria-labelledby={labelledBy} aria-describedby={describedBy} tabIndex={-1}>
        {children}
      </div>
    </div>
  );
}

function Avatar({ name, avatarUrl, size = 72 }: { name: string; avatarUrl: string | null; size?: number }) {
  return <span className="conversation-info-avatar" style={{ width: size, height: size }}>
    <AvatarImage src={avatarUrl} name={name} size={size} />
  </span>;
}

function GroupAvatar({ name, avatarUrl, size = 72 }: { name: string; avatarUrl: string | null; size?: number }) {
  return <span className="conversation-info-avatar" style={{ width: size, height: size }}>
    <AvatarImage src={avatarUrl || DEFAULT_GROUP_AVATAR} name={name} size={size} isGroup />
    <span className="sr-only">{name}</span>
  </span>;
}

type GroupContact = { id: number; display_name: string | null; phone_number: string; avatar_url: string | null };

export function ConversationInfoPanel({ conversation, open, onClose, currentUserId, onChanged, onLeave }: {
  conversation: ChatConversation;
  open: boolean;
  onClose: () => void;
  currentUserId?: number;
  onChanged?: () => void;
  onLeave?: () => void;
}) {
  const titleId = useId();
  const { getCsrfToken, refreshSession } = useAuth();
  const [contacts, setContacts] = useState<GroupContact[]>([]);
  const [contactSearch, setContactSearch] = useState("");
  const [selectedContactIds, setSelectedContactIds] = useState<number[]>([]);
  const [groupName, setGroupName] = useState(conversation.name);
  const [groupAvatar, setGroupAvatar] = useState(conversation.avatarUrl);
  const [stagedGroupFile, setStagedGroupFile] = useState<{
    file: File;
    contentType: string;
    previewUrl: string;
  } | null>(null);
  const [groupUploadError, setGroupUploadError] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [removeId, setRemoveId] = useState<number | null>(null);
  const [confirmLeave, setConfirmLeave] = useState(false);
  const [confirmUnblock, setConfirmUnblock] = useState(false);
  const previewUrlRef = useRef<string | null>(null);
  const saveInFlight = useRef(false);

  useEffect(() => {
    return () => {
      if (previewUrlRef.current) {
        URL.revokeObjectURL(previewUrlRef.current);
        previewUrlRef.current = null;
      }
    };
  }, []);

  function clearStagedGroupPhoto() {
    if (previewUrlRef.current) {
      URL.revokeObjectURL(previewUrlRef.current);
      previewUrlRef.current = null;
    }
    setStagedGroupFile(null);
    setGroupUploadError("");
  }

  function handlePanelClose() {
    clearStagedGroupPhoto();
    setGroupName(conversation.name);
    setGroupAvatar(conversation.avatarUrl);
    setError("");
    onClose();
  }

  async function handleGroupFileSelected(file: File) {
    setGroupUploadError("");
    setError("");
    const result = await validateSelectedAvatarFile(file);
    if (!result.ok) {
      setGroupUploadError(result.error);
      return;
    }
    if (previewUrlRef.current) {
      URL.revokeObjectURL(previewUrlRef.current);
    }
    previewUrlRef.current = result.previewUrl;
    setStagedGroupFile({
      file,
      contentType: result.contentType,
      previewUrl: result.previewUrl,
    });
  }
  const isAdmin = conversation.currentUserRole === "admin";
  const currentIds = useMemo(() => new Set(conversation.members?.map((member) => Number(member.id)) ?? []), [conversation.members]);
  const availableContacts = useMemo(() => {
    const term = contactSearch.trim().toLocaleLowerCase();
    return contacts.filter((contact) => !currentIds.has(contact.id) &&
      (!term || `${contact.display_name ?? ""} ${contact.phone_number}`.toLocaleLowerCase().includes(term)));
  }, [contactSearch, contacts, currentIds]);

  useEffect(() => {
    if (!open || !conversation.isGroup || !isAdmin) return;
    let active = true;
    void fetch("/api/v1/contacts", { cache: "no-store" }).then(async (response) => {
      if (!response.ok) throw new Error("Contacts are unavailable.");
      const data: unknown = await response.json();
      if (active && Array.isArray(data)) setContacts(data as GroupContact[]);
    }).catch(() => { if (active) setError("Contacts are unavailable. Try again."); });
    return () => { active = false; };
  }, [conversation.isGroup, isAdmin, open]);

  async function updateGroup(path: string, method: "PATCH" | "POST" | "DELETE", body?: unknown) {
    setBusy(true);
    setError("");
    try {
      const csrf = await getCsrfToken();
      const response = await fetch(path, {
        method,
        headers: { "Content-Type": "application/json", "X-CSRF-Token": csrf },
        body: body === undefined ? undefined : JSON.stringify(body),
      });
      if (response.status === 401) {
        void refreshSession();
        throw new Error("Your session has expired. Sign in again.");
      }
      if (response.status === 403) throw new Error("Only group admins can make this change.");
      if (response.status === 409) {
        const responseBody = await response.json() as { detail?: string };
        throw new Error(responseBody.detail || "This group cannot be changed that way.");
      }
      if (!response.ok) throw new Error("Unable to update the group. Try again.");
      onChanged?.();
      window.dispatchEvent(new Event("signal:conversations-refresh"));
      return true;
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Unable to update the group. Try again.");
      return false;
    } finally {
      setBusy(false);
    }
  }

  async function saveGroupInfo() {
    if (saveInFlight.current || busy) return;
    const trimmedName = groupName.trim();
    if (!trimmedName) return;
    if (stagedGroupFile) {
      saveInFlight.current = true;
      setBusy(true);
      setError("");
      setGroupUploadError("");
      try {
        await uploadExistingGroupAvatarFile({
          conversationId: conversation.id,
          file: stagedGroupFile.file,
          contentType: stagedGroupFile.contentType,
          name: trimmedName !== conversation.name ? trimmedName : undefined,
          getCsrfToken,
          refreshSession,
        });
        clearStagedGroupPhoto();
        onChanged?.();
        window.dispatchEvent(new Event("signal:conversations-refresh"));
      } catch (cause) {
        setError(cause instanceof Error ? cause.message : "Unable to update the group. Try again.");
      } finally {
        saveInFlight.current = false;
        setBusy(false);
      }
      return;
    }
    const body: { name?: string; avatar_url?: string | null } = {};
    if (trimmedName !== conversation.name) body.name = trimmedName;
    if (groupAvatar !== conversation.avatarUrl) body.avatar_url = groupAvatar;
    if (Object.keys(body).length === 0) return;
    await updateGroup(`/api/v1/conversations/${conversation.id}`, "PATCH", body);
  }

  async function addMembers() {
    if (!selectedContactIds.length) return;
    const done = await updateGroup(`/api/v1/conversations/${conversation.id}/members`, "POST", { member_ids: selectedContactIds });
    if (done) setSelectedContactIds([]);
  }

  async function removeMember() {
    if (removeId === null) return;
    const done = await updateGroup(`/api/v1/conversations/${conversation.id}/members/${removeId}`, "DELETE");
    if (done) setRemoveId(null);
  }

  async function leaveGroup() {
    const done = await updateGroup(`/api/v1/conversations/${conversation.id}/leave`, "POST", {});
    if (done) { setConfirmLeave(false); onClose(); onLeave?.(); }
  }

  async function unblockDirect() {
    setBusy(true);
    setError("");
    try {
      const csrf = await getCsrfToken();
      const response = await fetch(`/api/v1/conversations/${conversation.id}/unblock`, {
        method: "POST",
        headers: { "X-CSRF-Token": csrf },
      });
      if (response.status === 401) {
        void refreshSession();
        throw new Error("Your session has expired. Sign in again.");
      }
      if (!response.ok) {
        const body = await response.json().catch(() => null) as { detail?: string } | null;
        throw new Error(body?.detail || "Unable to unblock this conversation.");
      }
      setConfirmUnblock(false);
      onChanged?.();
      window.dispatchEvent(new CustomEvent("signal:conversation-updated", { detail: { conversation_id: Number(conversation.id) } }));
      window.dispatchEvent(new Event("signal:conversations-refresh"));
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Unable to unblock this conversation.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <>
    <DialogFrame open={open} onClose={handlePanelClose} labelledBy={titleId} panelClass="conversation-info-panel">
      <div className="dialog-title-row">
        <h2 id={titleId}>Conversation info</h2>
        <button type="button" className="dialog-icon-button" aria-label="Close conversation information" onClick={handlePanelClose} data-dialog-initial-focus>×</button>
      </div>
      <div className="conversation-info-profile">
        {conversation.isGroup ? <GroupAvatar name={conversation.name} avatarUrl={stagedGroupFile?.previewUrl ?? groupAvatar} size={80} /> : <Avatar name={conversation.name} avatarUrl={conversation.avatarUrl} size={80} />}
        <h3>{conversation.name}</h3>
        {conversation.statusText && <p>{conversation.statusText}</p>}
        {conversation.phoneNumber && <p>{conversation.phoneNumber}</p>}
      </div>
      {conversation.isGroup && conversation.members && conversation.members.length > 0 && (
        <section className="conversation-info-section" aria-labelledby={`${titleId}-members`}>
          <h3 id={`${titleId}-members`}>Members · {conversation.members.length}</h3>
        <ul>{conversation.members.map((member) => <li key={member.id}><Avatar name={member.name} avatarUrl={member.avatarUrl ?? null} size={36} /><span className="group-member-name">{member.name}<small>{member.role === "admin" ? "Admin" : "Member"}{Number(member.id) === currentUserId ? " · You" : ""}</small></span>{isAdmin && Number(member.id) !== currentUserId && <button type="button" className="group-member-remove" onClick={() => setRemoveId(Number(member.id))} disabled={busy}>Remove</button>}</li>)}</ul>
        </section>
      )}
      {!conversation.isGroup && (
        <section className="conversation-info-section" aria-labelledby={`${titleId}-safety`}>
          <h3 id={`${titleId}-safety`}>Privacy &amp; encryption</h3>
          <p className="conversation-safety-note">
            Messages are sent over this web client and persisted on the server. End-to-end Signal Protocol encryption and safety number verification are simulated placeholders and are not active.
          </p>
          {conversation.messageRequestStatus === "blocked" && (
            <div className="conversation-block-controls">
              <p className="conversation-safety-note">
                {conversation.messageRequestBlockedByMe
                  ? "You blocked this conversation."
                  : "This conversation is blocked by the other participant."}
              </p>
              {conversation.messageRequestBlockedByMe && (
                <button
                  type="button"
                  className="settings-secondary-button"
                  onClick={() => setConfirmUnblock(true)}
                  disabled={busy}
                >
                  {busy ? "Unblocking…" : "Unblock"}
                </button>
              )}
            </div>
          )}
        </section>
      )}
      {conversation.isGroup && isAdmin && <section className="conversation-info-section group-admin-controls">
        <h3>Group settings</h3>
        <label>Group name<input value={groupName} maxLength={100} onChange={(event) => setGroupName(event.target.value)} disabled={busy} /></label>
        <div className="group-avatar-header">
          <span>Group photo</span>
          {(stagedGroupFile || groupAvatar) && (
            <button
              type="button"
              className="settings-text-button"
              onClick={() => {
                clearStagedGroupPhoto();
                setGroupAvatar(null);
              }}
              disabled={busy}
            >
              Restore default
            </button>
          )}
        </div>
        <AvatarUploadControls
          stagedPreviewUrl={stagedGroupFile?.previewUrl ?? null}
          stagedFilename={stagedGroupFile?.file.name ?? null}
          disabled={busy}
          onFileSelected={handleGroupFileSelected}
          onCancelStaged={clearStagedGroupPhoto}
          uploadError={groupUploadError}
        />
        <div className="group-avatar-grid" role="group" aria-label="Group avatar">
          {GROUP_AVATARS.map((avatar) => (
            <button
              type="button"
              key={avatar}
              aria-label={`Choose avatar ${avatar.slice(-6, -4)}`}
              aria-pressed={!stagedGroupFile && groupAvatar === avatar}
              className={!stagedGroupFile && groupAvatar === avatar ? "is-selected" : ""}
              onClick={() => {
                clearStagedGroupPhoto();
                setGroupAvatar(avatar);
              }}
              disabled={busy}
            >
              <Image src={avatar} alt="" width={38} height={38} />
            </button>
          ))}
        </div>
        <button
          type="button"
          className="group-action-button"
          onClick={() => void saveGroupInfo()}
          disabled={
            busy ||
            !groupName.trim() ||
            (!stagedGroupFile &&
              groupName.trim() === conversation.name &&
              groupAvatar === conversation.avatarUrl)
          }
        >
          {busy ? "Saving…" : "Save group info"}
        </button>
        <h3>Add saved contacts</h3>
        <input className="group-contact-search" type="search" value={contactSearch} onChange={(event) => setContactSearch(event.target.value)} placeholder="Search contacts" aria-label="Search saved contacts to add" />
        <ul className="group-add-contacts">{availableContacts.map((contact) => <li key={contact.id}><label><input type="checkbox" checked={selectedContactIds.includes(contact.id)} onChange={() => setSelectedContactIds((selected) => selected.includes(contact.id) ? selected.filter((id) => id !== contact.id) : [...selected, contact.id])} />{contact.display_name || contact.phone_number}</label></li>)}{availableContacts.length === 0 && <li className="group-no-contacts">No matching contacts</li>}</ul>
        <button type="button" className="group-action-button" onClick={() => void addMembers()} disabled={busy || selectedContactIds.length === 0}>Add selected members</button>
      </section>}
      {error && <p className="group-management-error" role="alert">{error}</p>}
      {conversation.isGroup && <section className="conversation-info-section"><button type="button" className="group-leave-button" onClick={() => setConfirmLeave(true)} disabled={busy}>Leave group</button></section>}
    </DialogFrame>
    <ConfirmationDialog open={removeId !== null} title="Remove this member?" description="They will no longer see new group messages or group updates." confirmLabel={busy ? "Removing…" : "Remove"} onCancel={() => setRemoveId(null)} onConfirm={() => void removeMember()} />
    <ConfirmationDialog open={confirmLeave} title="Leave this group?" description="You will no longer receive messages from this group." confirmLabel={busy ? "Leaving…" : "Leave group"} onCancel={() => setConfirmLeave(false)} onConfirm={() => void leaveGroup()} />
    <ConfirmationDialog
      open={confirmUnblock}
      title={`Unblock ${conversation.name}?`}
      description="Messages will be allowed again only if this conversation was already accepted; pending requests will remain pending until accepted."
      confirmLabel={busy ? "Unblocking…" : "Unblock"}
      onCancel={() => setConfirmUnblock(false)}
      onConfirm={() => void unblockDirect()}
    />
    </>
  );
}

export function ConfirmationDialog({ open, title, description, confirmLabel = "Confirm", busy = false, onConfirm, onCancel }: {
  open: boolean;
  title: string;
  description: string;
  confirmLabel?: string;
  busy?: boolean;
  onConfirm: () => void;
  onCancel: () => void;
}) {
  const titleId = useId();
  const descriptionId = useId();
  return (
    <DialogFrame open={open} onClose={busy ? () => {} : onCancel} labelledBy={titleId} describedBy={descriptionId} panelClass="confirmation-dialog">
      <h2 id={titleId}>{title}</h2>
      <p id={descriptionId}>{description}</p>
      <div className="dialog-actions">
        <button type="button" className="dialog-secondary" onClick={onCancel} disabled={busy} data-dialog-initial-focus>Cancel</button>
        <button type="button" className="dialog-danger" onClick={onConfirm} disabled={busy}>{confirmLabel}</button>
      </div>
    </DialogFrame>
  );
}

export function ComingSoonDialog({ feature, open, onClose }: { feature: string; open: boolean; onClose: () => void }) {
  const titleId = useId();
  return (
    <DialogFrame open={open} onClose={onClose} labelledBy={titleId} panelClass="confirmation-dialog">
      <h2 id={titleId}>{feature} coming soon</h2>
      <div className="dialog-actions">
        <button type="button" className="dialog-primary" onClick={onClose} data-dialog-initial-focus>OK</button>
      </div>
    </DialogFrame>
  );
}
