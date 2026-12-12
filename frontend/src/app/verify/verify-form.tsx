"use client";

import { useEffect, useRef, useState, type FormEvent } from "react";
import { useRouter } from "next/navigation";
import { useAuth } from "@/auth/auth-provider";

type Challenge = {
  challengeId: string;
  phoneNumber: string;
  expiresAt: number;
  resendAt: number;
};

const storageKey = "signal.otpChallenge";

function readChallenge(): Challenge | null {
  try {
    const value: unknown = JSON.parse(sessionStorage.getItem(storageKey) ?? "null");
    if (!value || typeof value !== "object") return null;
    const data = value as Record<string, unknown>;
    if (typeof data.challengeId !== "string" ||
        !/^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i.test(data.challengeId) ||
        typeof data.phoneNumber !== "string" || !/^\+[1-9][0-9]{1,14}$/.test(data.phoneNumber) ||
        typeof data.expiresAt !== "number" || !Number.isFinite(data.expiresAt) ||
        typeof data.resendAt !== "number" || !Number.isFinite(data.resendAt)) return null;
    return data as Challenge;
  } catch {
    return null;
  }
}

export default function VerifyForm() {
  const router = useRouter();
  const { setAuthenticatedUser } = useAuth();
  const [challenge, setChallenge] = useState<Challenge | null>(null);
  const [now, setNow] = useState(0);
  const [otp, setOtp] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState<"verify" | "resend" | null>(null);
  const pending = useRef(false);

  useEffect(() => {
    const saved = readChallenge();
    if (!saved) {
      sessionStorage.removeItem(storageKey);
      router.replace("/login");
      return;
    }
    const init = window.setTimeout(() => { setChallenge(saved); setNow(Date.now()); }, 0);
    const timer = window.setInterval(() => setNow(Date.now()), 1000);
    return () => { window.clearTimeout(init); window.clearInterval(timer); };
  }, [router]);

  if (!challenge || !now) return null;
  const current = challenge;
  const wait = Math.max(0, Math.ceil((current.resendAt - now) / 1000));
  const expired = now >= current.expiresAt;

  async function verify(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (pending.current) return;
    if (!/^[0-9]{6}$/.test(otp)) {
      setError("Enter the six-digit verification code.");
      return;
    }
    if (Date.now() >= current.expiresAt) {
      setError("This code has expired. Request a new code.");
      return;
    }
    pending.current = true;
    setBusy("verify");
    setError("");
    try {
      const response = await fetch("/api/v1/auth/verify-otp", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ challenge_id: current.challengeId, otp }),
      });
      if (!response.ok) {
        setError(response.status === 429
          ? "Too many attempts. Request a new code."
          : response.status === 400 || response.status === 404
            ? "Verification failed. Check the code or request a new one."
            : "Unable to verify the code. Please try again.");
        return;
      }
      const data: unknown = await response.json();
      if (!data || typeof data !== "object" || typeof (data as { profile_complete?: unknown }).profile_complete !== "boolean" ||
          !(data as { user?: unknown }).user || typeof (data as { user?: unknown }).user !== "object") {
        setError("Authentication succeeded, but the response was unexpected. Please sign in again.");
        return;
      }
      const verified = data as {
        profile_complete: boolean;
        user: { id: number; phone_number: string; display_name: string | null; avatar_url: string | null };
      };
      if (typeof verified.user.id !== "number" || typeof verified.user.phone_number !== "string") {
        setError("Authentication succeeded, but the response was unexpected. Please sign in again.");
        return;
      }
      sessionStorage.removeItem(storageKey);
      setAuthenticatedUser({ ...verified.user, profile_complete: verified.profile_complete });
      router.replace(verified.profile_complete ? "/chats" : "/setup-profile");
    } catch {
      setError("Unable to verify the code. Check your connection and try again.");
    } finally {
      pending.current = false;
      setBusy(null);
    }
  }

  async function resend() {
    if (pending.current || Date.now() < current.resendAt) return;
    pending.current = true;
    setBusy("resend");
    setError("");
    try {
      const response = await fetch("/api/v1/auth/request-otp", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ phone_number: current.phoneNumber }),
      });
      if (response.status === 429) {
        const retry = response.headers.get("Retry-After");
        if (retry && /^\d+$/.test(retry)) {
          const next = { ...current, resendAt: Date.now() + Number(retry) * 1000 };
          sessionStorage.setItem(storageKey, JSON.stringify(next));
          setChallenge(next);
          setNow(Date.now());
        }
        setError("Too many requests. Please wait before trying again.");
        return;
      }
      if (!response.ok) {
        setError("Unable to request a new code. Please try again.");
        return;
      }
      const data = await response.json();
      if (typeof data.challenge_id !== "string" ||
          !/^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i.test(data.challenge_id) ||
          typeof data.expires_in !== "number" || !Number.isFinite(data.expires_in) || data.expires_in <= 0 ||
          typeof data.resend_after !== "number" || !Number.isFinite(data.resend_after) || data.resend_after < 0) {
        throw new Error("Unexpected response");
      }
      const time = Date.now();
      const next = { ...current, challengeId: data.challenge_id, expiresAt: time + data.expires_in * 1000, resendAt: time + data.resend_after * 1000 };
      sessionStorage.setItem(storageKey, JSON.stringify(next));
      setChallenge(next);
      setNow(time);
      setOtp("");
    } catch {
      setError("Unable to request a new code. Check your connection and try again.");
    } finally {
      pending.current = false;
      setBusy(null);
    }
  }

  return (
    <form className="phone-form verify-form" onSubmit={verify} noValidate>
      <p className="verify-phone">{current.phoneNumber}</p>
      <label className="verify-label" htmlFor="verification-code">Verification code</label>
      <div className="otp-field">
        <div className="otp-boxes" aria-hidden="true">
          {Array.from({ length: 6 }, (_, index) => <span key={index}>{otp[index] ?? ""}</span>)}
        </div>
        <input id="verification-code" className="otp-input" type="text" inputMode="numeric"
          autoComplete="one-time-code" pattern="[0-9]*" maxLength={6} value={otp}
          onChange={(event) => setOtp(event.target.value.replace(/[^0-9]/g, "").slice(0, 6))}
          aria-invalid={!!error} aria-describedby={error ? "verify-error" : undefined} />
      </div>
      {expired && <p className="verify-expired">This code has expired. Request a new code.</p>}
      {error && <p id="verify-error" className="login-error" role="alert">{error}</p>}
      <button type="submit" disabled={!!busy || expired}>{busy === "verify" ? "Verifying…" : "Verify"}</button>
      <button type="button" className="verify-link" disabled={!!busy || wait > 0} onClick={resend}>
        {busy === "resend" ? "Requesting…" : wait > 0 ? `Resend code in ${wait}s` : "Resend code"}
      </button>
      <a className="verify-change" href="/login" onClick={() => sessionStorage.removeItem(storageKey)}>Change phone number</a>
    </form>
  );
}
