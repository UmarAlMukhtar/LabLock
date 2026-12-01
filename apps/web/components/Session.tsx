"use client";

import { createContext, useCallback, useContext, useEffect, useRef, useState, type ReactNode } from "react";
import { getSession, type Session } from "@/lib/api";

type SessionValue = {
  session: Session | null;
  user: Session["user"];
  mode: Session["mode"] | undefined;
  loading: boolean;
  error: string | null;
  refresh: () => Promise<Session | null>;
};
const SessionContext = createContext<SessionValue | null>(null);

export function SessionProvider({ children }: { children: ReactNode }) {
  const [session, setSession] = useState<Session | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const latest = useRef(0);
  const refresh = useCallback(async () => {
    const attempt = ++latest.current;
    setLoading(true);
    setError(null);
    try {
      const next = await getSession();
      if (attempt === latest.current) setSession(next);
      return next;
    } catch {
      if (attempt === latest.current) {
        setSession(null);
        setError("LabLock’s API is unavailable. Try again in a moment.");
      }
      return null;
    } finally {
      if (attempt === latest.current) setLoading(false);
    }
  }, []);
  useEffect(() => { void refresh(); }, [refresh]);

  return (
    <SessionContext.Provider value={{ session, user: session?.user ?? null, mode: session?.mode, loading, error, refresh }}>
      {children}
    </SessionContext.Provider>
  );
}

export function useSession() {
  const value = useContext(SessionContext);
  if (!value) throw new Error("LabLock session provider is missing");
  return value;
}
