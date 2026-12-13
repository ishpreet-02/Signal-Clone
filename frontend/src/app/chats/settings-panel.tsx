"use client";

import { useEffect, useId, useRef, useState, type FormEvent, type ReactNode } from "react";
import { useAuth } from "@/auth/auth-provider";
import { useTheme, type ThemePreference } from "@/theme/theme-provider";
import AvatarImage from "../avatar-image";
import AvatarUploadControls from "../avatar-upload-controls";
import { uploadCustomAvatarFile, validateSelectedAvatarFile } from "../avatar-upload";
import { isCustomUserAvatarUrl, resolveUserAvatarUrl, USER_AVATARS } from "../avatars";
import { useChatStore } from "./chat-store-provider";
import { ComingSoonDialog, ConfirmationDialog, DialogFrame } from "./conversation-dialogs";

export type SettingsCategory =
  | "profile"
  | "account"
  | "privacy"
  | "notifications"
  | "appearance"
  | "linked-devices"
  | "about";

type BlockedConversation = {
  id: number;
  display_name: string;
  message_request_status: string | null;
  message_request_blocked_by_me: boolean;
};

const AVATARS = USER_AVATARS;

const CATEGORIES: Array<{ id: SettingsCategory; label: string }> = [
  { id: "profile", label: "Profile" },
  { id: "account", label: "Account" },
  { id: "privacy", label: "Privacy" },
  { id: "notifications", label: "Notifications" },
  { id: "appearance", label: "Appearance" },
  { id: "linked-devices", label: "Linked Devices" },
  { id: "about", label: "About" },
];

function CategoryIcon({ category }: { category: SettingsCategory }) {
  const icons: Record<SettingsCategory, ReactNode> = {
    profile: <><circle cx="12" cy="8" r="4" /><path d="M5 20a7 7 0 0 1 14 0" /></>,
    account: <><rect x="5" y="3" width="14" height="18" rx="2" /><path d="M10 17h4" /></>,
    privacy: <><path d="M12 3 5 6v6c0 4.5 3 7.8 7 9 4-1.2 7-4.5 7-9V6l-7-3Z" /></>,
    notifications: <><path d="M18 8a6 6 0 0 0-12 0c0 7-3 8-3 8h18s-3-1-3-8" /><path d="M10.3 20a2 2 0 0 0 3.4 0" /></>,
    appearance: <><circle cx="12" cy="12" r="4" /><path d="M12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4" /></>,
    "linked-devices": <><rect x="7" y="2" width="10" height="20" rx="2" /><path d="M11 18h2" /></>,
    about: <><circle cx="12" cy="12" r="9" /><path d="M12 16v-4M12 8h.01" /></>,
  };
  return (
    <svg aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round">
      {icons[category]}
    </svg>
  );
}

