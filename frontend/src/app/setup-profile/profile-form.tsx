"use client";

import { useEffect, useRef, useState, type FormEvent } from "react";
import { useRouter } from "next/navigation";
import { useAuth } from "@/auth/auth-provider";
import AvatarImage from "../avatar-image";
import { resolveUserAvatarUrl, USER_AVATARS } from "../avatars";

const avatars = USER_AVATARS;

export default function ProfileForm() {
  const router = useRouter();
  const { user, status, error: sessionError, refreshSession, getCsrfToken } = useAuth();
  const [loading, setLoading] = useState(true);
  const [name, setName] = useState("");
  const [avatar, setAvatar] = useState<string | null>(null);
  const [error, setError] = useState("");
  const [saving, setSaving] = useState(false);
  const pending = useRef(false);

  useEffect(() => {
    if (status === "authenticated" && user) {
      const timer = window.setTimeout(() => {
        const resolvedAvatar = resolveUserAvatarUrl(user.avatar_url);
        setName(user.display_name ?? "");
        setAvatar(resolvedAvatar && avatars.includes(resolvedAvatar) ? resolvedAvatar : null);
        setLoading(false);
      }, 0);
      return () => window.clearTimeout(timer);
    }
  }, [status, user]);

  async function submit(event: FormEvent<HTMLFormElement>) {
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
    try {
      const csrfToken = await getCsrfToken();
      const response = await fetch("/api/v1/users/me", {
        method: "PATCH",
        headers: { "Content-Type": "application/json", "X-CSRF-Token": csrfToken },
        body: JSON.stringify({ display_name: trimmed, avatar_url: avatar }),
      });
      if (response.status === 401) { router.replace("/login"); return; }
      if (!response.ok) {
        setError(response.status === 422 ? "Please check your display name and try again." : "Unable to save your profile. Please try again.");
        return;
      }
      const result: unknown = await response.json();
      if (!result || typeof result !== "object" || (result as { profile_complete?: unknown }).profile_complete !== true) {
        setError("Unable to confirm your profile. Please try again.");
        return;
      }
      await refreshSession();
      router.replace("/chats");
    } catch {
      setError("Unable to save your profile. Check your connection and try again.");
    } finally {
      pending.current = false;
      setSaving(false);
    }
  }

  if (status === "error") return <div className="profile-status"><p role="alert">{sessionError || "Unable to load your profile. Check your connection and try again."}</p><button type="button" className="profile-retry" onClick={() => void refreshSession()}>Try again</button></div>;
  if (loading || status === "loading") return <p role="status" className="profile-status">Loading profile…</p>;

  return (
    <form className="phone-form profile-form" onSubmit={submit} noValidate>
      <div className="avatar-preview">
        {avatar ? <AvatarImage src={avatar} name={name || "Profile"} size={112} /> :
          <svg viewBox="0 0 112 112" aria-label="Default profile avatar" role="img">
            <circle cx="56" cy="56" r="56" fill="#e8edf7" />
            <circle cx="56" cy="43" r="18" fill="#9aa9c5" />
            <path d="M20 99c4-20 18-30 36-30s32 10 36 30" fill="#9aa9c5" />
          </svg>}
      </div>
      <fieldset className="avatar-options">
        <legend>Choose an avatar</legend>
        <div className="avatar-grid">
          {avatars.map((path, index) => <label key={path} className={`avatar-option${avatar === path ? " selected" : ""}`}>
            <input type="radio" name="avatar" value={path} checked={avatar === path} onChange={() => setAvatar(path)} aria-label={`Avatar ${index + 1}`} />
            <AvatarImage src={path} name={`Avatar ${index + 1}`} size={64} />
          </label>)}
        </div>
      </fieldset>
      <label htmlFor="display-name">Display name</label>
      <input id="display-name" type="text" autoComplete="nickname" value={name} onChange={(event) => setName(event.target.value)} aria-invalid={!!error} aria-describedby={error ? "profile-error" : undefined} />
      {error && <p className="login-error" id="profile-error" role="alert">{error}</p>}
      <button type="submit" disabled={saving}>{saving ? "Saving…" : "Next"}</button>
    </form>
  );
}
