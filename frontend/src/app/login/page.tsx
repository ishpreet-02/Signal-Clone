import Link from "next/link";

import { AuthEntryGate } from "@/auth/auth-provider";
import PhoneForm from "./phone-form";
import "flag-icons/css/flag-icons.min.css";
import "./login.css";

export default function LoginPage() {
  return (
    <AuthEntryGate>
    <main className="login-page">
      <Link className="login-back" href="/" aria-label="Back to home">
        <span aria-hidden="true">←</span> Back
      </Link>
      <div className="login-content">
        <div className="login-logo" aria-label="Signal">
          <svg viewBox="0 0 56 56" aria-hidden="true">
            <path d="M28 3a25 25 0 0 0-22 37L4 52l12-3A25 25 0 1 0 28 3Z" fill="none" stroke="currentColor" strokeWidth="2.5" strokeDasharray="5 2" strokeLinejoin="round" />
            <path d="M28 8a20 20 0 0 0-17.5 30L9 47l9-2.5A20 20 0 1 0 28 8Z" fill="currentColor" />
          </svg>
        </div>
        <h1>Enter your phone number to get started</h1>
        <PhoneForm />
      </div>
    </main>
    </AuthEntryGate>
  );
}
