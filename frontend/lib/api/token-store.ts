// In-memory session state. The access token is never written to localStorage, sessionStorage,
// or cookies; a page reload restores it through the HttpOnly refresh cookie (POST /auth/refresh/).
import type { User } from "../types.ts";

export type AuthStatus = "unknown" | "authenticated" | "signed_out";

export interface SessionSnapshot {
  status: AuthStatus;
  user: User | null;
}

export interface TokenStore {
  getAccessToken(): string | null;
  getSnapshot(): SessionSnapshot;
  setSession(access: string, user: User): void;
  setUser(user: User): void;
  clear(): void;
  subscribe(listener: () => void): () => void;
}

export function createTokenStore(): TokenStore {
  let access: string | null = null;
  let snapshot: SessionSnapshot = { status: "unknown", user: null };
  const listeners = new Set<() => void>();

  function emit(next: SessionSnapshot): void {
    snapshot = next;
    for (const listener of listeners) listener();
  }

  return {
    getAccessToken: () => access,
    // Returns the same object until state changes, as useSyncExternalStore requires.
    getSnapshot: () => snapshot,
    setSession(token, user) {
      access = token;
      emit({ status: "authenticated", user });
    },
    setUser(user) {
      if (snapshot.status !== "authenticated") return;
      emit({ status: "authenticated", user });
    },
    clear() {
      access = null;
      if (snapshot.status === "signed_out" && snapshot.user === null) return;
      emit({ status: "signed_out", user: null });
    },
    subscribe(listener) {
      listeners.add(listener);
      return () => {
        listeners.delete(listener);
      };
    },
  };
}