function ProfileSection() {
  const { user, getCsrfToken, refreshSession } = useAuth();
  const [editing, setEditing] = useState(false);
  const storedAvatar = resolveUserAvatarUrl(user?.avatar_url);
  const [name, setName] = useState(user?.display_name ?? "");
  const [avatarUrl, setAvatarUrl] = useState<string | null>(storedAvatar);
  const [stagedFile, setStagedFile] = useState<{
    file: File;
    contentType: string;
    previewUrl: string;
  } | null>(null);
  const [uploadError, setUploadError] = useState("");
  const [error, setError] = useState("");
  const [feedback, setFeedback] = useState("");
  const [saving, setSaving] = useState(false);
  const pending = useRef(false);
  const previewUrlRef = useRef<string | null>(null);

  useEffect(() => {
    return () => {
      if (previewUrlRef.current) {
        URL.revokeObjectURL(previewUrlRef.current);
        previewUrlRef.current = null;
      }
    };
  }, []);

  function clearStagedPhoto() {
    if (previewUrlRef.current) {
      URL.revokeObjectURL(previewUrlRef.current);
      previewUrlRef.current = null;
    }
    setStagedFile(null);
    setUploadError("");
  }

  async function handleFileSelected(file: File) {
    setUploadError("");
    setError("");
    const result = await validateSelectedAvatarFile(file);
    if (!result.ok) {
      setUploadError(result.error);
      return;
    }
    if (previewUrlRef.current) {
      URL.revokeObjectURL(previewUrlRef.current);
    }
    previewUrlRef.current = result.previewUrl;
    setStagedFile({
      file,
      contentType: result.contentType,
      previewUrl: result.previewUrl,
    });
  }

  const currentName = user?.display_name?.trim() || user?.phone_number || "Account";
  const unchanged =
    !stagedFile &&
    name.trim() === (user?.display_name ?? "").trim() &&
    avatarUrl === storedAvatar;

  function startEditing() {
    clearStagedPhoto();
    setName(user?.display_name ?? "");
    setAvatarUrl(
      storedAvatar && (AVATARS.includes(storedAvatar) || isCustomUserAvatarUrl(storedAvatar))
        ? storedAvatar
        : null,
    );
    setError("");
    setFeedback("");
    setEditing(true);
  }

  function cancelEditing() {
    clearStagedPhoto();
    setName(user?.display_name ?? "");
    setAvatarUrl(storedAvatar);
    setError("");
    setEditing(false);
  }

  async function saveProfile(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (pending.current) return;
    const trimmed = name.trim();
    if (!trimmed || Array.from(trimmed).length > 100) {
      setError("Display name must contain 1 to 100 characters.");
      return;
    }
    pending.current = true;
    setSaving(true);
    setError("");
    setUploadError("");
    setFeedback("");
    try {
      if (stagedFile) {
        await uploadCustomAvatarFile({
          file: stagedFile.file,
          contentType: stagedFile.contentType,
          displayName: trimmed,
          getCsrfToken,
          refreshSession,
        });
      } else {
        const csrf = await getCsrfToken();
        const response = await fetch("/api/v1/users/me", {
          method: "PATCH",
          headers: { "Content-Type": "application/json", "X-CSRF-Token": csrf },
          body: JSON.stringify({ display_name: trimmed, avatar_url: avatarUrl }),
        });
        if (response.status === 401) {
          void refreshSession();
          setError("Your session has expired. Please sign in again.");
          return;
        }
        if (response.status === 403) {
          setError("This request could not be verified. Refresh and try again.");
          return;
        }
        if (!response.ok) {
          setError(
            response.status === 422
              ? "Display name must contain 1 to 100 characters."
              : "Unable to save your profile. Please try again.",
          );
          return;
        }
      }
      clearStagedPhoto();
      await refreshSession();
      window.dispatchEvent(new Event("signal:conversations-refresh"));
      window.dispatchEvent(new Event("signal:profile-updated"));
      setEditing(false);
      setFeedback("Profile updated.");
    } catch (cause) {
      setError(
        cause instanceof Error && cause.message
          ? cause.message
          : "Unable to save your profile. Check your connection and try again.",
      );
    } finally {
      pending.current = false;
      setSaving(false);
    }
  }

  const displayedAvatar = editing ? (stagedFile?.previewUrl ?? avatarUrl) : user?.avatar_url;

  return (
    <div className="settings-section-stack">
      <div className="settings-profile-card">
        <span className="settings-profile-avatar">
          <AvatarImage src={displayedAvatar} name={currentName} size={68} />
        </span>
        <div className="settings-profile-summary">
          <h3>{currentName}</h3>
          <p>{user?.phone_number}</p>
        </div>
        {!editing && (
          <button type="button" className="settings-secondary-button" onClick={startEditing}>
            Edit profile
          </button>
        )}
      </div>

      {feedback && <p className="settings-feedback is-success" role="status">{feedback}</p>}

      {editing ? (
        <form className="settings-card settings-profile-form" onSubmit={saveProfile} noValidate>
          <label className="settings-field">
            <span>Display name</span>
            <input
              type="text"
              maxLength={100}
              value={name}
              onChange={(event) => {
                setName(event.target.value);
                setError("");
              }}
              aria-invalid={!!error}
              aria-describedby={error ? "settings-profile-error" : undefined}
              disabled={saving}
            />
          </label>

          <div className="settings-avatar-block">
            <div className="settings-avatar-header">
              <span>Avatar</span>
              {(stagedFile || avatarUrl) && (
                <button
                  type="button"
                  className="settings-text-button"
                  onClick={() => {
                    clearStagedPhoto();
                    setAvatarUrl(null);
                  }}
                  disabled={saving}
                >
                  Remove avatar
                </button>
              )}
            </div>
            <AvatarUploadControls
              stagedPreviewUrl={stagedFile?.previewUrl ?? null}
              stagedFilename={stagedFile?.file.name ?? null}
              disabled={saving}
              onFileSelected={handleFileSelected}
              onCancelStaged={clearStagedPhoto}
              uploadError={uploadError}
            />
            <div className="settings-avatar-grid" role="group" aria-label="Choose profile avatar">
              {AVATARS.map((path, index) => (
                <button
                  type="button"
                  key={path}
                  aria-label={`Avatar ${index + 1}`}
                  aria-pressed={!stagedFile && avatarUrl === path}
                  className={!stagedFile && avatarUrl === path ? "is-selected" : ""}
                  onClick={() => {
                    clearStagedPhoto();
                    setAvatarUrl(path);
                  }}
                  disabled={saving}
                >
                  <AvatarImage src={path} name={`Avatar ${index + 1}`} size={44} />
                </button>
              ))}
            </div>
          </div>

          {error && <p id="settings-profile-error" className="settings-feedback is-error" role="alert">{error}</p>}

          <div className="settings-form-actions">
            <button type="button" className="settings-secondary-button" onClick={cancelEditing} disabled={saving}>
              Cancel
            </button>
            <button type="submit" className="settings-primary-button" disabled={saving || unchanged || !name.trim()}>
              {saving ? "Saving…" : "Save"}
            </button>
          </div>
        </form>
      ) : (
        <div className="settings-card">
          <div className="settings-row">
            <div>
              <strong>Display name</strong>
              <span>{user?.display_name || "Not set"}</span>
            </div>
          </div>
          <div className="settings-row">
            <div>
              <strong>Registered phone number</strong>
              <span>{user?.phone_number}</span>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}

function AccountSection() {
  const { user, logout, getCsrfToken, clearAuthenticatedState, refreshSession } = useAuth();
  const [confirmLogout, setConfirmLogout] = useState(false);
  const [loggingOut, setLoggingOut] = useState(false);
  const [logoutError, setLogoutError] = useState("");
  const [comingSoon, setComingSoon] = useState("");
  const [deleteOpen, setDeleteOpen] = useState(false);
  const [challengeId, setChallengeId] = useState<string | null>(null);
  const [challengeBusy, setChallengeBusy] = useState(false);
  const [confirmationText, setConfirmationText] = useState("");
  const [otpCode, setOtpCode] = useState("");
  const [deleteBusy, setDeleteBusy] = useState(false);
  const [deleteError, setDeleteError] = useState("");
  const deleteInFlight = useRef(false);
  const deleteTitleId = useId();

  async function requestDeleteChallenge() {
    setChallengeBusy(true);
    setDeleteError("");
    try {
      const csrf = await getCsrfToken();
      const response = await fetch("/api/v1/users/me/delete-challenge", {
        method: "POST",
        headers: { "X-CSRF-Token": csrf },
      });
      if (response.status === 401) {
        void refreshSession();
        throw new Error("Your session has expired. Please sign in again.");
      }
      if (!response.ok) {
        const body = (await response.json().catch(() => null)) as { detail?: string } | null;
        throw new Error(body?.detail || "Unable to issue a verification challenge.");
      }
      const data = (await response.json()) as { challenge_id?: string };
      if (!data.challenge_id) {
        throw new Error("Unable to issue a verification challenge.");
      }
      setChallengeId(data.challenge_id);
    } catch (cause) {
      setChallengeId(null);
      setDeleteError(
        cause instanceof Error ? cause.message : "Unable to issue a verification challenge.",
      );
    } finally {
      setChallengeBusy(false);
    }
  }

  function openDeleteDialog() {
    setConfirmationText("");
    setOtpCode("");
    setDeleteError("");
    setChallengeId(null);
    setDeleteOpen(true);
    void requestDeleteChallenge();
  }

  async function submitDeleteAccount(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (deleteInFlight.current) return;
    if (confirmationText.trim() !== "DELETE") {
      setDeleteError('Type DELETE in uppercase to confirm account deletion.');
      return;
    }
    if (!/^\d{6}$/.test(otpCode.trim())) {
      setDeleteError("Enter the 6-digit verification code.");
      return;
    }
    if (!challengeId) {
      setDeleteError("Request a verification code before deleting your account.");
      return;
    }
    deleteInFlight.current = true;
    setDeleteBusy(true);
    setDeleteError("");
    try {
      const csrf = await getCsrfToken();
      const response = await fetch("/api/v1/users/me", {
        method: "DELETE",
        headers: { "Content-Type": "application/json", "X-CSRF-Token": csrf },
        body: JSON.stringify({
          confirmation: "DELETE",
          challenge_id: challengeId,
          otp: otpCode.trim(),
        }),
      });
      if (response.status === 401) {
        setDeleteOpen(false);
        clearAuthenticatedState();
        return;
      }
      if (!response.ok) {
        const body = (await response.json().catch(() => null)) as { detail?: string } | null;
        throw new Error(body?.detail || "Unable to delete your account.");
      }
      setDeleteOpen(false);
      clearAuthenticatedState();
    } catch (cause) {
      setDeleteError(
        cause instanceof Error ? cause.message : "Unable to delete your account.",
      );
    } finally {
      deleteInFlight.current = false;
      setDeleteBusy(false);
    }
  }

  async function performLogout() {
    setLoggingOut(true);
    setLogoutError("");
    try {
      await logout();
      setConfirmLogout(false);
    } catch {
      setLogoutError("Unable to sign out. Please try again.");
      setConfirmLogout(false);
    } finally {
      setLoggingOut(false);
    }
  }

  return (
    <div className="settings-section-stack">
      <div className="settings-card">
        <div className="settings-row">
          <div>
            <strong>Phone number</strong>
            <span>{user?.phone_number}</span>
          </div>
        </div>
        <div className="settings-row">
          <div>
            <strong>Change phone number</strong>
            <span>Coming soon · Not supported in this build</span>
          </div>
          <button type="button" className="settings-secondary-button" onClick={() => setComingSoon("Change phone number")}>
            Unavailable
          </button>
        </div>
      </div>

      <div className="settings-card">
        <div className="settings-row">
          <div>
            <strong>Sign out</strong>
            <span>Close your authenticated session on this browser</span>
          </div>
          <button type="button" className="settings-danger-button" onClick={() => setConfirmLogout(true)} disabled={loggingOut}>
            {loggingOut ? "Signing out…" : "Sign out"}
          </button>
        </div>
        <div className="settings-row">
          <div>
            <strong>Delete account</strong>
            <span>Permanently erase your profile, contacts, and active sessions</span>
          </div>
          <button type="button" className="settings-danger-button" onClick={openDeleteDialog}>
            Delete account
          </button>
        </div>
      </div>

      {logoutError && <p className="settings-feedback is-error" role="alert">{logoutError}</p>}

      <ConfirmationDialog
        open={confirmLogout}
        title="Sign out of Signal Clone?"
        description="Your active session will be revoked on this device. You can sign in again with your phone number."
        confirmLabel={loggingOut ? "Signing out…" : "Sign out"}
        onCancel={() => setConfirmLogout(false)}
        onConfirm={() => void performLogout()}
      />
      <DialogFrame
        open={deleteOpen}
        onClose={() => {
          if (!deleteBusy) setDeleteOpen(false);
        }}
        labelledBy={deleteTitleId}
        panelClass="confirmation-dialog delete-account-dialog"
      >
        <form onSubmit={(event) => void submitDeleteAccount(event)} noValidate>
          <h2 id={deleteTitleId}>Delete your account?</h2>
          <p className="delete-account-copy">
            This action is permanent. Your profile, phone association, contacts, and all active sessions on every device will be deleted immediately.
            Other participants may retain existing messages in shared conversations under a Deleted account label.
          </p>
          <p className="delete-account-note">
            Demo confirmation uses mock OTP <strong>123456</strong> and does not verify real phone carrier ownership.
          </p>
          <label className="settings-field">
            <span>Type DELETE to confirm</span>
            <input
              type="text"
              value={confirmationText}
              onChange={(event) => {
                setConfirmationText(event.target.value);
                setDeleteError("");
              }}
              placeholder="DELETE"
              autoComplete="off"
              disabled={deleteBusy}
              data-dialog-initial-focus
            />
          </label>
          <label className="settings-field">
            <span>Verification code</span>
            <input
              type="text"
              inputMode="numeric"
              maxLength={6}
              value={otpCode}
              onChange={(event) => {
                setOtpCode(event.target.value);
                setDeleteError("");
              }}
              placeholder="123456"
              disabled={deleteBusy}
            />
          </label>
          <div className="delete-account-challenge-row">
            <span>
              {challengeBusy
                ? "Issuing verification code…"
                : challengeId
                  ? "Verification challenge ready."
                  : "No active verification challenge."}
            </span>
            <button
              type="button"
              className="settings-text-button"
              onClick={() => void requestDeleteChallenge()}
              disabled={challengeBusy || deleteBusy}
            >
              {challengeId ? "New code" : "Request code"}
            </button>
          </div>
          {deleteError && (
            <p className="settings-feedback is-error" role="alert">
              {deleteError}
            </p>
          )}
          <div className="dialog-actions">
            <button
              type="button"
              className="dialog-secondary"
              onClick={() => setDeleteOpen(false)}
              disabled={deleteBusy}
            >
              Cancel
            </button>
            <button
              type="submit"
              className="dialog-danger"
              disabled={
                deleteBusy ||
                challengeBusy ||
                !challengeId ||
                confirmationText.trim() !== "DELETE" ||
                !/^\d{6}$/.test(otpCode.trim())
              }
            >
              {deleteBusy ? "Deleting account…" : "Delete account"}
            </button>
          </div>
        </form>
      </DialogFrame>
      <ComingSoonDialog feature={comingSoon} open={!!comingSoon} onClose={() => setComingSoon("")} />
    </div>
  );
}

function PrivacySection() {
  const { getCsrfToken, refreshSession } = useAuth();
  const {
    conversations,
    conversationsState: loadState,
    refreshConversations,
    invalidateCachedConversation,
  } = useChatStore();
  const [confirmTarget, setConfirmTarget] = useState<BlockedConversation | null>(null);
  const [unblockingId, setUnblockingId] = useState<number | null>(null);
  const [feedback, setFeedback] = useState<{ kind: "success" | "error"; text: string } | null>(null);
  const unblockInFlight = useRef(false);

  const blocked = conversations.filter(
    (item) => item.message_request_status === "blocked",
  );

  async function confirmUnblock() {
    if (!confirmTarget || unblockInFlight.current) return;
    const target = confirmTarget;
    unblockInFlight.current = true;
    setUnblockingId(target.id);
    setFeedback(null);
    try {
      const csrf = await getCsrfToken();
      const response = await fetch(`/api/v1/conversations/${target.id}/unblock`, {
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
      invalidateCachedConversation(String(target.id));
      await refreshConversations();
      window.dispatchEvent(
        new CustomEvent("signal:conversation-updated", { detail: { conversation_id: target.id } }),
      );
      setConfirmTarget(null);
      setFeedback({ kind: "success", text: `Unblocked ${target.display_name}.` });
    } catch (cause) {
      setConfirmTarget(null);
      setFeedback({
        kind: "error",
        text: cause instanceof Error ? cause.message : "Unable to unblock this conversation.",
      });
    } finally {
      unblockInFlight.current = false;
      setUnblockingId(null);
    }
  }

  return (
    <div className="settings-section-stack">
      <div className="settings-card">
        <div className="settings-row">
          <div>
            <strong>Read receipts</strong>
            <span>Presentation only · Delivery and read receipts remain active on accepted chats</span>
          </div>
          <span className="settings-pill">Coming soon</span>
        </div>
        <div className="settings-row">
          <div>
            <strong>Typing indicators</strong>
            <span>Presentation only · Typing indicators remain active on accepted chats</span>
          </div>
          <span className="settings-pill">Coming soon</span>
        </div>
      </div>

      <div className="settings-card">
        <div className="settings-card-header">
          <strong>Blocked conversations</strong>
          <span>Blocked conversations cannot send or receive new messages. You can unblock conversations you previously blocked.</span>
        </div>
        {feedback && (
          <p
            className={`settings-feedback ${feedback.kind === "error" ? "is-error" : "is-success"}`}
            role={feedback.kind === "error" ? "alert" : "status"}
          >
            {feedback.text}
          </p>
        )}
        {loadState === "loading" && <p className="settings-muted" role="status">Loading blocked list…</p>}
        {loadState === "error" && (
          <div className="settings-blocked-error">
            <p className="settings-feedback is-error" role="alert">Unable to load blocked conversations.</p>
            <button type="button" className="settings-secondary-button" onClick={() => void refreshConversations({ forceLoading: true })}>
              Try again
            </button>
          </div>
        )}
        {loadState === "ready" && blocked.length === 0 && (
          <p className="settings-muted">No blocked conversations.</p>
        )}
        {loadState === "ready" && blocked.length > 0 && (
          <ul className="settings-blocked-list">
            {blocked.map((item) => (
              <li key={item.id}>
                <div className="settings-blocked-meta">
                  <strong>{item.display_name}</strong>
                  <small>{item.message_request_blocked_by_me ? "Blocked by you" : "Blocked by other participant"}</small>
                </div>
                {item.message_request_blocked_by_me && (
                  <button
                    type="button"
                    className="settings-secondary-button"
                    onClick={() => setConfirmTarget(item)}
                    disabled={unblockingId === item.id}
                  >
                    {unblockingId === item.id ? "Unblocking…" : "Unblock"}
                  </button>
                )}
              </li>
            ))}
          </ul>
        )}
      </div>

      <div className="settings-card">
        <div className="settings-card-header">
          <strong>Encryption &amp; safety numbers</strong>
          <span>
            This educational clone uses standard HTTPS/HTTP and WebSocket transport with server-side SQLite persistence.
            Signal Protocol end-to-end encryption and cryptographic safety-number verification are simulated placeholders and are not implemented.
          </span>
        </div>
      </div>

      <ConfirmationDialog
        open={confirmTarget !== null}
        title={confirmTarget ? `Unblock ${confirmTarget.display_name}?` : "Unblock conversation?"}
        description="Messages will be allowed again only if this conversation was already accepted; pending requests will remain pending until accepted."
        confirmLabel={unblockingId !== null ? "Unblocking…" : "Unblock"}
        onCancel={() => setConfirmTarget(null)}
        onConfirm={() => void confirmUnblock()}
      />
    </div>
  );
}

function NotificationsSection() {
  return (
    <div className="settings-section-stack">
      <div className="settings-card">
        <div className="settings-row">
          <div>
            <strong>Message notifications</strong>
            <span>Presentation only · Desktop notification controls are not active</span>
          </div>
          <span className="settings-pill">Coming soon</span>
        </div>
        <div className="settings-row">
          <div>
            <strong>Notification sounds</strong>
            <span>Presentation only · Sound preferences are not active</span>
          </div>
          <span className="settings-pill">Coming soon</span>
        </div>
        <div className="settings-row">
          <div>
            <strong>Notification previews</strong>
            <span>Presentation only · Name and message preview options are not active</span>
          </div>
          <span className="settings-pill">Coming soon</span>
        </div>
      </div>
    </div>
  );
}

function AppearanceSection() {
  const { preference, resolvedTheme, setTheme } = useTheme();
  const options: Array<{ id: ThemePreference; label: string }> = [
    { id: "light", label: "Light" },
    { id: "dark", label: "Dark" },
    { id: "system", label: "System default" },
  ];
  const summaryText =
    preference === "system"
      ? `System default (${resolvedTheme === "dark" ? "Dark" : "Light"})`
      : preference === "dark"
        ? "Dark mode is active"
        : "Light mode is active";

  return (
    <div className="settings-section-stack">
      <div className="settings-card">
        <div className="settings-row settings-row-wrap">
          <div>
            <strong>Theme</strong>
            <span>{summaryText}</span>
          </div>
          <div className="theme-choice-group" role="radiogroup" aria-label="Theme preference">
            {options.map((option) => {
              const active = preference === option.id;
              return (
                <button
                  key={option.id}
                  type="button"
                  role="radio"
                  aria-checked={active}
                  className={`theme-choice-button${active ? " is-selected" : ""}`}
                  onClick={() => setTheme(option.id)}
                >
                  {option.label}
                </button>
              );
            })}
          </div>
        </div>
        <div className="settings-row">
          <div>
            <strong>Chat color &amp; wallpaper</strong>
            <span>Default Signal Desktop surface for the selected theme</span>
          </div>
          <span className="settings-pill">Coming soon</span>
        </div>
      </div>
    </div>
  );
}

function LinkedDevicesSection() {
  const [comingSoon, setComingSoon] = useState(false);
  return (
    <div className="settings-section-stack">
      <div className="settings-card settings-empty-card">
        <h3>No linked devices</h3>
        <p>Device linking and multi-device synchronization are coming soon. Only this active web session is signed in.</p>
        <button type="button" className="settings-primary-button" onClick={() => setComingSoon(true)}>
          Link new device
        </button>
      </div>
      <ComingSoonDialog feature="Linked devices" open={comingSoon} onClose={() => setComingSoon(false)} />
    </div>
  );
}

function AboutSection() {
  return (
    <div className="settings-section-stack">
      <div className="settings-card">
        <div className="settings-card-header">
          <strong>Signal Clone</strong>
          <span>
            Independent educational messaging web application inspired by Signal Desktop. Not affiliated with Signal or the Signal Foundation.
          </span>
        </div>
        <div className="settings-row">
          <div>
            <strong>Security disclosure</strong>
            <span>Mock OTP authentication; end-to-end encryption is simulated/unimplemented.</span>
          </div>
        </div>
        <div className="settings-row">
          <div>
            <strong>Placeholder features</strong>
            <span>Voice/video calls, stories, linked devices, and notification toggles are Coming Soon.</span>
          </div>
        </div>
        <div className="settings-row">
          <div>
            <strong>Visual guidelines</strong>
            <span>
              Inspired by <a href="https://signal.org/brand/" target="_blank" rel="noreferrer">signal.org/brand</a>
            </span>
          </div>
        </div>
      </div>
    </div>
  );
}

export function SettingsPanel({
  initialCategory = "profile",
  onClose,
  closeLabel = "Close settings",
}: {
  initialCategory?: SettingsCategory;
  onClose: () => void;
  closeLabel?: string;
}) {
  const [category, setCategory] = useState<SettingsCategory>(initialCategory);
  const [mobileDetail, setMobileDetail] = useState(initialCategory !== "profile");
  const headingId = useId();
  const activeMeta = CATEGORIES.find((item) => item.id === category) ?? CATEGORIES[0];

  return (
    <div className={`settings-shell${mobileDetail ? " is-mobile-detail" : ""}`}>
      <aside className="settings-nav" aria-label="Settings categories">
        <div className="settings-nav-header">
          <h2 id={headingId}>Settings</h2>
          <button
            type="button"
            className="dialog-icon-button settings-mobile-close"
            aria-label={closeLabel}
            onClick={onClose}
          >
            ×
          </button>
        </div>
        <ul role="tablist" aria-labelledby={headingId}>
          {CATEGORIES.map((item) => {
            const selected = item.id === category;
            return (
              <li key={item.id}>
                <button
                  type="button"
                  role="tab"
                  aria-selected={selected}
                  className={`settings-nav-button${selected ? " is-selected" : ""}`}
                  onClick={() => {
                    setCategory(item.id);
                    setMobileDetail(true);
                  }}
                >
                  <CategoryIcon category={item.id} />
                  <span>{item.label}</span>
                </button>
              </li>
            );
          })}
        </ul>
      </aside>

      <section className="settings-detail" aria-label={activeMeta.label}>
        <header className="settings-detail-header">
          <button
            type="button"
            className="settings-back-button"
            aria-label="Back to settings categories"
            onClick={() => setMobileDetail(false)}
          >
            ‹
          </button>
          <h3>{activeMeta.label}</h3>
          <button
            type="button"
            className="dialog-icon-button"
            aria-label={closeLabel}
            onClick={onClose}
            data-dialog-initial-focus
          >
            ×
          </button>
        </header>

        <div className="settings-detail-scroll">
          {category === "profile" && <ProfileSection />}
          {category === "account" && <AccountSection />}
          {category === "privacy" && <PrivacySection />}
          {category === "notifications" && <NotificationsSection />}
          {category === "appearance" && <AppearanceSection />}
          {category === "linked-devices" && <LinkedDevicesSection />}
          {category === "about" && <AboutSection />}
        </div>
      </section>
    </div>
  );
}

export function SettingsModal({
  open,
  initialCategory = "profile",
  onClose,
}: {
  open: boolean;
  initialCategory?: SettingsCategory;
  onClose: () => void;
}) {
  const titleId = useId();
  return (
    <DialogFrame open={open} onClose={onClose} labelledBy={titleId} panelClass="settings-dialog">
      <span id={titleId} className="sr-only">Settings</span>
      <SettingsPanel key={initialCategory} initialCategory={initialCategory} onClose={onClose} />
    </DialogFrame>
  );
}
