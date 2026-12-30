// The app-wide client. Endpoint modules call api(); tests swap it with setApiClient().
import { createApiClient, type ApiClient } from "./client.ts";
import { createTokenStore } from "./token-store.ts";

const sessionExpiredListeners = new Set<() => void>();

/** Serialize refreshes across tabs when the Web Locks API exists; otherwise run directly. */
function webLock<T>(task: () => Promise<T>): Promise<T> {
  const locks = typeof navigator !== "undefined" ? navigator.locks : undefined;
  if (!locks) return task();
  return new Promise<T>((resolve, reject) => {
    locks
      .request("careerpilot-auth-refresh", async () => {
        try {
          resolve(await task());
        } catch (error) {
          reject(error);
        }
      })
      .catch(reject);
  });
}

function newRequestId(): string {
  return typeof crypto !== "undefined" && "randomUUID" in crypto ? crypto.randomUUID() : "";
}

function createDefaultClient(): ApiClient {
  return createApiClient({
    tokenStore: createTokenStore(),
    refreshLock: webLock,
    requestId: newRequestId,
    onSessionExpired: () => {
      for (const listener of sessionExpiredListeners) listener();
    },
  });
}

let current: ApiClient | null = null;

export function api(): ApiClient {
  current ??= createDefaultClient();
  return current;
}

export function setApiClient(client: ApiClient | null): void {
  current = client;
}

export function onSessionExpired(listener: () => void): () => void {
  sessionExpiredListeners.add(listener);
  return () => {
    sessionExpiredListeners.delete(listener);
  };
}
