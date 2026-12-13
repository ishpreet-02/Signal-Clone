"use client";

import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useSyncExternalStore,
  type ReactNode,
} from "react";

export type ThemePreference = "light" | "dark" | "system";
export type ResolvedTheme = "light" | "dark";

const THEME_STORAGE_KEY = "signal_theme";
const THEME_EVENT = "signal:theme-changed";

type ThemeContextValue = {
  preference: ThemePreference;
  resolvedTheme: ResolvedTheme;
  setTheme: (next: ThemePreference) => void;
};

const ThemeContext = createContext<ThemeContextValue | null>(null);

function normalizePreference(value: string | null): ThemePreference {
  if (value === "light" || value === "dark" || value === "system") {
    return value;
  }
  return "system";
}

function resolveSystemDark(): boolean {
  if (typeof window === "undefined" || typeof window.matchMedia !== "function") {
    return false;
  }
  return window.matchMedia("(prefers-color-scheme: dark)").matches;
}

function readStoredPreference(): ThemePreference {
  if (typeof window === "undefined") return "system";
  try {
    return normalizePreference(window.localStorage.getItem(THEME_STORAGE_KEY));
  } catch {
    return "system";
  }
}

function applyRootTheme(preference: ThemePreference): ResolvedTheme {
  const resolved: ResolvedTheme =
    preference === "dark" || (preference === "system" && resolveSystemDark())
      ? "dark"
      : "light";
  if (typeof document !== "undefined") {
    document.documentElement.dataset.theme = resolved;
    document.documentElement.style.colorScheme = resolved;
  }
  return resolved;
}

function subscribeTheme(onStoreChange: () => void): () => void {
  if (typeof window === "undefined") return () => {};
  const media =
    typeof window.matchMedia === "function"
      ? window.matchMedia("(prefers-color-scheme: dark)")
      : null;
  const onChange = () => onStoreChange();
  window.addEventListener("storage", onChange);
  window.addEventListener(THEME_EVENT, onChange);
  media?.addEventListener("change", onChange);
  return () => {
    window.removeEventListener("storage", onChange);
    window.removeEventListener(THEME_EVENT, onChange);
    media?.removeEventListener("change", onChange);
  };
}

function getClientSnapshot(): string {
  const pref = readStoredPreference();
  const isDark = pref === "dark" || (pref === "system" && resolveSystemDark());
  return `${pref}:${isDark ? "dark" : "light"}`;
}

function getServerSnapshot(): string {
  return "system:light";
}

export function ThemeProvider({ children }: { children: ReactNode }) {
  const snapshot = useSyncExternalStore(
    subscribeTheme,
    getClientSnapshot,
    getServerSnapshot,
  );
  const [rawPref, rawResolved] = snapshot.split(":") as [
    ThemePreference,
    ResolvedTheme,
  ];
  const preference = normalizePreference(rawPref);
  const resolvedTheme: ResolvedTheme =
    rawResolved === "dark" ? "dark" : "light";

  useEffect(() => {
    applyRootTheme(preference);
  }, [preference, resolvedTheme]);

  const setTheme = useCallback((next: ThemePreference) => {
    if (typeof window !== "undefined") {
      try {
        window.localStorage.setItem(THEME_STORAGE_KEY, next);
      } catch {
        // Ignore storage write errors in restricted privacy contexts.
      }
      applyRootTheme(next);
      window.dispatchEvent(new Event(THEME_EVENT));
    }
  }, []);

  const value = useMemo(
    () => ({ preference, resolvedTheme, setTheme }),
    [preference, resolvedTheme, setTheme],
  );

  return (
    <ThemeContext.Provider value={value}>{children}</ThemeContext.Provider>
  );
}

export function useTheme(): ThemeContextValue {
  const context = useContext(ThemeContext);
  if (!context) {
    throw new Error("useTheme must be used within a ThemeProvider.");
  }
  return context;
}
