"use client";

import Image from "next/image";
import { useCallback, useEffect, useRef, useState, type FormEvent } from "react";
import { useRouter } from "next/navigation";

const avatars = Array.from({ length: 8 }, (_, index) =>
  `/avatars/avatar-${String(index + 1).padStart(2, "0")}.svg`,
);

export default function ProfileForm() {
  const router = useRouter();
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState(false);
  const [name, setName] = useState("");
  const [avatar, setAvatar] = useState<string | null>(null);
  const [error, setError] = useState("");
  const [saving, setSaving] = useState(false);
  const pending = useRef(false);

  const loadProfile = useCallback(async (signal?: AbortSignal) => {
    try {
      const response = await fetch("/api/v1/users/me", { cache: "no-store", signal });
      if (response.status === 401) { router.replace("/login"); return; }
      if (!response.ok) throw new Error("Profile unavailable");
      const profile: unknown = await response.json();
      if (!profile || typeof profile !== "object" ||
          typeof (profile as { profile_complete?: unknown }).profile_complete !== "boolean") {
        throw new Error("Invalid profile response");
      }
      const data = profile as { profile_complete: boolean; display_name: string | null; avatar_url: string | null };
      if (data.profile_complete) { router.replace("/chats"); return; }
      setName(typeof data.display_name === "string" ? data.display_name : "");
      setAvatar(typeof data.avatar_url === "string" && avatars.includes(data.avatar_url) ? data.avatar_url : null);
      setLoading(false);
    } catch {
      if (!signal?.aborted) { setLoadError(true); setLoading(false); }
    }
  }, [router]);

  useEffect(() => {
    const controller = new AbortController();
    const timer = window.setTimeout(() => void loadProfile(controller.signal), 0);
    return () => { window.clearTimeout(timer); controller.abort(); };
  }, [loadProfile]);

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
      const csrfResponse = await fetch("/api/v1/auth/csrf", { cache: "no-store" });
      if (csrfResponse.status === 401) { router.replace("/login"); return; }
      if (!csrfResponse.ok) throw new Error("CSRF unavailable");
      const csrf: unknown = await csrfResponse.json();
      if (!csrf || typeof csrf !== "object" || typeof (csrf as { csrf_token?: unknown }).csrf_token !== "string") throw new Error("Invalid CSRF response");
      const response = await fetch("/api/v1/users/me", {
        method: "PATCH",
        headers: { "Content-Type": "application/json", "X-CSRF-Token": (csrf as { csrf_token: string }).csrf_token },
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
      router.replace("/chats");
    } catch {
      setError("Unable to save your profile. Check your connection and try again.");
    } finally {
      pending.current = false;
      setSaving(false);
    }
  }

  if (loading) return <p role="status" className="profile-status">Loading profile…</p>;
  if (loadError) return <div className="profile-status"><p role="alert">Unable to load your profile. Check your connection and try again.</p><button type="button" className="profile-retry" onClick={() => { setLoading(true); setLoadError(false); void loadProfile(); }}>Try again</button></div>;

  return (
    <form className="phone-form profile-form" onSubmit={submit} noValidate>
      <div className="avatar-preview">
        {avatar ? <Image src={avatar} alt="Selected avatar" width={112} height={112} /> :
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
            <Image src={path} alt="" width={64} height={64} />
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
