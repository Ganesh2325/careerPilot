"use client";

import { useQueryClient } from "@tanstack/react-query";
import { useRouter } from "next/navigation";
import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useRef,
  useSyncExternalStore,
  type ReactNode,
} from "react";

import * as authApi from "@/lib/api/auth";
import { api, onSessionExpired } from "@/lib/api/instance";
import type { SessionSnapshot } from "@/lib/api/token-store";
import { signInPath } from "@/lib/navigation";

interface AuthContextValue extends SessionSnapshot {
  signIn: (email: string, password: string) => Promise<void>;
  signOut: () => Promise<void>;
  /** Try to restore the session from the refresh cookie. */
  restore: () => Promise<boolean>;
  /**
   * End the session on purpose (sign out, delete account, sign out everywhere) and go to `path`.
   * While this runs, the app-shell guard does not add its own redirect to /sign-in.
   */
  leave: (path: string, action: () => Promise<void>) => Promise<void>;
  isLeaving: () => boolean;
}

const AuthContext = createContext<AuthContextValue | null>(null);
const SERVER_SNAPSHOT: SessionSnapshot = { status: "unknown", user: null };

export function AuthProvider({ children }: { children: ReactNode }) {
  const store = api().tokenStore;
  const session = useSyncExternalStore(store.subscribe, store.getSnapshot, () => SERVER_SNAPSHOT);
  const queryClient = useQueryClient();
  const router = useRouter();
  const leaving = useRef(false);

  // A failed refresh anywhere means the session is gone: drop cached data and go to sign-in.
  useEffect(
    () =>
      onSessionExpired(() => {
        if (leaving.current) return;
        queryClient.clear();
        router.replace(signInPath(`${window.location.pathname}${window.location.search}`));
      }),
    [queryClient, router],
  );

  const signIn = useCallback(
    async (email: string, password: string) => {
      queryClient.clear();
      await authApi.login(email, password);
    },
    [queryClient],
  );

  const leave = useCallback(
    async (path: string, action: () => Promise<void>) => {
      leaving.current = true;
      try {
        await action();
        queryClient.clear();
        router.replace(path);
      } finally {
        // Keep the flag until the navigation has had a chance to start.
        setTimeout(() => {
          leaving.current = false;
        }, 1000);
      }
    },
    [queryClient, router],
  );

  const isLeaving = useCallback(() => leaving.current, []);

  const signOut = useCallback(
    () =>
      leave("/sign-in", async () => {
        try {
          await authApi.logout();
        } catch {
          // The local session is cleared either way; the refresh cookie expires on its own.
        }
      }),
    [leave],
  );

  const restore = useCallback(async () => (await authApi.refreshSession()) !== null, []);

  const value = useMemo(
    () => ({ ...session, signIn, signOut, restore, leave, isLeaving }),
    [session, signIn, signOut, restore, leave, isLeaving],
  );
  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthContextValue {
  const value = useContext(AuthContext);
  if (!value) throw new Error("useAuth must be used inside AuthProvider");
  return value;
}
