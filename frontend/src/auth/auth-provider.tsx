"use client";

import {
  createContext,
  Suspense,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
  type ReactNode,
} from "react";
import { usePathname, useRouter } from "next/navigation";

export type AuthUser = {
  id: number;
  phone_number: string;
  display_name: string | null;
  avatar_url: string | null;
  profile_complete: boolean;
};

type AuthStatus = "loading" | "authenticated" | "unauthenticated" | "error";
type AuthContextValue = {
  user: AuthUser | null;
  status: AuthStatus;
  error: string;
  csrfToken: string | null;
  refreshSession: () => Promise<AuthUser | null>;
  getCsrfToken: () => Promise<string>;
  setAuthenticatedUser: (user: AuthUser) => void;
  clearAuthenticatedState: () => void;
  logout: () => Promise<void>;
};

const AuthContext = createContext<AuthContextValue | null>(null);
const publicRoutes = new Set(["/", "/login", "/verify"]);

export function AuthProvider({ children }: { children: ReactNode }) {
  const router = useRouter();
  const [user, setUser] = useState<AuthUser | null>(null);
  const [status, setStatus] = useState<AuthStatus>("loading");
  const [error, setError] = useState("");
  const [csrfToken, setCsrfToken] = useState<string | null>(null);

  const refreshSession = useCallback(async () => {
    setStatus("loading");
    setError("");
    try {
      const response = await fetch("/api/v1/users/me", { cache: "no-store" });
      if (response.status === 401) {
        setUser(null);
        setCsrfToken(null);
        setStatus("unauthenticated");
        return null;
      }
      if (!response.ok) throw new Error("Profile unavailable");
      const profile: unknown = await response.json();
      if (!profile || typeof profile !== "object") throw new Error("Invalid profile response");
      const data = profile as Record<string, unknown>;
      if (typeof data.id !== "number" || typeof data.phone_number !== "string" ||
          typeof data.profile_complete !== "boolean" ||
          !(data.display_name === null || typeof data.display_name === "string") ||
          !(data.avatar_url === null || typeof data.avatar_url === "string")) {
        throw new Error("Invalid profile response");
      }
      const nextUser: AuthUser = {
        id: data.id,
        phone_number: data.phone_number,
        display_name: data.display_name,
        avatar_url: data.avatar_url,
        profile_complete: data.profile_complete,
      };
      setUser(nextUser);
      setStatus("authenticated");
      return nextUser;
    } catch {
      setStatus("error");
      setError("Unable to restore your session. Check your connection and try again.");
      return null;
    }
  }, []);

  const getCsrfToken = useCallback(async () => {
    if (csrfToken) return csrfToken;
    const response = await fetch("/api/v1/auth/csrf", { cache: "no-store" });
    if (response.status === 401) {
      setUser(null);
      setStatus("unauthenticated");
      throw new Error("Your session has expired. Please sign in again.");
    }
    if (!response.ok) throw new Error("Unable to verify this request. Try again.");
    const value: unknown = await response.json();
    if (!value || typeof value !== "object" || typeof (value as { csrf_token?: unknown }).csrf_token !== "string") {
      throw new Error("Unable to verify this request. Try again.");
    }
    const token = (value as { csrf_token: string }).csrf_token;
    setCsrfToken(token);
    return token;
  }, [csrfToken]);

  const setAuthenticatedUser = useCallback((nextUser: AuthUser) => {
    setUser(nextUser);
    setStatus("authenticated");
    setError("");
    setCsrfToken(null);
  }, []);

  const clearAuthenticatedState = useCallback(() => {
    setUser(null);
    setCsrfToken(null);
    setError("");
    setStatus("unauthenticated");
    window.dispatchEvent(new Event("signal:account-deleted"));
    router.replace("/login");
  }, [router]);

  const logout = useCallback(async () => {
    const token = await getCsrfToken();
    const response = await fetch("/api/v1/auth/logout", {
      method: "POST",
      headers: { "X-CSRF-Token": token },
    });
    if (!response.ok) {
      if (response.status === 401) {
        setUser(null);
        setCsrfToken(null);
        setStatus("unauthenticated");
        router.replace("/login");
        return;
      }
      throw new Error("Unable to sign out. Please try again.");
    }
    setUser(null);
    setCsrfToken(null);
    setStatus("unauthenticated");
    router.replace("/login");
  }, [getCsrfToken, router]);

  useEffect(() => {
    const timer = window.setTimeout(() => void refreshSession(), 0);
    return () => window.clearTimeout(timer);
  }, [refreshSession]);

  const value = useMemo(() => ({
    user, status, error, csrfToken, refreshSession, getCsrfToken,
    setAuthenticatedUser, clearAuthenticatedState, logout,
  }), [user, status, error, csrfToken, refreshSession, getCsrfToken, setAuthenticatedUser, clearAuthenticatedState, logout]);

  return (
    <AuthContext.Provider value={value}>
      <Suspense fallback={null}><AuthRedirector /></Suspense>
      {children}
    </AuthContext.Provider>
  );
}

function AuthRedirector() {
  const pathname = usePathname();
  const router = useRouter();
  const { user, status } = useAuth();

  useEffect(() => {
    if (status === "loading" || status === "error") return;
    const isPublic = publicRoutes.has(pathname);
    if (status === "unauthenticated" && !isPublic) {
      router.replace("/login");
      return;
    }
    if (status !== "authenticated" || !user) return;
    if (pathname === "/setup-profile" && user.profile_complete) {
      router.replace("/chats");
    } else if ((pathname.startsWith("/chats") || pathname.startsWith("/settings")) && !user.profile_complete) {
      router.replace("/setup-profile");
    } else if ((pathname === "/login" || pathname === "/verify") && user.profile_complete) {
      router.replace("/chats");
    } else if ((pathname === "/login" || pathname === "/verify") && !user.profile_complete) {
      router.replace("/setup-profile");
    }
  }, [pathname, router, status, user]);

  return null;
}

export function AuthEntryGate({ children }: { children: ReactNode }) {
  const { user, status } = useAuth();
  if (status === "loading" || (status === "authenticated" && user)) {
    return (
      <main className="login-page">
        <div className="login-content"><p role="status">Loading…</p></div>
      </main>
    );
  }
  return children;
}

export function useAuth() {
  const value = useContext(AuthContext);
  if (!value) throw new Error("useAuth must be used within AuthProvider");
  return value;
}
