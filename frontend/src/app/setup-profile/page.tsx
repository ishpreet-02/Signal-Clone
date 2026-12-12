import "../login/login.css";
import "./setup-profile.css";
import ProfileForm from "./profile-form";

export default function SetupProfilePage() {
  return (
    <main className="login-page">
      <div className="login-content profile-content">
        <div className="login-logo" aria-label="Signal">
          <svg viewBox="0 0 56 56" aria-hidden="true">
            <path d="M28 3a25 25 0 0 0-22 37L4 52l12-3A25 25 0 1 0 28 3Z" fill="none" stroke="currentColor" strokeWidth="2.5" strokeDasharray="5 2" strokeLinejoin="round" />
            <path d="M28 8a20 20 0 0 0-17.5 30L9 47l9-2.5A20 20 0 1 0 28 8Z" fill="currentColor" />
          </svg>
        </div>
        <h1>Set up your profile</h1>
        <ProfileForm />
      </div>
    </main>
  );
}
