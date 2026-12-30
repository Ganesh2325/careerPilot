// /api/v1/auth/* (backend/apps/accounts/api.py).
import type { MessageResponse, RegisterBody, TokenResponse, User } from "../types.ts";
import { api } from "./instance.ts";

export function register(body: RegisterBody): Promise<MessageResponse> {
  return api().request<MessageResponse>("/auth/register/", { method: "POST", json: body, auth: false });
}

export async function login(email: string, password: string): Promise<TokenResponse> {
  const session = await api().request<TokenResponse>("/auth/login/", {
    method: "POST",
    json: { email, password },
    auth: false,
  });
  api().tokenStore.setSession(session.access, session.user);
  return session;
}

/** Restore the session from the HttpOnly refresh cookie. Null means signed out. */
export function refreshSession(): Promise<TokenResponse | null> {
  return api().refresh();
}

export async function logout(): Promise<void> {
  try {
    await api().request<void>("/auth/logout/", { method: "POST", auth: false, csrf: true });
  } finally {
    api().tokenStore.clear();
  }
}

export async function logoutAll(): Promise<void> {
  try {
    await api().request<void>("/auth/logout-all/", { method: "POST" });
  } finally {
    api().tokenStore.clear();
  }
}

export function verifyEmail(uid: string, token: string): Promise<User> {
  return api().request<User>("/auth/verify-email/", { method: "POST", json: { uid, token }, auth: false });
}

export function resendVerification(): Promise<MessageResponse> {
  return api().request<MessageResponse>("/auth/verify-email/resend/", { method: "POST" });
}

export function requestPasswordReset(email: string): Promise<MessageResponse> {
  return api().request<MessageResponse>("/auth/password-reset/", {
    method: "POST",
    json: { email },
    auth: false,
  });
}

export function confirmPasswordReset(
  uid: string,
  token: string,
  newPassword: string,
): Promise<MessageResponse> {
  return api().request<MessageResponse>("/auth/password-reset/confirm/", {
    method: "POST",
    json: { uid, token, new_password: newPassword },
    auth: false,
  });
}

export function getMe(): Promise<User> {
  return api().request<User>("/auth/me/");
}

export async function updateMe(body: { full_name: string }): Promise<User> {
  const user = await api().request<User>("/auth/me/", { method: "PATCH", json: body });
  api().tokenStore.setUser(user);
  return user;
}
