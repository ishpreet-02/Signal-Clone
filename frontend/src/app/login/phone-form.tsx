"use client";

import { useState, type FormEvent } from "react";

import { countries } from "./countries";
import CountrySelector from "./country-selector";

type ChallengeResponse = {
  challenge_id: string;
  expires_in: number;
  resend_after: number;
};

export default function PhoneForm() {
  const [selected, setSelected] = useState(() => countries.find((country) => country.id === "IN")!);
  const [number, setNumber] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [success, setSuccess] = useState(false);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (loading) return;
    setError("");
    const trimmed = number.trim();
    if (!trimmed || !/^[0-9\s().-]+$/.test(trimmed)) {
      setError("Enter a valid phone number using digits.");
      return;
    }
    const national = trimmed.replace(/[\s().-]/g, "");
    const callingCode = selected.code;
    if (!/^[1-9][0-9]{0,3}$/.test(callingCode)) {
      setError("Enter a valid international calling code.");
      return;
    }
    const phone = `+${callingCode}${national}`;
    if (!/^[0-9]+$/.test(national) || !/^\+[1-9][0-9]{1,14}$/.test(phone)) {
      setError("Enter a valid international phone number of up to 15 digits.");
      return;
    }
    setLoading(true);
    try {
      const response = await fetch("/api/v1/auth/request-otp", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ phone_number: phone }),
      });
      if (response.status === 429) {
        const retry = response.headers.get("Retry-After");
        setError(retry && /^\d+$/.test(retry)
          ? `Too many requests. Try again in ${retry} seconds.`
          : "Too many requests. Please try again later.");
        return;
      }
      if (!response.ok) {
        setError(response.status === 422
          ? "Please check your phone number and try again."
          : "Unable to request a verification code. Please try again.");
        return;
      }
      const data: ChallengeResponse = await response.json();
      if (typeof data.challenge_id !== "string" ||
          !Number.isFinite(data.expires_in) || data.expires_in <= 0 ||
          !Number.isFinite(data.resend_after) || data.resend_after < 0) {
        throw new Error("Unexpected response");
      }
      const now = Date.now();
      sessionStorage.setItem("signal.otpChallenge", JSON.stringify({
        challengeId: data.challenge_id,
        phoneNumber: phone,
        expiresAt: now + data.expires_in * 1000,
        resendAt: now + data.resend_after * 1000,
      }));
      setSuccess(true);
    } catch {
      setError("Unable to complete the request. Check your connection and try again.");
    } finally {
      setLoading(false);
    }
  }

  if (success) {
    return <p className="login-success" role="status">Verification code requested. The verification screen is coming next.</p>;
  }

  return (
    <form className="phone-form" onSubmit={submit} noValidate>
      <CountrySelector selected={selected} onSelect={setSelected} />
      <label htmlFor="phone">Phone number</label>
      <div className="phone-fields">
        <span className="calling-code" aria-label={`Country calling code plus ${selected.code}`}>+{selected.code}</span>
        <input id="phone" type="tel" inputMode="tel" autoComplete="tel-national" placeholder="Phone number" value={number} onChange={(event) => setNumber(event.target.value)} aria-invalid={!!error} aria-describedby={error ? "phone-error" : undefined} />
      </div>
      {error && <p className="login-error" id="phone-error" role="alert">{error}</p>}
      <button type="submit" disabled={loading}>{loading ? "Requesting…" : "Next"}</button>
    </form>
  );
}
